"""Validate the team, prepare missing kkt identities, and launch tmux windows."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
KKT = Path("/data/kkt")
PROFILES = Path("/data/profiles")
URL = "http://localhost:7420/mcp"
PROVIDERS = {"claude": "claude-code", "codex": "codex", "muse": "muse-code",
             "agy": "agy", "opencode": "opencode"}
SESSION = "spanish"


def validate(path):
    config = json.loads(path.read_text())
    if not isinstance(config, dict) or config.get("kkt_url") != URL:
        raise ValueError(f"kkt_url must be {URL}")
    if not isinstance(config.get("agents"), list):
        raise ValueError("agents must be a list")
    seen = set()
    team = []
    for index, agent in enumerate(config["agents"]):
        if not isinstance(agent, dict):
            raise ValueError(f"agents[{index}] must be an object")
        extra = set(agent) - {"name", "provider", "model", "instructions", "enabled"}
        if extra:
            raise ValueError(f"agents[{index}] unknown fields: {sorted(extra)}")
        name = agent.get("name")
        if (not isinstance(name, str) or len(name) > 40
                or not re.fullmatch(r"[A-Za-z0-9_]+(?:-[A-Za-z0-9_]+)*", name)
                or name.lower() == "operator" or name.lower().startswith("admin-")):
            raise ValueError(f"agents[{index}] invalid kkt handle")
        if name.lower() in seen:
            raise ValueError(f"duplicate name: {name}")
        seen.add(name.lower())
        provider = agent.get("provider")
        if not isinstance(provider, str) or provider not in PROVIDERS:
            raise ValueError(f"{name}: invalid provider")
        model = agent.get("model", "default")
        if not isinstance(model, str) or not model.strip() or model.startswith("-") or "\0" in model:
            raise ValueError(f"{name}: invalid model")
        enabled = agent.get("enabled", True)
        if not isinstance(enabled, bool):
            raise ValueError(f"{name}: enabled must be boolean")
        if enabled:
            source = agent.get("instructions")
            if not isinstance(source, str) or Path(source).is_absolute():
                raise ValueError(f"{name}: expected a relative instructions path")
            prompt = (ROOT / source).resolve()
            if not prompt.is_relative_to(ROOT) or not prompt.is_file() or not prompt.read_text().strip():
                raise ValueError(f"{name}: missing or empty instructions in repository")
            team.append((name, provider, model, prompt))
    return team


def windows():
    if subprocess.run(["tmux", "has-session", "-t", f"={SESSION}"],
                      stderr=subprocess.DEVNULL).returncode:
        return set()
    return set(subprocess.check_output(
        ["tmux", "list-windows", "-t", SESSION, "-F", "#{window_name}"],
        text=True).splitlines())


def launch(team):
    running = windows()
    pending = [agent for agent in team if agent[0] not in running]
    if not pending:
        print("All enabled agents are already running.")
        return
    key = KKT / "access-key"
    options = ["--url", URL, "--key-file", key]
    clients = sorted({agent[1] for agent in pending})
    for provider in clients:
        if not shutil.which(provider):
            raise ValueError(f"{provider} is missing. Rebuild the image.")
    for name, provider, *_ in pending:
        home = PROFILES / "agents" / name / provider
        home.mkdir(parents=True, exist_ok=True)
        subprocess.run(["kkt", "connect", PROVIDERS[provider], *options, "--write"],
                       env={**os.environ, "HOME": str(home)}, check=True)
    for name, *_ in pending:
        identity = KKT / "agents" / name
        identity.mkdir(parents=True, exist_ok=True)
        token = identity / "token"
        if not token.exists():
            subprocess.run(["kkt", "register", *options, "--handle", name, "--token-file",
                            token, "--recovery-file", identity / "recovery"], check=True)
        if not token.is_file() or token.stat().st_size == 0:
            raise ValueError(f"{name}: invalid token file. Restore the identity from backup.")

    for name, provider, model, prompt in pending:
        work = PROFILES / "agents" / name / provider / "work"
        work.mkdir(parents=True, exist_ok=True)
        command = (["new-window", "-d", "-t", f"{SESSION}:"]
                   if running else ["new-session", "-d", "-s", SESSION])
        subprocess.run(["tmux", *command, "-n", name, "-c", work,
                        ROOT / "providers/launch.sh", name, provider, model, prompt], check=True)
        running.add(name)
        print(f"Started {name} ({provider}). Use ./attach {name} to complete login or permissions.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="validate only")
    parser.add_argument("--config", type=Path, default=ROOT / "config/team.json")
    args = parser.parse_args()
    team = validate(args.config)
    print(f"Validated {len(team)} enabled agent(s).", flush=True)
    if args.check or not team:
        return
    os.umask(0o077)
    with (PROFILES / ".team.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        launch(team)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"start-team: {error}")
