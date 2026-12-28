#!/usr/bin/env bash
set -euo pipefail

curl -fsSL --retry 3 https://opencode.ai/install \
    | bash -s -- --no-modify-path --version "$OPENCODE_VERSION"
opencode --version
