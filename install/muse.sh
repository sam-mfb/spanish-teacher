#!/usr/bin/env bash
set -euo pipefail

curl -fsSL --retry 3 https://dev.meta.ai/install.sh \
    | MUSE_INSTALL_DIR="$HOME/.local/bin" MUSE_NO_MODIFY_PATH=1 MUSE_LOGIN=0 bash
# Executing the launcher can initiate an update or login.
command -v muse
test -s "$HOME/.local/bin/.muse-version"
