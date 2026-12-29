# Spanish lessons

Plan in English with the orchestrator, speak Latin American Spanish with a fresh tutor in another terminal window and answer exercises in your browser. The orchestrator reviews your answers and saves progress in a separate private GitHub repository.

## First lesson on a local Docker host

Use a trusted single-user machine with a desktop browser, Bash, Git, curl, Docker Desktop running Linux containers with Compose v2, and an account with Codex access. For new host forwarders, have Node.js 22 with npm and a Git HTTPS credential helper ready. The first build downloads the provider CLIs and includes tmux and kkt.

**Review the checkout and prompts before starting.** Codex runs inside Docker with command approvals and sandboxing disabled. All roles share the same Unix account and can access the writable checkout, learner files and sign-ins. Keep unrelated secrets out of the checkout.

### 1. Connect your private records

Run these commands on the Docker host. Keep this shell in the public teaching checkout for the rest of the guide.

```bash
docker compose version
docker info >/dev/null
git clone https://github.com/sam-mfb/spanish-teacher.git
cd spanish-teacher
cp settings.env.example settings.env
```

In the ignored `settings.env`, use these values. Replace `OWNER/PRIVATE-REPO` with your existing dedicated **private** GitHub repository. Your GitHub account needs read and push access. Leave credentials out of the URL. Exported shell variables override the file.

```dotenv
LEARNER_REPO=https://github.com/OWNER/PRIVATE-REPO.git
SPANISH_VOLUME_PREFIX=spanish
CLASSROOM_BIND=127.0.0.1
CLASSROOM_PORT=8080
GIT_CREDENTIAL_FORWARDER_SERVER=host.docker.internal:38274
OAUTH2_FORWARDER_SERVER=host.docker.internal:48272
```

The container initializes or updates `/data/learning` itself. Never clone learner files into the public checkout. For a synthetic Docker test, set `LEARNER_REPO=` instead. That mode refuses learner remotes and keeps commits local. Run `./down` before switching modes. Personal mode has separate volumes and sign-ins. Choose a unique `SPANISH_VOLUME_PREFIX` for each learner.

### 2. Prepare host forwarding

