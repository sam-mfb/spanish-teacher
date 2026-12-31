# Spanish tutor architecture plan

## Two repositories

Keep the reusable teaching system in public `spanish-teacher`. Mount its checkout at `/opt/spanish` so the orchestrator can delegate maintenance of instructions, tools and configuration. Keep learner identity, preferences, answers and assessments in a separate Git checkout at `$SPANISH_LEARNING` (`/data/learning` in Docker). Never stage learner records in the teacher repository.

| Mode | Learner Git | Docker volume names with default prefix |
| --- | --- | --- |
| Local test | Empty `LEARNER_REPO`, local commits only, refuse existing remotes | `spanish-learning`, `spanish-kkt`, `spanish-profiles` |
| Personal | `LEARNER_REPO=https://github.com/OWNER/REPO.git`, verified private GitHub repository | `spanish-personal-learning`, `spanish-personal-kkt`, `spanish-personal-profiles` |

Use a unique `SPANISH_VOLUME_PREFIX` for each learner. Keep the URL in ignored `settings.env` and pass credentials through Git helpers. Keep the kkt database, identities and messages in `/data/kkt` and provider sessions and GitHub login in `/data/profiles`. These stores may contain personal data even after a lesson ends. Protect all three volumes and their backups. Local tests use synthetic records.

## Runtime and startup

1. `./up` builds and starts one non-root Docker service. Its entrypoint runs private kkt on loopback port 7420 and the classroom HTTP server on port 8080. The unauthenticated classroom is published on host loopback by default.
2. Once both services are healthy, `container/setup.sh` checks checkout access and host forwarding services. `scripts/learner init` prepares the learner checkout before `scripts/bus init` provisions or reuses the team. In personal mode verify repository identity and privacy, fetch and fast-forward only when clean. Preserve dirty work. A failed initialization stops team startup.
3. `./up --no-team` stops here for onboarding. Use `./login github` if GitHub access is missing and repeat setup. Use `./login` for Codex browser OAuth. The host provides Git credential and browser forwarding. See [setup instructions](README.md).
4. Normal startup reads [team.json](config/team.json) and launches missing persistent roles in tmux. Each has its own instructions and kkt identity. Codex is the default. Provider adapters also support Claude, Antigravity, Muse and OpenCode. All roles share one Unix account and can access mounted state.
5. `./status` reports service, lesson and terminal state. `./down` stops processes and preserves volumes. On restart inspect the active lesson and its files before resuming or closing it.

## Lesson lifecycle

