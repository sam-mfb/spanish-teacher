#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/container/lib.sh"

if (( $# > 1 )) || [[ $# == 1 && ! $1 =~ ^(orchestrator|classroom|tutor|github)$ ]]; then
    echo "Usage: ./login [orchestrator|classroom|tutor|github]" >&2
    exit 2
fi
compose exec tutor /opt/spanish/container/login.sh "$@"
