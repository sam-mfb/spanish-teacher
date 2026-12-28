# Spanish tutor container

Run a private kkt server and a team of terminal agents in one Docker Compose service. The default [team](config/team.json) is empty. You can bring up the infrastructure before signing in to a provider. Teaching roles and the learner interface are still open design questions. See [plan.md](plan.md) for the longer-term plan.

## First run

Use Bash and Docker with Compose v2. Run these commands from the repository root. The first build needs internet access to the image registry, package sources and provider installers.

If you run Compose from a development container where the existing Docker volume `dev-workspace` supplies `/workspace` and this checkout is at `/workspace/spanish/spanish`, export the following before the first run and in each new shell. The override mounts just the `spanish/spanish` subdirectory read-only at `/opt/spanish`. It requires Compose and Docker Engine support for volume subpaths. Skip this step for ordinary host checkouts.

```bash
export COMPOSE_FILE=compose.yml:compose.workspace.yml
```

Start the infrastructure with an empty team.

```bash
cp settings.env.example settings.env  # only on first setup
./up --no-team
./status
```

The service is called `tutor`. Its kkt server listens on the container's loopback at `http://localhost:7420/mcp`. It is separate from any development kkt server. Compose publishes no ports. With an empty team, expect no tmux session.

### Forward browser logins to the host

Run the Git credential and OAuth forwarder servers on the Docker host. You can reuse [docker-dev's forwarder setup](https://github.com/sam-mfb/docker-dev/blob/main/fwd_servers.sh). The image includes the clients.

- Point `GIT_CREDENTIAL_FORWARDER_SERVER` and `OAUTH2_FORWARDER_SERVER` in `settings.env` at the host services. The defaults use `host.docker.internal` on ports 38274 and 48272 respectively. Keep both services private. The Git credential forwarder sends credentials in plaintext.
- On the host, configure the OAuth forwarding allowlist and enable `OAUTH2_FORWARDER_PASSTHROUGH=true` for device login. See [settings.env.example](settings.env.example) for example domains. Add only the verified login domains needed by your providers.
- Run `./up --no-team` after settings changes. The reachability checks can warn even when kkt is healthy. A reachable server alone does not verify a successful login.

Git uses the credential forwarder for GitHub HTTPS operations. The GitHub CLI has its own session. Use these commands to sign in and check it.

```bash
docker compose exec tutor gh auth login --hostname github.com --git-protocol https --web
docker compose exec tutor gh auth status --hostname github.com
```

For provider login, attach to the agent window as shown below and follow the provider prompts. Each agent and provider pair uses its own home under `/data/profiles/agents/<name>/<provider>`. Browser-aware tools can use `o2f-browser` to launch a browser on the host. Some clients require manual steps.

## Start a test agent

Create a nonempty instruction file in this checkout, for example `agents/probe/AGENT.md`. For an initial test, ask the agent to report its existing kkt identity and wait. Use this example in `config/team.json`.

```json
{
  "kkt_url": "http://localhost:7420/mcp",
  "agents": [
    {
      "name": "probe",
      "provider": "codex",
      "instructions": "agents/probe/AGENT.md",
      "model": "default",
      "enabled": true
    }
  ]
}
```

```bash
./up
./attach probe
```

Use Ctrl+B then D to detach. Use `./attach` to inspect the whole `spanish` tmux session. Provider choices are `codex`, `muse`, `agy`, `claude` and `opencode`. Each agent needs a unique name. Keep it stable to reuse the kkt identity. Omit `model` to use the provider default.

The launcher configures kkt for each selected client, registers missing identities and starts a tmux window per agent. Finish any interactive login or permission prompts in that window. Running the launcher again skips existing windows. To apply changes to existing agents or remove disabled ones, stop with `./down` and run `./up` again. This ends active sessions.

## State and limitations

The checkout is mounted read-only at `/opt/spanish`. Change instructions on the host. Rebuild the image when changing the Dockerfile or installers. The agy and Muse installers fetch their current releases.

| Named volume | Container path | Contents |
| --- | --- | --- |
| `spanish-kkt` | `/data/kkt` | Database, access keys, agent tokens and recovery files |
| `spanish-profiles` | `/data/profiles` | GitHub login, provider profiles and agent working directories |
| `spanish-learning` | `/data/learning` | Shared learner files |

`./down` preserves these volumes. Do not remove them unless you intend to erase the state. Protect backups as credentials. All processes run as the same non-root user. Separate working directories do not isolate secrets from other agents. Only run trusted agents and keep credentials out of the checkout.

Provider login, MCP permissions, idle message delivery and session resumption depend on the individual CLI. A healthy server and an open tmux window do not prove that the agent can receive messages. Verify a real exchange after authentication. End-to-end image builds, provider sign-ins and live cross-provider delivery still need testing on a Docker host.

## Local checks

With Python 3.10+ and Compose, these checks validate configuration without starting agents.

```bash
./tests/smoke.sh
docker compose config --quiet
```
