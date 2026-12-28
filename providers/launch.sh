#!/usr/bin/env bash
# tmux passes these arguments directly, without a shell command string.
set -euo pipefail
name=$1 provider=$2 model=$3 instructions=$4
export HOME="/data/profiles/agents/$name/$provider"
export SPANISH_AGENT="$name" SPANISH_LEARNING=/data/learning
export KKT_TOKEN_FILE="/data/kkt/agents/$name/token"
prompt="You are $name. Follow the instructions in $instructions.
Use the existing kkt identity $name. Never register a replacement.
Use kkt watch --token-file \"\$KKT_TOKEN_FILE\" --url http://localhost:7420/mcp --key-file /data/kkt/access-key --once --state-file ./watch.cursor --after-id 0 for new messages.
Keep credentials private. Shared learning files are in $SPANISH_LEARNING."

args=()
if [[ $model != default ]]; then args+=(--model "$model"); fi
case "$provider" in
    codex|muse|claude) exec "$provider" "${args[@]}" "$prompt" ;;
    agy) exec agy "${args[@]}" --prompt-interactive "$prompt" ;;
    opencode) exec opencode "${args[@]}" --prompt "$prompt" ;;
    *) echo "Unknown provider: $provider" >&2; exit 2 ;;
esac
