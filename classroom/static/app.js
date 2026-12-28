"use strict";

const byId = id => document.getElementById(id);
const form = document.querySelector("form");
const submit = form.querySelector("[type=submit]");
const questions = byId("questions");
const error = byId("error");
let state;
let poll;
let sending = false;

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
      updateProgress();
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

function render(next) {
  const {session, exercise, submission} = next;
  // Keep focus, selections and drafts intact across background refreshes.
  if (state?.session === session && state.exercise?.id === exercise?.id &&
      state.submission?.notified === submission?.notified) return;
  const justNotified = state?.submission && submission && state.exercise.id === exercise.id;
  state = next;
  const receipt = byId("receipt");
  receipt.hidden = !submission;
  if (submission) {
    receipt.textContent = submission.notified
      ? "¡Listo! Vuelve al chat con tu tutor para revisar las respuestas."
      : "Respuestas guardadas. Estamos avisando a tu tutor…";
    if (justNotified) return;
  }
  byId("stage").textContent = submission ? "Tus respuestas" : session ? "Clase en curso" : "Aula virtual";
  byId("title").textContent = exercise?.title ?? (session ? "Esperando el ejercicio" : "¡Hola!");
  byId("instructions").textContent = exercise ? exercise.instructions ?? "" : session
    ? "Sigue conversando con tu tutor. El ejercicio aparecerá aquí automáticamente."
    : "Abre una clase con tu orquestador. Cuando tu tutor comparta un ejercicio, lo verás aquí.";
  form.hidden = !exercise;
  form.classList.toggle("review", Boolean(submission));
  questions.replaceChildren(...(exercise?.questions.map(question) ?? []));
  if (exercise && !submission) updateProgress();
  window.scrollTo(0, 0);
}

function connection(online) {
  const status = byId("connection");
  status.classList.toggle("online", online);
  const message = online ? "En línea" : "Reconectando…";
  if (status.textContent !== message) status.textContent = message;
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

form.addEventListener("input", () => updateProgress());
form.addEventListener("submit", async event => {
  event.preventDefault();
  if (sending || state.submission) return;
  const answers = updateProgress(true);
  if (!answers) return;

  sending = true;
  poll?.abort();
  submit.disabled = true;
  submit.textContent = "Enviando…";
  for (const group of questions.children) group.disabled = true;
  try {
    const response = await fetch("/api/submit", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({session: state.session, exercise_id: state.exercise.id, answers}),
      signal: AbortSignal.timeout(12000)
    });
    if (response.status === 409) {
      error.textContent = "La clase cambió. Actualizando…";
    } else if (!response.ok) {
      error.textContent = "No se pudieron guardar las respuestas. Revisa el ejercicio e inténtalo de nuevo.";
    } else {
      render(await response.json());
      connection(true);
    }
  } catch {
    connection(false);
    error.textContent = "No pudimos confirmar el envío. Comprueba la conexión y vuelve a intentarlo.";
  } finally {
    sending = false;
    submit.disabled = false;
    submit.textContent = "Enviar respuestas";
    for (const group of questions.children) group.disabled = false;
    refresh();
  }
});

refresh();
setInterval(refresh, 2500);
window.addEventListener("online", refresh);
