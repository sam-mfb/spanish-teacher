#!/usr/bin/env bash
# Offline checks only. Do not touch real clients, tmux sockets, or kkt state.
set -euo pipefail
cd "$(dirname "$0")/.."
for script in container/*.sh providers/*.sh install/*.sh up down attach status; do
    [[ ! -f $script ]] || bash -n "$script"
done
container/start-team.sh --check
python3 -B tests/team.py
