"use strict";

const byId = id => document.getElementById(id);
const form = byId("worksheet");
const draft = byId("draft");
const chatError = byId("chatError");
const historyBox = byId("history");
const main = document.querySelector("main");
const dialog = document.querySelector("dialog");
const submit = form.querySelector("[type=submit]");
const questions = byId("questions");
const error = byId("error");
let retry;
let state;
let poll;
let sending = false;

// Avoid announcing unchanged status text on every background refresh.
function statusText(node, text) {
  if (node.textContent !== text) node.textContent = text;
}

function element(tag, text = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

function accents(input) {
  const keys = element("div", "", "keys");
  for (const symbol of "áéíóúüñ¿¡") {
    const key = element("button", symbol);
    key.type = "button";
    key.addEventListener("click", event => {
      input.focus();
      if (input.value.length - (input.selectionEnd - input.selectionStart) >= input.maxLength) return;
      input.setRangeText(event.shiftKey ? symbol.toUpperCase() : symbol,
        input.selectionStart, input.selectionEnd, "end");
      input.dispatchEvent(new Event("input", {bubbles: true}));
    });
    keys.append(key);
  }
  return keys;
}

function question(q, index) {
  const group = element("fieldset");
  const legend = element("legend");
  legend.append(element("span", index + 1, "number"), element("span", q.prompt));
  group.append(legend);
  const name = "answer-" + q.id;
  if (state.submission) {
    group.append(element("p", state.submission.answers[q.id], "answer"));
  } else if (q.type === "choice") {
    for (const option of q.options) {
      const label = element("label", "", "option");
      const input = element("input");
      Object.assign(input, {type: "radio", name, value: option, required: true});
      label.append(input, element("span", option));
      group.append(label);
    }
  } else {
    const long = q.type === "longtext";
    const input = element(long ? "textarea" : "input");
    if (!long) input.type = "text";
    Object.assign(input, {
      name, required: true, maxLength: long ? 4000 : 500,
      placeholder: "Escribe tu respuesta…", autocomplete: "off", spellcheck: false
    });
    input.setAttribute("aria-label", q.prompt);
    group.append(input, accents(input));
  }
  return group;
}

function updateProgress(validate = false) {
  const data = new FormData(form);
  const answers = Object.create(null);
  let firstMissing;
  state.exercise.questions.forEach(({id}, index) => {
    const value = data.get("answer-" + id);
    const group = questions.children[index];
    if (value?.trim()) {
      answers[id] = value;
      group.classList.remove("invalid");
    } else if (validate) {
      group.classList.add("invalid");
      firstMissing ??= group;
    }
  });
  const total = questions.childElementCount;
  const count = Object.keys(answers).length;
  byId("count").max = total;
  byId("count").value = count;
  byId("summary").textContent = `Respuestas: ${count} de ${total}`;
  error.textContent = "";
  if (firstMissing) {
    error.textContent = "Completa todas las respuestas antes de enviar.";
    firstMissing.querySelector("input, textarea").focus();
    return null;
  }
  return answers;
}

function worksheet(previous) {
  const {session, exercise, submission} = state;
  const receipt = byId("receipt");
  receipt.hidden = !submission;
  if (submission) {
    statusText(receipt, "Respuestas guardadas. Revisa los comentarios en el chat.");
  }
  // Chat activity and polling must preserve worksheet drafts and focus.
  if (previous?.session === session && previous.exercise?.id === exercise?.id &&
      Boolean(previous.submission) === Boolean(submission)) return;

  byId("stage").textContent = submission ? "Tus respuestas" : session ? "Ejercicio" : "Aula virtual";
  byId("title").textContent = exercise?.title ?? (session ? "Práctica escrita" : "¡Hola!");
  byId("instructions").textContent = exercise ? exercise.instructions ?? "" : session
    ? "Cuando tu tutor comparta un ejercicio, lo verás aquí."
    : "Pide al orquestador que inicie una clase. Tu chat y tus ejercicios aparecerán aquí.";
  form.hidden = !exercise;
  form.classList.toggle("review", Boolean(submission));
  questions.replaceChildren(...(exercise?.questions.map(question) ?? []));
  error.textContent = "";
  if (exercise && !submission) updateProgress();
  byId("sheet").scrollTop = 0;
  byId("showSheet").textContent = exercise && !submission ? "Ejercicio •" : "Ejercicio";
}

function showSheet(open) {
  main.classList.toggle("showSheet", open);
  byId("showChat").setAttribute("aria-pressed", String(!open));
  byId("showSheet").setAttribute("aria-pressed", String(open));
  if (!open) {
    byId("showChat").textContent = "Chat";
    historyBox.scrollTop = historyBox.scrollHeight;
  }
}

function conversation(previous) {
  const messages = state.messages;
  const start = previous?.messages.length ?? 0;
  if (!messages.length) {
    if (!historyBox.childElementCount) {
      historyBox.append(element("p", "¡Hola! Tu tutor te saludará aquí.", "empty"));
    }
    return;
  }
  if (start === messages.length) return;
  const nearBottom = historyBox.scrollHeight - historyBox.scrollTop - historyBox.clientHeight < 60;
  if (!start) historyBox.replaceChildren();
  for (const message of messages.slice(start)) {
    if (message.role === "end") {
      historyBox.append(element("p", message.text, "empty"));
      continue;
    }
    const bubble = element("div", "", "bubble " + message.role);
    const time = new Date(message.time).toLocaleTimeString("es", {hour: "2-digit", minute: "2-digit"});
    const speaker = message.role === "tutor" ? "Tutor" : "Tú";
    bubble.append(element("small", speaker + " · " + time), element("p", message.text));
    if (message.role === "tutor" && window.tutorAudio) {
      const replay = element("button", "Escuchar", "replay");
      replay.onclick = () => window.tutorAudio.replay(message.id);
      bubble.append(replay);
    }
    historyBox.append(bubble);
    if (message.role === "tutor" && main.classList.contains("showSheet")) {
      byId("showChat").textContent = "Chat •";
    }
  }
  if (!start || nearBottom || messages.at(-1).role === "learner") {
    historyBox.scrollTop = historyBox.scrollHeight;
  }
}

function controls() {
  const closed = state.phase !== "active";
  byId("end").hidden = closed;
  byId("end").disabled = sending;
  byId("composer").hidden = closed;
  draft.readOnly = sending;
  byId("send").disabled = sending || closed || !draft.value.trim();
  for (const key of byId("letters").querySelectorAll("button")) key.disabled = sending;
  submit.hidden = closed;
  submit.disabled = sending;
  for (const group of questions.children) group.disabled = sending || closed;
}

function render(next) {
  let previous = state;
  state = next;
  if (previous?.session !== state.session) {
    previous = null;
    dialog.close("cancel");
    retry = null;
    draft.value = "";
    chatError.textContent = "";
    historyBox.replaceChildren();
    showSheet(false);
  }
  if (retry && state.messages.some(m => m.id === "learner-" + retry.id)) {
    if (draft.value === retry.text) draft.value = "";
    retry = null;
    chatError.textContent = "";
  }
  const idle = !state.session;
  main.classList.toggle("idle", idle);
  byId("chat").hidden = idle;
  document.querySelector("nav").hidden = idle;
  const phase = byId("phase");
  phase.hidden = state.phase === "active" || idle;
  if (!phase.hidden) {
    dialog.close("cancel");
    chatError.textContent = "";
    statusText(phase, state.phase === "ending"
      ? "Solicitud de cierre guardada. Espera aquí el resumen."
      : "Clase terminada. Vuelve al orquestador en la terminal para comentar la clase y guardar tu progreso.");
  }
  statusText(byId("activity"), state.phase === "active" && state.waiting ? "En espera de respuesta" : "");
  if (!idle) conversation(previous);
  window.tutorAudio?.update(state, previous);
  worksheet(previous);
  controls();
}

function connection(online) {
  const status = byId("connection");
  status.classList.toggle("online", online);
  const message = online ? "En línea" : "Reconectando…";
  statusText(status, message);
  if (!online && !state) byId("title").textContent = "Buscando conexión…";
}

async function refresh() {
  if (sending || poll) return;
  poll = new AbortController();
  const timeout = setTimeout(() => poll.abort(), 8000);
  try {
    const response = await fetch("/api/state", {signal: poll.signal});
    if (!response.ok) throw new Error();
    const next = await response.json();
    if (!poll.signal.aborted) {
      render(next);
      connection(true);
    }
  } catch {
    if (!sending) connection(false);
  } finally {
    clearTimeout(timeout);
    poll = null;
  }
}

async function send(action, data) {
  if (sending || state.phase !== "active") return;
  sending = true;
  poll?.abort();
  const problem = action === "submit" ? error : chatError;
  problem.textContent = "";
  const button = action === "submit" ? submit : byId(action === "end" ? "end" : "send");
  const label = button.textContent;
  button.textContent = "Enviando…";
  controls();
  try {
    const response = await fetch("/api/" + action, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({session: state.session, ...data}),
      signal: AbortSignal.timeout(12000)
    });
    if (response.status === 409) {
      problem.textContent = "La clase cambió. Actualizando…";
    } else if (!response.ok) {
      problem.textContent = "No se pudo guardar. Revisa el texto e inténtalo de nuevo.";
    } else {
      render(await response.json());
      connection(true);
    }
  } catch {
    connection(false);
    problem.textContent = "No pudimos confirmar el envío. Comprueba la conexión y vuelve a intentarlo.";
  } finally {
    sending = false;
    button.textContent = label;
    controls();
    refresh();
  }
}

