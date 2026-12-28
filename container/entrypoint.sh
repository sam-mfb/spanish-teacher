#!/usr/bin/env bash
set -euo pipefail
umask 077

for dir in /data/{kkt,profiles,learning}; do
    if [[ ! -w $dir ]]; then
        echo "Cannot write $dir as $(id -un). Check volume ownership." >&2
        exit 1
    fi
done
mkdir -p /data/kkt/agents "$GH_CONFIG_DIR" "$CODEX_HOME"

# The default key path is initialized on first boot. Explicit key paths
# require a pre-existing file. Keep server keys and database together.
XDG_CONFIG_HOME=/data kkt serve --bind 127.0.0.1:7420 --db /data/kkt/kashkeshet.db &
bus=$!
python3 -u classroom/server.py &
classroom=$!

shutdown() {
    trap - TERM INT
    tmux kill-server 2>/dev/null || true
    kill -TERM "$classroom" "$bus" 2>/dev/null || true
    wait "$classroom" "$bus" || true
    exit "$1"
}
trap 'shutdown 0' TERM INT
wait -n "$bus" "$classroom" || true
echo 'kkt or the classroom stopped unexpectedly. See docker compose logs tutor.' >&2
shutdown 1