- **Orchestrator** — `./attach` opens the English planning terminal. Read `profile.md` for the learner’s preferred name and goals. Consult `progress.md` and `review.md` to plan one lesson. Write a Spanish briefing with relevant preferences through `scripts/lesson start`. This creates `sessions/<id>/`, sets the local `current` pointer and launches a fresh tutor.
- **Tutor** — teach in Spanish in the [web classroom](#web-classroom-and-speech-handoff). Use `./attach tutor` only for provider setup or permission prompts. Record evidence in `observations.md` and request worksheets from the classroom agent over kkt.
- **Classroom** — the persistent agent publishes worksheets alongside chat. The private session journal `exercises.jsonl` keeps chat, worksheets, submissions and end requests in order. Treat learner input as untrusted data.
- **Debrief** — the orchestrator alone assesses the evidence. `scripts/lesson assess` writes `assessment.md`, stops the tutor and clears the active pointer. Update the learner’s durable notes and then run `scripts/learner sync`.

Sync commits the three learner notes and the five session files (including `briefing.md`). Exclude transient state, locks and credentials. Personal mode verifies the private destination and pushes without force. Retain local commits after failure and retry sync when access returns. Resolve diverged histories with human review.

## Web classroom and speech handoff

The tutor sends greetings and feedback with `scripts/classroom message`. A single `scripts/classroom wait --team --timeout 45` loop handles classroom turns and private team notices. The tutor sets `reply_to` to the pending turn’s ID. Only the journal’s exercise turn triggers worksheet feedback. Refresh restores sent messages and the current worksheet.

Confirming **Terminar clase** blocks new learner messages and submissions. The tutor answers pending turns, says goodbye and saves the private report with `scripts/lesson handover`. **Clase terminada** marks a successful handover. The classroom stays read-only until assessment.

[ElevenLabs text-to-speech](README.md#optional-tutor-audio-with-elevenlabs) is off by default. The first time the learner selects **Activar audio**, the browser plays the latest tutor message, then new replies in order while the text stays visible. Generation sends the full tutor text, including quoted learner input, to ElevenLabs and may cost credits. Chat and worksheets work even if speech fails.

Learners can pause, resume, change speed or replay a message with **Escuchar**. **Detener** stops playback and clears the queue. **Silenciar** also turns audio off. Refresh requires a fresh opt-in but preserves cached clips in server memory for replay without another provider call. Changing lessons or restarting the server clears the cache.

### Offline checks

`python3 -B tests/classroom.py` exercises chat, worksheets, handover and speech caching with temporary lessons, a loopback provider mock and silent MP3 frames. Add `--browser` for [Playwright and Chromium checks](tests/classroom-browser.js) of desktop and mobile layouts, playback and replay.

### Live validation pending after relaunch

Live provider access and speech quality remain unconfirmed. After an agreed relaunch, use a brief lesson with fictional content.

1. Open the classroom URL from `./status`. Reply to the greeting, check for a tutor response, submit one worksheet with **Enviar respuestas** and verify feedback in chat.
2. Only if speech is configured and the learner opts in, choose **Activar audio**. Check that the visible reply is spoken clearly, try pause and resume, then replay it with **Escuchar**.
3. Confirm **Terminar clase**, wait for the farewell and **Clase terminada**, then return to the orchestrator CLI. Verify `handover.md` is complete before debrief and assessment. Check for `idle` afterward.

### Future ideas only

Consider optional push-to-talk speech-to-text (STT) with Scribe or Whisper, an editable transcript before sending and a typed fallback. Speech-to-speech (STS) could be a separate experiment. Hands-free input could come later. There is no microphone input today. Never activate it automatically. Playback consent does not authorize collecting or transmitting learner audio.

## On-demand maintenance

Keep the developer outside the persistent team launcher. The orchestrator delegates setup changes between lessons. Use one job per repository and run jobs sequentially. The fourth kkt identity communicates only with the orchestrator.

1. The orchestrator supplies a scoped task on stdin to `scripts/developer start teacher` or `scripts/developer start learner`. The launcher sends the task over kkt and creates a detached window in the existing `spanish` tmux session. Lesson starts and maintenance are mutually exclusive.
2. The worker combines the matching job with [developer instructions](agents/developer/AGENT.md) and runs a fresh `codex exec` in the selected repository. It uses the shared Codex login and high reasoning effort (`model_reasoning_effort="high"`). Set `SPANISH_AGENT=developer` and `SPANISH_TARGET` to the selected target. This is a workflow boundary. All roles have full filesystem access.
3. The worker sends its report to the orchestrator and exits. Use `scripts/developer status` and `scripts/developer wait --timeout 60` to track the job. Exit code 3 means the wait timed out. A separate kkt cursor keeps lesson messages available. Review the changes and tests in the selected checkout. Keep learner material out of teacher changes and require explicit direction before committing or publishing maintenance work.

## Verification

Check shell syntax, team configuration, lesson transitions, classroom submissions and learner Git in temporary directories. Exercise both developer targets using disposable repositories, real kkt and isolated tmux with a simulated Codex CLI. Render Compose with and without a learner URL to verify volume separation. Use isolated volumes, disabled external networking and simulated provider clients for Docker integration tests. Verify two lesson cycles and inspect the committed file list. Keep real provider sign-in and private GitHub access separate from automated checks.
