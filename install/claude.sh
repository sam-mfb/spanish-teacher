#!/usr/bin/env bash
set -euo pipefail

curl -fsSL --retry 3 https://claude.ai/install.sh | bash -s -- "$CLAUDE_VERSION"
claude --version
