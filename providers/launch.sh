#!/usr/bin/env bash
# tmux passes these arguments directly, without a shell command string.
set -euo pipefail
umask 077
name=$1 provider=$2 model=$3 instructions=$4 profiles=$5
export HOME="$profiles/agents/$name/$provider"
export SPANISH_AGENT="$name" SPANISH_LEARNING="$6"
unset SPANISH_LESSON_ID CODEX_HOME KKT_TOKEN_FILE KKT_TOKEN KKT_ACCESS_KEY
if [[ -n ${LEARNER_REPO:-} && ! $LEARNER_REPO =~ ^https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9_.-]+$ ]]; then
    echo 'LEARNER_REPO must be a GitHub HTTPS repository URL without credentials.' >&2
    exit 2
fi
prompt="You are the Spanish learning team's $name. Your working directory is the project root.
Use scripts/bus for team communication. Keep credentials private. Learning files are under $SPANISH_LEARNING.

$(cat "$instructions")"

if [[ $name == tutor ]]; then
    export SPANISH_LESSON_ID=$7
    prompt+="

Begin a fresh lesson $SPANISH_LESSON_ID. Read $SPANISH_LEARNING/sessions/$SPANISH_LESSON_ID/briefing.md before speaking. Do not resume any previous conversation."
fi

args=()
if [[ $model != default ]]; then args+=(--model "$model"); fi
case "$provider" in
    codex)
        # Share the container login. Start an independent conversation each time.
        export CODEX_HOME="$profiles/codex"
        # Codex filters child shell environments. Only put known nonsecret
        # settings on its command line, quoting each value as a TOML string.
        export SPANISH_KKT_DIR="${SPANISH_KKT_DIR:-/data/kkt}" SPANISH_KKT_PORT="${SPANISH_KKT_PORT:-7420}"
        export CLASSROOM_HOST="${CLASSROOM_HOST:-127.0.0.1}" CLASSROOM_PORT="${CLASSROOM_PORT:-8080}"
        policy=$(python3 - <<'PY'
import json, os
keys = ("SPANISH_AGENT", "SPANISH_LEARNING", "SPANISH_LESSON_ID", "SPANISH_KKT_DIR",
        "SPANISH_KKT_PORT", "CLASSROOM_HOST", "CLASSROOM_PORT", "TMUX", "TMUX_PANE",
        "PATH", "HOME", "CODEX_HOME", "LEARNER_REPO")
if os.getenv("LEARNER_REPO") and os.getenv("GIT_CONFIG_COUNT"):
    # Codex filters names containing KEY. Only expose Compose's known helper
    # settings in argv, never arbitrary Git configuration or credentials.
    helpers = {"GIT_CONFIG_COUNT": "2"}
    for index, helper in enumerate(("!gcf-client", "!gh auth git-credential")):
        helpers[f"GIT_CONFIG_KEY_{index}"] = "credential.https://github.com.helper"
        helpers[f"GIT_CONFIG_VALUE_{index}"] = helper
    if any(os.getenv(key) != value for key, value in helpers.items()):
        raise SystemExit("Expected the GitHub credential helpers configured in compose.yml")
    keys += tuple(helpers)
else:
    os.environ["GIT_CONFIG_COUNT"] = "0"
    keys += ("GIT_CONFIG_COUNT",)
if os.getenv("LEARNER_REPO"):
    keys += ("GH_CONFIG_DIR", "GIT_CREDENTIAL_FORWARDER_SERVER")
settings = ", ".join(f"{key}={json.dumps(os.environ[key], ensure_ascii=False)}"
                     for key in keys if key in os.environ)
print("shell_environment_policy.set={" + settings + "}")
PY
)
        # The Docker container provides isolation. Agents need loopback, tmux,
        # and the learning volume without interactive approvals while waiting.
        exec codex -a never -s danger-full-access --disable memories -c "$policy" "${args[@]}" "$prompt" ;;
    muse|claude) exec "$provider" "${args[@]}" "$prompt" ;;
    agy) exec agy "${args[@]}" --prompt-interactive "$prompt" ;;
    opencode) exec opencode "${args[@]}" --prompt "$prompt" ;;
    *) echo "Unknown provider: $provider" >&2; exit 2 ;;
esac