// Also works over HTTP on a trusted LAN, where randomUUID may be unavailable.
function newId() {
  return Array.from(crypto.getRandomValues(new Uint32Array(4)), n => n.toString(16).padStart(8, "0")).join("");
}

byId("showChat").onclick = () => showSheet(false);
byId("showSheet").onclick = () => showSheet(true);
byId("end").onclick = () => dialog.showModal();
dialog.addEventListener("submit", event => {
  event.preventDefault();
  dialog.close();
  if (event.submitter?.value === "end") {
    showSheet(false);
    send("end", {id: "finish"});
  }
});
byId("letters").append(accents(draft));
draft.addEventListener("input", controls);
draft.addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    byId("composer").requestSubmit();
  }
});
byId("composer").addEventListener("submit", event => {
  event.preventDefault();
  if (sending || !draft.value.trim()) return;
  if (retry?.text !== draft.value) retry = {id: newId(), text: draft.value};
  send("message", retry);
  draft.focus();
});
form.addEventListener("input", () => updateProgress());
form.addEventListener("submit", event => {
  event.preventDefault();
  if (sending || state.submission) return;
  const answers = updateProgress(true);
  if (answers) send("submit", {exercise_id: state.exercise.id, answers});
});

refresh();
setInterval(refresh, 1800);
window.addEventListener("online", refresh);
