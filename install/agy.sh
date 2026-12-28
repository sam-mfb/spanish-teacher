#!/usr/bin/env bash
set -euo pipefail

curl -fsSL --retry 3 https://antigravity.google/cli/install.sh | bash
command -v agy
