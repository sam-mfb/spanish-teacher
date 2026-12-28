# Spanish lessons

Plan a lesson in English in the orchestrator's terminal. Speak Latin American Spanish with a fresh tutor in a second terminal window. When the tutor sets an exercise, answer it in your browser and return to the tutor for feedback. The classroom agent prepares exercises and the web server records your answers. Only the orchestrator assesses progress and plans future reviews.

## Choose where to keep your lessons

This public `spanish-teacher` checkout contains the teaching software and instructions. The orchestrator keeps your profile, progress and lesson evidence in a **separate Git repository** at `/data/learning` inside Docker. Never put learner files or sign-in details in the public checkout.

- **Local test** is the default. With `LEARNER_REPO` empty, learner Git works entirely within the learning volume. It refuses a configured remote and never pushes. Use synthetic answers for testing.
- **Personal lessons** require a private GitHub repository you control. Create a dedicated private repository, copy [settings.env.example](settings.env.example) to the ignored `settings.env` and set `LEARNER_REPO=https://github.com/OWNER/REPO.git` before starting. Use a plain HTTPS URL without embedded credentials. Grant the forwarded GitHub account read and write access or use `./login github` as described below.

Run `./down` before switching modes. Personal mode selects separate volumes for records, messages and sign-ins, so log in again on first use. Test lessons stay local. To switch learners, also choose a fresh `SPANISH_VOLUME_PREFIX` for each person. Return to the previous settings to reopen their volumes.

## First run

Use Bash and Docker Compose v2 with a running Docker Engine. Run the commands from this checkout. The first build downloads the image, tools and provider CLIs. The container runs as UID 1002 and needs write access to the checkout, including its Git metadata for Git operations. On Linux, check ownership or grant that UID appropriate access before starting.

**Use a trusted checkout and trusted prompts.** The orchestrator can change the actual repository. All roles share a Unix account and can access the mounted files, profiles and credentials. Codex runs without interactive command approvals or its own filesystem sandbox inside the container. Review local changes and keep unrelated secrets out of the checkout.

