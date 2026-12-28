# Shared by host scripts. Resolve the checkout even when called from elsewhere.
cd "$(dirname "${BASH_SOURCE[0]}")/.."

compose() {
    if [[ -f settings.env ]]; then
        docker compose --env-file settings.env "$@"
    else
        docker compose "$@"
    fi
}
