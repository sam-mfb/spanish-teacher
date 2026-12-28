#!/usr/bin/env bash
set -euo pipefail

url="https://github.com/sam-mfb/kashkeshet/releases/download/v${KKT_VERSION}/kashkeshet-installer.sh"
curl -fsSL --retry 3 "$url" | KASHKESHET_NO_MODIFY_PATH=1 bash
kkt --version
