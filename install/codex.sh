#!/usr/bin/env bash
set -euo pipefail

npm install -g "@openai/codex@${CODEX_VERSION}"
npm cache clean --force
command -v bwrap
codex --version