Before the first Codex login, [configure browser forwarding](#browser-forwarding-and-optional-github-access) on the Docker host. For the default Codex team on a normal host checkout, run these commands once. If working inside the development container, use the nested workspace commands below instead.

```bash
./up --no-team
./login
./up
./attach
```

`./up --no-team` starts the private kkt server and classroom website, checks the host services, initializes the learner checkout and provisions four kkt identities. In personal mode, if setup stops because GitHub access is missing, the service is already running. Run `./login github`, then repeat `./up --no-team` to finish setup. With unchanged settings, startup leaves an existing team running. `./login` runs `codex login` for browser OAuth. Complete sign-in in the Docker host’s browser and wait for the terminal to confirm success. All Codex roles share one container-only profile at `/data/profiles/codex`. Fresh tutors and developers reuse that login. No host Codex files are needed.

### Nested development workspace

When the checkout is on the external Docker volume `dev-workspace`, use Docker with volume subpath support. In each shell, change directories and define this helper to pass both Compose files through sudo.

```bash
cd /workspace/spanish/spanish
spanish_dev() { sudo -n env COMPOSE_FILE=compose.yml:compose.workspace.yml "$@"; }
spanish_dev ./up --no-team
spanish_dev ./login
spanish_dev ./up
spanish_dev ./attach
```

Prefix subsequent commands with `spanish_dev` too, for example `spanish_dev ./attach tutor`, `spanish_dev ./status` and `spanish_dev ./down`. The published port belongs to the Docker host.

## Take a lesson

`./attach` defaults to the orchestrator, even if you last detached from another window.

1. On your first visit, share the name and preferences you want saved in `profile.md`. Tell the orchestrator your goal, for example “I have ten minutes. Help me order lunch in Mexico.” Ask it to start the lesson. It writes a briefing and launches a tutor for this lesson.
2. Press **Ctrl+B**, release, then **D** to detach from tmux. Run `./attach tutor` and continue in Spanish.
3. For exercises, open [the classroom](http://127.0.0.1:8080/) on the Docker host. Leave it open between exercises. Submit once and return to the tutor terminal. The page updates as exercises arrive. `./status` shows the actual URL, active lesson ID or idle state, and tmux windows.
4. Ask the tutor to finish and write its handover. Detach and run `./attach orchestrator`. Ask for a debrief. The orchestrator reviews the evidence, closes the lesson, stops the tutor, updates progress and syncs the learner repository.

Use `./up` on subsequent days. It launches missing persistent roles. `./attach classroom` is useful for inspecting the exercise agent. `./down` stops the service and preserves all three data volumes. Native terminal processes end on shutdown. After an interruption, check `./status` and ask the orchestrator to review the active lesson before starting another. A new lesson requires the previous assessment to be complete.

## Request maintenance

Between lessons, ask the orchestrator for a specific change. For example, “Have the developer improve the classroom keyboard controls and test them.” The orchestrator sends one task at a time over a private kkt channel. A fresh Codex developer runs in a detached `developer` window in the same `spanish` tmux session, reports back and exits. In Docker, sign in once with `./login` for the developer even if you chose another provider for the orchestrator. Local test mode reuses the host Codex login.

- Choose **teacher** for software, prompts, tests and configuration in the public checkout. Use synthetic examples and keep personal information out of these changes.
- Choose **learner** for repairs to private records in the learner checkout. Ordinary lesson planning, assessment and sync stay with the orchestrator.

Finish the debrief before requesting maintenance. Wait for the orchestrator to review the report, tests and Git diff before starting another lesson or shutting down. The developer leaves edits uncommitted. Ask the orchestrator explicitly to commit or publish maintenance changes. Review pending learner edits before the next debrief because routine sync can include them. For a requested teacher commit without a configured identity, provide the author name and email to use with `git -c user.name="NAME" -c user.email="EMAIL" commit` for that command only.

The repository choice sets the working directory and task scope. The developer shares the same full access as the other roles. The image includes Git, Python with virtual environments, Node.js and npm, build tools, ShellCheck and the Docker CLI with Compose for configuration checks. No Docker socket is mounted. Run image builds and container integration tests on the Docker host.

## Configuration and diagnostics

Use `settings.env` for local overrides. Shell environment values take precedence. Set `CLASSROOM_PORT` to change the published host port. The classroom listens on port 8080 in the container. By default, `CLASSROOM_BIND=127.0.0.1` limits the published port to host loopback.

**The classroom has no authentication.** Setting `CLASSROOM_BIND=0.0.0.0` publishes it on every host IPv4 interface. Anyone who can reach the port can view exercises and answers or submit answers. Restrict access to trusted devices before enabling this. Open the Docker host’s reachable IP address and published port in your browser.

kkt stays on container loopback at `http://localhost:7420/mcp`. Run `./up` after changing settings. Recreating the service ends running terminals.

The [team configuration](config/team.json) selects the provider, model and instructions for the three lesson roles. The on-demand developer uses [separate instructions](agents/developer/AGENT.md). Codex is the default. For Claude, Muse, Antigravity or OpenCode, use `./login orchestrator`, `./login classroom` or `./login tutor` after configuring that role. Complete sign-in and exit the interactive client. Each non-Codex role uses its own home under `/data/profiles/agents/<role>/<provider>`. Check for permission or onboarding prompts in each window. To apply changed instructions to running agents, finish the lesson, then run `./down` and `./up`.

### Browser forwarding and optional GitHub access

The image includes clients for [docker-dev's forwarding services](https://github.com/sam-mfb/docker-dev/blob/main/fwd_servers.sh). Codex sign-in requires the OAuth forwarder. Personal mode needs GitHub access through the Git credential forwarder or a GitHub CLI login. Local learner Git needs neither.

- Run the servers privately on the Docker host. The Git credential forwarder transports credentials in plaintext. Set `GIT_CREDENTIAL_FORWARDER_SERVER` and `OAUTH2_FORWARDER_SERVER` in `settings.env` if the default addresses differ.
- Allow `auth.openai.com` in the host OAuth allowlist before starting `o2f-server`. See [settings.env.example](settings.env.example). Codex needs no passthrough mode. Compose sets `BROWSER=o2f-browser` to open the sign-in page on the host and relay the callback to the container. Keep host loopback port 1455 free during login. If the browser fails to open, check `./status` and the host allowlist, then retry `./login`.
- Git uses the GitHub HTTPS credential helpers. For the GitHub CLI's own session, run `./login github`. Use `./status` to check connectivity and GitHub authentication.

A healthy service checks both kkt and the web server. Confirm agent delivery separately by completing an exercise. If startup fails, inspect `docker compose logs tutor`. If a window is missing, inspect `./status` and recheck provider sign-in.

## Storage

With the default prefix, local mode uses the volumes below. Personal mode inserts `-personal` after the prefix, for example `spanish-personal-learning`. Changing only the URL does not select a new personal volume.

| Named volume | Container path | Contents |
| --- | --- | --- |
| `spanish-kkt` | `/data/kkt` | Private messages, keys, identities and recovery files |
| `spanish-profiles` | `/data/profiles` | GitHub and provider sign-ins, configuration and session history |
| `spanish-learning` | `/data/learning` | Lesson records and progress |

The host checkout mounts writable at `/opt/spanish`. In the container, `SPANISH_LEARNING` points to the separate learning volume. The active lesson ID in `current` stays local.

- On startup, `scripts/learner init` checks the configured remote and requires GitHub to confirm the repository is private. It updates a clean checkout by fast-forward only and preserves local edits.
- After debrief, the orchestrator runs `scripts/learner sync`. It commits changes to `profile.md`, `progress.md`, `review.md` and each session’s `briefing.md`, `observations.md`, `exercises.jsonl`, `handover.md` and `assessment.md` under `sessions/<id>/`. Personal mode also pushes to the private repository.
- If a push fails, retain the volume. Check connectivity, repository privacy and account access, then ask the orchestrator to rerun `scripts/learner sync` to retry pending commits. If histories diverge, review both histories before reconciling them. Avoid force pushes and resets.

Back up all three volumes securely with the service stopped. A learner push omits live state, sign-ins and messages. For isolated test deployments, leave `LEARNER_REPO` blank and choose a unique `SPANISH_VOLUME_PREFIX`, Compose project name and host port.

## Local Codex test mode

Run from a trusted checkout with Python 3, Git, tmux, kkt and a signed-in Codex CLI. **Agents run directly on the host with full access and no approval prompts.** They use your Codex login (`CODEX_HOME`, default `~/.codex`). Use an existing tmux session named `spanish` or create one first.

```bash
tmux has-session -t =spanish 2>/dev/null || tmux new-session -d -s spanish
scripts/dev-up
tmux attach -t spanish:orchestrator
```

Open http://127.0.0.1:18080/ for the classroom. Detach with Ctrl-b then d. Run `scripts/dev-down` with the same state directory to close the test windows and keep the data.

`SPANISH_DEV_STATE` defaults to `~/.local/state/spanish-test`. Its `learning/` and `kkt/` directories hold the local learner Git repository and messages separately from Docker. Test mode ignores `LEARNER_REPO`. Override `SPANISH_KKT_PORT` (17420) or `CLASSROOM_PORT` (18080) for port conflicts. Keep `CLASSROOM_HOST` at its default `127.0.0.1` for local access.

## Local checks

```bash
./tests/smoke.sh
python3 -B tests/learner.py
python3 -B tests/bus.py
python3 -B tests/developer.py
node --check classroom/static/app.js
docker compose config --quiet
```

The bus and developer tests use disposable kkt state. The developer test uses isolated tmux and simulated Codex. No provider login is required.
