#!/usr/bin/env bash
set -euo pipefail
XDG_CONFIG_HOME=/data kkt doctor --url http://localhost:7420/mcp >/dev/null
curl --noproxy '*' --fail --silent --show-error --max-time 3 http://127.0.0.1:8080/health >/dev/null
