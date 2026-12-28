#!/usr/bin/env bash
set -euo pipefail
umask 077
cd /opt/spanish
container/health.sh
if [[ ! -w . ]]; then
    echo "The orchestrator needs a writable checkout. Check the mount and ownership for UID $(id -u)." >&2
    exit 1
fi
container/forwarders.sh
scripts/learner init
scripts/bus init
