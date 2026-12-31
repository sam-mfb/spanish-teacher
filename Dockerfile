FROM node:22.23.5-bookworm-slim AS node
FROM docker:28-cli AS docker-cli

FROM ubuntu:noble
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
RUN apt-get update && apt-get install -y --no-install-recommends \
      bubblewrap ca-certificates curl git jq less procps python3 ripgrep \
      tini tmux unzip xdg-utils xz-utils \
    && rm -rf /var/lib/apt/lists/*

COPY --from=node /usr/local/ /usr/local/
COPY install/*.sh /opt/install/
ARG GH_VERSION=2.105.0
ARG GCF_VERSION=1.8.0
ARG O2F_VERSION=1.9.4
RUN bash /opt/install/forwarders.sh
ARG CODEX_VERSION=0.180.0
RUN bash /opt/install/codex.sh

# Docker initializes empty named volumes with these directory owners.
ARG USER_UID=1002
RUN useradd --create-home --shell /bin/bash --uid "$USER_UID" devuser \
    && install -d -o devuser -g devuser -m 0700 /data/{kkt,profiles,learning}

USER devuser
WORKDIR /home/devuser
# Keep the program paths independent of per-agent HOME overrides.
ENV PATH="/home/devuser/.local/bin:/home/devuser/.cargo/bin:/home/devuser/.opencode/bin:${PATH}" \
    LANG=C.UTF-8 TERM=xterm-256color BROWSER=o2f-browser
ARG KKT_VERSION=1.1.0
RUN bash /opt/install/kkt.sh
ARG CLAUDE_VERSION=2.1.358
RUN bash /opt/install/claude.sh
ARG OPENCODE_VERSION=2.6.7
RUN bash /opt/install/opencode.sh

# Both vendor installers provide the current release and update themselves.
RUN bash /opt/install/agy.sh
RUN bash /opt/install/muse.sh

# Keep maintenance tools after the provider installs to reuse cached layers.
USER root
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential python3-dev python3-venv shellcheck \
    && rm -rf /var/lib/apt/lists/*
# Validate Compose files locally without an engine or host Docker socket.
COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker-cli /usr/local/libexec/docker/cli-plugins/docker-compose /usr/local/libexec/docker/cli-plugins/docker-compose
# Read the mounted checkout when the container tmux server starts.
RUN ln -s /opt/spanish/config/tmux.conf /etc/tmux.conf
USER devuser
RUN docker compose version && node --version && npm --version

WORKDIR /opt/spanish
EXPOSE 8080
ENTRYPOINT ["/usr/bin/tini", "--", "/opt/spanish/container/entrypoint.sh"]
