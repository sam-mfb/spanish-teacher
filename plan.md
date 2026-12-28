# Spanish tutor architecture plan

Run the tutor in one Docker container with a private Kashkeshet (kkt) server and a configurable team of agents. Keep the container, startup scripts, team configuration and future teaching instructions in this repository. Teaching roles, curriculum and learning records are future design work.

## Runtime

```text
Host login services ── Git credential and OAuth forwarders
                               │
                    Container login clients

./attach [agent] ── tmux ── native agent CLI

                 private kkt server (localhost:7420)
                    │          │          │
                 agent A    agent B    agent C
                    └──────────┼──────────┘
                       shared learning files
```

Each agent runs as a separate CLI process in a named tmux window. It has its own instructions, session and kkt identity. Agents exchange messages through kkt over MCP. A stable agent name ties the identity to its role so the provider can change independently.

Follow [assistant-container](https://github.com/sam-mfb/assistant-container) for the host commands, private server, tmux workflow, first-run provisioning and backups. Skip the second repository checkout, migration scripts, Tailscale sidecar, browser automation, office integrations and general development tools. Include both login forwarders from the outset.

Run as a non-root user. Bind-mount the checkout read-only so instructions and configuration can change without rebuilding the image. Give agents writable working directories outside the checkout. Keep kkt on container loopback. Login forwarding is independent of kkt.

## Proposed repository layout

```text
Dockerfile
compose.yml
.dockerignore
.gitignore
settings.env.example
README.md
plan.md
up  down  attach  status  backup  restore
container/
  entrypoint.sh    # Run kkt and handle shutdown
  forwarders.sh    # Configure and check host login services
  setup.sh         # Prepare state and configure clients
  start-team.sh    # Launch enabled agents
  lib.sh           # Shared shell functions
install/
  claude.sh  codex.sh  agy.sh  muse.sh  opencode.sh  kkt.sh
providers/
  claude.sh  codex.sh  agy.sh  muse.sh  opencode.sh
config/
  team.json
agents/
  README.md
scripts/
  kkt-agent.py     # Provision identities and team membership
tests/
  smoke.sh
```

Use Bash for container management, JSON for configuration and Python for structured kkt operations. Start without an additional application server, database or agent framework.

## GitHub and provider logins

Follow [assistant-container’s login setup](https://github.com/sam-mfb/assistant-container/blob/main/README.md) and reuse the host services. Install Git, GitHub CLI and both forwarder clients in the image. Document host setup and expose configurable host addresses in `settings.env.example`.

- Configure Git to use the host Git credential forwarder (`gcf`) for GitHub. Check GitHub CLI authentication separately with `gh auth status` and offer `gh auth login --web` when needed.
- Configure the OAuth forwarder (`o2f`) for browser-based GitHub and provider logins. Keep an allowlist of required destinations and test each client's actual login flow, including callbacks where applicable.
- Check both services during startup and in `./status`. Distinguish an unreachable forwarder from an expired login. Keep setup accessible through `./up --no-team` for first-time sign-in and troubleshooting.

## Provider support

Adapt the [docker-dev AI installers](https://github.com/sam-mfb/docker-dev/tree/main/install/steps/ai). Install all five clients in the image. Only require authentication for enabled providers.

| Client | Command | Installation |
| --- | --- | --- |
| Claude Code | `claude` | Native installer |
| OpenAI Codex | `codex` | npm with Node.js and bubblewrap |
| Antigravity | `agy` | Official installer |
| Muse Code | `muse` | Official installer |
| OpenCode | `opencode` | Adapt docker-dev installer, omit unrelated provider defaults |
| Kashkeshet | `kkt` | GitHub release installer |

Keep installation separate from runtime adapters. Each adapter handles login checks, MCP configuration, model selection, instruction loading, launch flags and session resumption. Use [kkt client setup](https://github.com/sam-mfb/kashkeshet/blob/main/docs/clients.md) where possible. Verify each CLI's behavior in Docker, especially authentication, writable paths, self-updates and waiting for messages.

## Team configuration

Start with an empty team. This example shows two temporary test agents.

```json
{
  "kkt_url": "http://localhost:7420/mcp",
  "agents": [
    {
      "name": "agent-a",
      "provider": "claude",
      "model": "default",
      "instructions": "agents/agent-a/AGENT.md",
      "enabled": true
    },
    {
      "name": "agent-b",
      "provider": "codex",
      "model": "default",
      "instructions": "agents/agent-b/AGENT.md",
      "enabled": true
    }
  ]
}
```

Validate unique names, supported providers, readable instructions and the local kkt URL before launch. Allow several agents to use the same provider with independent session state. Switching providers should preserve instructions, kkt identity and learning history. A new provider can start a fresh native session.

## Persistent state

| Named volume | Contents |
| --- | --- |
| `spanish-kkt` | kkt database, server keys and agent identities |
| `spanish-profiles` | GitHub CLI and provider logins, configuration and native session history |
| `spanish-learning` | Shared learner records and materials under `/data/learning` |

Keep credentials out of Git and the image. Treat backups containing keys or profiles as sensitive. Keep installed binaries outside paths hidden by volume mounts. Separate profile directories help avoid configuration collisions. Processes sharing a Unix user can still access each other's files.

Possible learning directories include profile, vocabulary, grammar, sessions, exercises and progress. Defer the schema and rules for updating records until the teaching roles are defined.

## Daily workflow

| Command | Behavior |
| --- | --- |
| `./up` | Start infrastructure and enabled agents |
| `./up --no-team` | Start infrastructure alone for setup or debugging |
| `./attach` | Join the team's tmux session |
| `./attach agent-a` | Open a particular agent's native CLI |
| `./status` | Report kkt health and agent processes |
| `./down` | Stop the container and retain volumes |
| `./backup` | Save a consistent snapshot of persistent state |
| `./restore` | Restore a selected backup with the team stopped |

Keep `./attach` for setup, inspection and troubleshooting. Decide how the learner interacts with the tutor in a later design phase.

## Startup and shutdown

1. Build the image if needed and start the Compose service.
2. Prepare writable directories, start kkt and wait for readiness.
3. Configure and check both login forwarders. Return here for `--no-team`. Otherwise load and validate the team configuration.
4. Reuse existing identities and provision missing ones. Never rebuild a working team on restart.
5. Configure MCP for each enabled agent and check required logins. Report actionable login instructions for missing accounts.
6. Launch missing sessions in named tmux windows. Repeating `./up` should leave running sessions alone.
7. On shutdown, stop agent processes before stopping kkt. Preserve all volumes.

## Implementation sequence

1. **Container foundation.** Build the non-root image with all five CLIs, kkt, tmux and persistent volumes. Check that each client is installed and the local server starts.
2. **Runtime management.** Implement host commands, GitHub and provider login forwarding, health checks, backup and restore. Verify infrastructure-only startup with no credentials.
3. **Agent orchestration.** Add configuration validation, provider adapters, identity provisioning and MCP setup. Test two instances of the same provider.
4. **Communication.** Test agent-to-agent messaging through kkt. Verify waiting and message delivery for every authenticated provider.
5. **Recovery and portability.** Repeat startup, recreate the container, restore a backup into clean volumes and switch one test agent's provider. Check for duplicate agents, lost identities or missing learning files.
6. **Teaching design.** Decide on the learner interface and define tutor roles, instructions and learning records in a later phase.

Use temporary message-exchange agents for verification. Record which providers passed live tests and which could only be checked for installation because login was unavailable.