Both servers listen on host loopback. Keep them private. The Git forwarder returns credentials over unauthenticated plaintext HTTP. Use only trusted containers and local accounts. Native Linux bridge networking may need extra setup [below](#troubleshooting).

**Already running docker-dev?** Reuse its [forwarders](https://github.com/sam-mfb/docker-dev/blob/main/fwd_servers.sh) on the ports above. Check the whitelist and restart the OAuth server if you change it. Skip duplicate installs and starts. The helper enables passthrough for other clients. Codex only needs browser OAuth.

For a new setup, check that host Git can read the private repository over HTTPS. If your organization disallows device login, use its approved Git HTTPS credential helper. GitHub CLI web sign-in can require a device code. If you already have an authorized GitHub CLI session, `gh auth setup-git` can configure it as the host Git helper.

```bash
git ls-remote https://github.com/OWNER/PRIVATE-REPO.git HEAD
npm install -g git-credential-forwarder@1.8.0 oauth2-forwarder@1.9.4
```

Before starting OAuth, create a minimal whitelist in `~/.config/oauth2-forwarder/` on Linux (or under `$XDG_CONFIG_HOME`) or `~/Library/Application Support/oauth2-forwarder/` on macOS. This Bash block leaves existing files untouched. If it prints a path, add `"auth.openai.com"` to that file’s `domains` array, preserving other entries. An empty array disables filtering.

```bash
cfg="${XDG_CONFIG_HOME:-$HOME/.config}/oauth2-forwarder"
if [[ $(uname -s) == Darwin ]]; then
  cfg="$HOME/Library/Application Support/oauth2-forwarder"
fi
file="$cfg/whitelist.json"
if [[ ! -e "$file" && -e "$HOME/.oauth2-forwarder/whitelist.json" ]]; then
  file="$HOME/.oauth2-forwarder/whitelist.json"
fi
if [[ -e "$file" ]]; then
  printf 'Check existing whitelist: %s\n' "$file"
else
  (umask 077 && mkdir -p "$cfg" && set -C &&
    printf '%s\n' '{"domains":["auth.openai.com"]}' > "$file")
fi
```

Run each server in its own host terminal and leave it running. Confirm the OAuth startup message says the whitelist is enabled and includes `auth.openai.com`.

```bash
GIT_CREDENTIAL_FORWARDER_PORT=38274 gcf-server
```

```bash
OAUTH2_FORWARDER_PORT=48272 OAUTH2_FORWARDER_PASSTHROUGH=false o2f-server
```

Back in the checkout, check both listeners. An HTTP error response at the root still confirms connectivity. No credentials are requested.

```bash
for port in 38274 48272; do
  curl --noproxy '*' -sS --max-time 3 -o /dev/null -w "$port HTTP %{http_code}\n" "http://127.0.0.1:$port/"
done
```

### 3. Start Docker and sign in

```bash
./up --no-team
./status
```

Look for a healthy service, a classroom URL, `idle`, and both `gcf` and `o2f` reachable from Docker. No agent sessions yet is normal. Successful setup verifies repository privacy and initializes the private message bus. You can ignore the GitHub CLI login warning if setup loaded your private records through forwarded Git credentials.

```bash
./login
```

Complete Codex sign-in in the host browser and wait for terminal confirmation. Compose uses `o2f-browser` to relay the callback. Leave host loopback port 1455 free during login. All Codex roles reuse the container profile in `/data/profiles/codex`.

```bash
./up
./status
./attach
```

Expect `orchestrator` and `classroom` windows. The tutor appears when a lesson starts.

### 4. Try one exercise

1. In tmux press **Ctrl+B**, release, then **w**. Select `classroom` with the arrows and Enter. Complete Codex onboarding and confirm the folder trust prompt only after verifying the workspace. Switch back to `orchestrator` the same way and complete its prompts. Check each fresh tutor window too.
2. Give your preferred name and goals. Try “I’m a beginner with ten minutes. Start a lesson on ordering lunch in Mexico and include one classroom exercise.”
3. When the orchestrator confirms the lesson, switch to `tutor`. Try “Quiero pedir el almuerzo. ¿Podemos hacer un ejercicio?” Open [the classroom](http://127.0.0.1:8080/) on the host or use the URL from `./status`. Wait for the question, submit once and return to the tutor for feedback.
4. Say “Terminemos la clase. Escribe el resumen.” Once the tutor finishes its handover, return to `orchestrator` and ask for a debrief and sync. It assesses the evidence, stops the tutor and pushes your records. Verify `./status` shows `idle` and check the new commit in your private repository.

Run host commands such as `./status` from a second terminal in the checkout, or detach first. Press **Ctrl+B**, release, then **d** to detach without stopping anything. Rejoin from the host with `./attach` (orchestrator) or `./attach tutor`. Use `./down` after the debrief to stop the tutor container and preserve the volumes. Stop standalone forwarders with Ctrl+C when finished. Next time restart the forwarders, run `./up` and `./attach`.

## Troubleshooting

- **Linux permissions**. The image defaults to UID 1002. On native Linux with a different host UID, grant access to this trusted checkout including Git metadata with the ACL tools below. Run `getent passwd 1002` separately first. Do not grant access if that UID belongs to another user. Run these commands only in the teaching checkout. Ubuntu Noble may already use UID 1000, so blindly overriding the Dockerfile’s `USER_UID` can break `useradd`. If Git reports dubious ownership, verify the mount and run `docker compose --env-file settings.env exec --user root tutor git config --system --add safe.directory /opt/spanish` on the host. This trusts just that path for all roles until the container is recreated.

  ```bash
  setfacl -R -m u:1002:rwX .
  find . -type d -exec setfacl -m "d:u:1002:rwx,d:u:$(id -u):rwx" {} +
  ```

- **Host checks pass but Docker cannot connect**. On native Linux, `host.docker.internal` typically resolves to a bridge gateway that cannot reach host loopback. Use Docker Desktop with host loopback access or a private, access-controlled relay reachable only by this container. Set the corresponding `host:port` values in `settings.env` and rerun `./up --no-team`. Never expose the forwarders to the LAN.
- **Learner setup failed**. Confirm the private URL, GitHub permissions and host helper. If your organization permits GitHub device login and the service is up, you can instead run `./login github` and follow GitHub’s browser instructions manually, then repeat `./up --no-team`. For automatic opening of GitHub’s device page, the host forwarder needs passthrough and `github.com` in the whitelist.
- **Codex browser missing or callback stalled**. Check `./status`, the host whitelist startup message and port 1455. Restart the OAuth server after edits and retry `./login`. No callback port mapping is needed.
- **No exercise or missing window**. Check `./status`, inspect `./attach classroom` for prompts and confirm the tutor requested an exercise. Service health covers kkt and the web server. Inspect `docker compose --env-file settings.env logs tutor` for startup failures. After an interruption, ask the orchestrator to review the active lesson before starting another. Use `./up` to restore missing persistent roles. The development scripts below use separate state and a different port.

## Request maintenance

Between lessons, ask the orchestrator for a specific change. For example, “Have the developer improve the classroom keyboard controls and test them.” The orchestrator sends one task at a time over a private kkt channel. A fresh Codex developer runs in a detached `developer` window in the same `spanish` tmux session, reports back and exits. In Docker, sign in once with `./login` for the developer even if you chose another provider for the orchestrator. Both Docker modes require the container login. Only `scripts/dev-up` reuses the host Codex login.

- Choose **teacher** for software, prompts, tests and configuration in the public checkout. Use synthetic examples and keep personal information out of these changes.
- Choose **learner** for repairs to private records in the learner checkout. Ordinary lesson planning, assessment and sync stay with the orchestrator.

Finish the debrief before requesting maintenance. Wait for the orchestrator to review the report, tests and Git diff before starting another lesson or shutting down. The developer leaves edits uncommitted. Ask the orchestrator explicitly to commit or publish maintenance changes. Review pending learner edits before the next debrief because routine sync can include them. For a requested teacher commit without a configured identity, provide the author name and email to use with `git -c user.name="NAME" -c user.email="EMAIL" commit` for that command only.

The repository choice sets the working directory and task scope. The developer shares the same full access as the other roles. The image includes Git, Python with virtual environments, Node.js and npm, build tools, ShellCheck and the Docker CLI with Compose for configuration checks. No Docker socket is mounted. Run image builds and container integration tests on the Docker host.

## Configuration and diagnostics

Use `settings.env` for local overrides. Shell environment values take precedence. Set `CLASSROOM_PORT` to change the published host port. The classroom listens on port 8080 in the container. By default, `CLASSROOM_BIND=127.0.0.1` limits the published port to host loopback.

**The classroom has no authentication.** Setting `CLASSROOM_BIND=0.0.0.0` publishes it on every host IPv4 interface. Anyone who can reach the port can view exercises and answers or submit answers. Restrict access to trusted devices before enabling this. Open the Docker host’s reachable IP address and published port in your browser.

kkt stays on container loopback at `http://localhost:7420/mcp`. Run `./up` after changing settings. Recreating the service ends running terminals.

The [team configuration](config/team.json) selects the provider, model and instructions for the three lesson roles. The on-demand developer uses [separate instructions](agents/developer/AGENT.md). Codex is the default. For Claude, Muse, Antigravity or OpenCode, use `./login orchestrator`, `./login classroom` or `./login tutor` after configuring that role. Complete sign-in and exit the interactive client. Each non-Codex role uses its own home under `/data/profiles/agents/<role>/<provider>`. Check for permission or onboarding prompts in each window. To apply changed instructions to running agents, finish the lesson, then run `./down` and `./up`.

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

## Development only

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

### Local Codex test mode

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
