#!/usr/bin/env bash
# Non-interactive diagnostics. Missing host services must not block setup.
set -euo pipefail

check_service() {
    local name=$1 address=$2
    if curl --noproxy '*' --silent --max-time 3 -o /dev/null "http://$address/"; then
        echo "$name reachable at $address"
    else
        echo "Warning: $name unreachable at $address. Check host services and settings.env." >&2
    fi
}

check_service gcf "$GIT_CREDENTIAL_FORWARDER_SERVER"
check_service o2f "$OAUTH2_FORWARDER_SERVER"

if timeout 10 gh auth status --hostname github.com >/dev/null 2>&1; then
    echo 'GitHub CLI signed in.'
else
    echo 'GitHub CLI could not verify login. Check connectivity or run gh auth login --hostname github.com --git-protocol https --web in tutor.' >&2
fi
