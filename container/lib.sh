# Shared by host scripts. Resolve the checkout even when called from elsewhere.
cd "$(dirname "${BASH_SOURCE[0]}")/.."

compose() {
    if [[ -f settings.env ]]; then
        docker compose --env-file settings.env "$@"
    else
        docker compose "$@"
    fi
}

classroom_url() {
    local address
    address=$(compose port tutor 8080) || return 1
    if [[ $address == 0.0.0.0:* ]]; then
        echo 'Warning: classroom is published on all IPv4 interfaces without authentication.' >&2
        address="127.0.0.1:${address##*:}"
    fi
    printf 'Classroom: http://%s/\n' "$address"
}
