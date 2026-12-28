#!/usr/bin/env bash
set -euo pipefail

arch=$(dpkg --print-architecture)
release="gh_${GH_VERSION}_linux_${arch}"
curl -fsSL --retry 3 "https://github.com/cli/cli/releases/download/v${GH_VERSION}/${release}.tar.gz" \
    | tar -xz -C /usr/local/bin --strip-components=2 "${release}/bin/gh"
gh --version

npm install -g "git-credential-forwarder@${GCF_VERSION}" "oauth2-forwarder@${O2F_VERSION}"
npm cache clean --force
for client in gcf-client git-credential-forwarder-client o2f-client o2f-browser; do
    command -v "$client"
done
