#!/usr/bin/env bash
set -euo pipefail
umask 077
role=${1:-}
case "$role" in
    github) exec gh auth login --hostname github.com --git-protocol https --web ;;
    '') provider=codex ;;
    orchestrator|classroom|tutor)
        provider=$(jq -er --arg role "$role" '.agents[] | select(.name == $role) | .provider' config/team.json) || {
            echo "Check $role in config/team.json." >&2
            exit 1
        }
        ;;
    *) exit 2 ;;
esac

case "$provider" in
    codex) exec codex login ;;
    claude|muse|agy|opencode)
        export HOME="/data/profiles/agents/$role/$provider"
        mkdir -p "$HOME"
        echo "Complete sign-in for $role in $provider, then exit the client."
        exec "$provider"
        ;;
    *) echo "Unknown provider for $role." >&2; exit 2 ;;
esac
