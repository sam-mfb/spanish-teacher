// Invoked by tests/classroom.py --browser with an isolated lesson and HTTP server.
"use strict";
const {chromium} = require("playwright");
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");

const port = Number(process.argv[2]);
assert(port && process.env.SPANISH_LESSON_ID === "20261228-221200-abcd2222");
const tool = (name, args, input) => execFileSync("scripts/" + name, args, {input, encoding: "utf8"});
const next = () => JSON.parse(tool("classroom", ["wait", "--timeout", "0"]));
const message = (id, text, reply_to) => tool("classroom", ["message"], JSON.stringify({id, text, reply_to}));

async function check(browser) {
  const page = await browser.newPage({viewport: {width: 1160, height: 740}});
  const errors = [];
  const audio = [];
  page.on("request", request => {
    if (request.url().endsWith("/api/audio")) audio.push(request.postDataJSON());
  });
  await page.addInitScript(() => {
    // Simulate a browser requiring a new gesture after an asynchronous fetch.
    const play = HTMLMediaElement.prototype.play;
    window.players = new Set();
    HTMLMediaElement.prototype.play = function () {
      window.players.add(this);
      if (window.deny) {
        window.deny = false;
        return Promise.reject(new DOMException("gesture", "NotAllowedError"));
      }
      return play.call(this);
    };
  });
  const playing = () => page.waitForFunction(() =>
    Array.from(window.players).some(p => !p.paused && p.currentTime > 0));
  page.on("pageerror", e => errors.push(e.message));
  page.setDefaultTimeout(7500);
  const draft = page.locator("#draft");
  const answer = page.locator("#questions input");
  const unsafe = "<img src=x onerror=alert(1)> ¡Hola!";
  message("hi", "¡Hola! ¿Cómo estás hoy?");
  await page.route("**/audio.js", route => route.abort(), {times: 1});
  await page.goto("http://127.0.0.1:" + port);
  await page.locator(".tutor").waitFor();
  await draft.fill("Un borrador");
  assert(await page.locator("#send").isEnabled());
  assert(await page.locator("#audioToggle").isHidden());
  await page.reload();
  await answer.fill("Muy bien");
  assert.deepEqual(audio, []);
  await page.evaluate(() => { window.deny = true; });
  await page.click("#audioToggle");
  await page.getByRole("button", {name: "Reproducir"}).click();
  await playing();
  assert.deepEqual(audio, [{session: process.env.SPANISH_LESSON_ID, id: "tutor-hi"}]);
  await page.selectOption("#speed", "0.75");
  await page.click("#pause");
  assert(await page.evaluate(() => Array.from(window.players).every(p => p.paused && p.playbackRate === 0.75)));
  await page.getByRole("button", {name: "Reanudar"}).click();
  await playing();
  await page.click("#stop");
  assert(await page.evaluate(() => Array.from(window.players).every(p => p.paused && !p.src)));
  // Lose the HTTP response after the server saved the message. Polling
  // must reconcile the id, clear the draft and never post a second copy.
  await page.route("**/api/message", async route => {
    await route.fetch();
    await route.abort();
  }, {times: 1});
  await draft.fill(unsafe);
  await draft.press("Enter");
  await page.locator(".learner").waitFor();
  assert.equal(await draft.inputValue(), "");
  assert.equal(await page.locator("#history img").count(), 0);
  const first = next();
  assert.equal(first.text, unsafe);
  await draft.fill("¿Y tú?");
  message("answer", "¡Muy bien, gracias! ¿Y tu familia?", first.id);
  await page.locator(".tutor").nth(1).waitFor();
  await playing();
  assert.deepEqual(audio.map(a => a.id), ["tutor-hi", "tutor-answer"]);
  assert.equal(await page.locator(".learner .replay").count(), 0);
  await page.locator(".replay").first().click();
  await playing();
  assert.equal(audio.at(-1).id, "tutor-hi");
  assert.equal(await page.evaluate(() => Array.from(window.players).filter(p => !p.paused).length), 1);
  await page.click("#audioToggle");
  assert(await page.evaluate(() => Array.from(window.players).every(p => p.paused)));
  assert.equal(await draft.inputValue(), "¿Y tú?");
  assert.equal(await answer.inputValue(), "Muy bien");
  await page.click("#worksheet button[type=submit]");
  await page.locator("#receipt").waitFor();
  const work = next();
  assert.equal(work.answers.a, "Muy bien");
  message("sheet", "¡Bien! ¿Cómo lo dirías mañana?", work.id);
  await page.reload();
  await page.locator(".tutor").nth(2).waitFor();
  assert.equal(audio.length, 3);
  assert.equal(await page.locator("#audioToggle").getAttribute("aria-pressed"), "false");
  assert.equal(await page.locator(".learner p").innerText(), unsafe);
  assert.equal(await page.locator(".answer").innerText(), "Muy bien");
  await page.setViewportSize({width: 360, height: 680});
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert(await page.locator("#send").evaluate(button =>
    button.clientHeight < 2 * parseFloat(getComputedStyle(button).lineHeight) + 24));
  await page.click("#showSheet");
  assert(await page.locator("#receipt").isVisible());
  await page.click("#showChat");
  await page.click("#audioToggle");
  await playing();
  assert.equal(audio.length, 4);
  assert.equal(audio.at(-1).id, "tutor-sheet");
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.click("#audioToggle");
  await page.click("#audioToggle");
  await page.route("**/api/audio", route => route.fulfill({status: 503}), {times: 1});
  await page.locator(".replay").last().click();
  await page.getByText(/Audio no disponible/).waitFor();
  assert.equal(audio.length, 5);
  await page.click("#audioToggle");
  await page.click("#end");
  await page.click("[value=cancel]");
  assert(await draft.isVisible());
  await page.click("#end");
  await page.click("[value=end]");
  await page.locator("#phase").waitFor();
  assert(!await draft.isVisible());
  const end = next();
  assert.equal(end.type, "end");
  message("summary", "¡Muy bien!", end.id);
  message("bye", "¡Hasta mañana!");
  tool("lesson", ["handover"], "private synthetic evidence");
  await page.getByText(/Clase terminada/).waitFor();
  assert(!await page.getByText(/private/).count());
  await playing();
  await page.getByText("¡Hasta mañana!").waitFor();
  assert.equal(audio.at(-1).id, "tutor-summary");
  // Both texts are already visible. Finish the first clip before fetching the next.
  await page.evaluate(() => {
    const player = Array.from(window.players).find(p => !p.paused);
    player.currentTime = player.duration;
  });
  await page.waitForFunction(() => window.players.size === 3);
  await playing();
  assert.equal(audio.at(-1).id, "tutor-bye");
  await page.route("**/api/state", route => route.fulfill({json: {
    session: "new", phase: "active", speech: true, messages: [
      {id: "tutor-new", role: "tutor", text: "¡Buenas!", time: new Date().toISOString()}
    ]
  }}));
  await page.getByText("¡Buenas!").waitFor();
  assert.equal(await page.locator("#audioToggle").getAttribute("aria-pressed"), "false");
  assert(await page.evaluate(() => Array.from(window.players).every(p => p.paused && !p.src)));
  assert.equal(audio.length, 7);
  assert.deepEqual(errors, []);
}

(async () => {
  const browser = await chromium.launch();
  try {
    await check(browser);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
