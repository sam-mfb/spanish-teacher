"use strict";

// Consent and the playback queue belong to this page and lesson only.
window.tutorAudio = (() => {
  const get = id => document.getElementById(id);
  const bar = get("audioControls");
  const toggle = get("audioToggle");
  const pause = get("pause");
  const stop = get("stop");
  const speed = get("speed");
  const status = get("audioStatus");
  const queue = [];
  let session;
  let latest;
  let enabled = false;
  let first = true;
  let current;

  function clear() {
    if (current) {
      const {request, player, url} = current;
      current = null;
      request.abort();
      if (player) {
        player.pause();
        player.removeAttribute("src");
        player.load();
        URL.revokeObjectURL(url);
      }
    }
    pause.disabled = stop.disabled = true;
    pause.textContent = "Pausar";
    status.textContent = "";
  }

  function cancel() {
    queue.length = 0;
    clear();
  }

  function mute() {
    cancel();
    enabled = false;
    toggle.textContent = "Activar audio";
    toggle.setAttribute("aria-pressed", "false");
    document.body.classList.remove("listening");
  }

  function failed(item) {
    if (current !== item) return;
    mute();
    status.textContent = "Audio no disponible. Puedes volver a activarlo y elegir un mensaje.";
  }

  async function play(item) {
    pause.disabled = true;
    try {
      await item.player.play();
      if (current !== item) return;
      pause.textContent = "Pausar";
      status.textContent = "";
    } catch (error) {
      if (current !== item) return;
      if (error.name !== "NotAllowedError") return failed(item);
      // Keep the blob ready for a direct user gesture without another POST.
      pause.textContent = "Reproducir";
      status.textContent = "Pulsa Reproducir para escuchar.";
    }
    pause.disabled = false;
  }

  async function advance() {
    if (current || !queue.length) return;
    const item = current = {request: new AbortController()};
    stop.disabled = false;
    status.textContent = "Preparando audio…";
    const timeout = setTimeout(() => item.request.abort(), 35000);
    try {
      const response = await fetch("/api/audio", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({session, id: queue.shift()}),
        signal: item.request.signal
      });
      if (!response.ok) throw new Error();
      const blob = await response.blob();
      if (current !== item) return;
      const player = item.player = new Audio();
      player.onended = () => {
        if (current !== item) return;
        clear();
        advance();
      };
      player.onerror = () => failed(item);
      player.src = item.url = URL.createObjectURL(blob);
      player.playbackRate = Number(speed.value);
      play(item);
    } catch {
      failed(item);
    } finally {
      clearTimeout(timeout);
    }
  }

  toggle.onclick = () => {
    if (enabled) return mute();
    enabled = true;
    toggle.textContent = "Silenciar";
    toggle.setAttribute("aria-pressed", "true");
    const history = get("history");
    const atEnd = history.scrollHeight - history.scrollTop - history.clientHeight < 60;
    document.body.classList.add("listening");
    if (atEnd) history.scrollTop = history.scrollHeight;
    status.textContent = "";
    if (first && latest) queue.push(latest);
    first = false;
    advance();
  };
  stop.onclick = cancel;
  pause.onclick = () => {
    if (current.player.paused) return play(current);
    current.player.pause();
    pause.textContent = "Reanudar";
  };
  speed.onchange = () => {
    if (current?.player) current.player.playbackRate = Number(speed.value);
  };
  window.addEventListener("pagehide", mute);

  function update(state, previous) {
    bar.hidden = !state.session || !state.speech;
    if (session !== state.session) {
      mute();
      session = state.session;
      latest = null;
      first = true;
      speed.value = "1";
    }
    if (bar.hidden && enabled) mute();
    for (const message of state.messages.slice(previous?.messages.length ?? 0)) {
      if (message.role !== "tutor") continue;
      latest = message.id;
      if (enabled) queue.push(latest);
    }
    advance();
  }

  function replay(id) {
    if (!enabled) return;
    cancel();
    queue.push(id);
    advance();
  }

  return {update, replay};
})();
