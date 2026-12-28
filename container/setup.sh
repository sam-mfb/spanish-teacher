#!/usr/bin/env bash
set -euo pipefail
umask 077

XDG_CONFIG_HOME=/data kkt doctor --url http://localhost:7420/mcp

"$(dirname "$0")/forwarders.sh"
