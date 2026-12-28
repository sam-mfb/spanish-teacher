"""Launch persistent roles or manage the single lesson-specific tutor window."""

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
LEARNING = Path(os.environ.get("SPANISH_LEARNING", "/data/learning"))
PROFILES = Path("/data/profiles")
URL = "http://localhost:7420/mcp"
PROVIDERS = {"claude", "codex", "muse", "agy", "opencode"}
ROLES = ("orchestrator", "classroom", "tutor")
SESSION = "spanish"


def validate(path):
    config = json.loads(path.read_text())
    if not isinstance(config, dict) or config.get("kkt_url") != URL:
        raise ValueError(f"kkt_url must be {URL}")
    if not isinstance(config.get("agents"), list):
        raise ValueError("agents must be a list")
    team = {}
    for index, agent in enumerate(config["agents"]):
        if not isinstance(agent, dict):
            raise ValueError(f"agents[{index}] must be an object")
        extra = set(agent) - {"name", "provider", "model", "instructions", "enabled"}
        if extra:
            raise ValueError(f"agents[{index}] unknown fields: {sorted(extra)}")
        name = agent.get("name")
        if name not in ROLES:
            raise ValueError(f"agents[{index}] must name one of {ROLES}")
        if name in team:
            raise ValueError(f"duplicate name: {name}")
        provider = agent.get("provider")
        if not isinstance(provider, str) or provider not in PROVIDERS:
            raise ValueError(f"{name}: invalid provider")
        model = agent.get("model", "default")
        if (not isinstance(model, str) or not model.strip() or model.startswith("-")
                or "\0" in model or ";" in model):
            raise ValueError(f"{name}: invalid model")
        enabled = agent.get("enabled", True)
        if not isinstance(enabled, bool):
            raise ValueError(f"{name}: enabled must be boolean")
        team[name] = None
        if enabled:
            source = agent.get("instructions")
            if not isinstance(source, str) or Path(source).is_absolute():
                raise ValueError(f"{name}: expected a relative instructions path")
            prompt = (ROOT / source).resolve()
            if not prompt.is_relative_to(ROOT) or not prompt.is_file() or not prompt.read_text().strip():
                raise ValueError(f"{name}: missing or empty instructions in repository")
            team[name] = (name, provider, model, prompt)
    if set(team) != set(ROLES):
        raise ValueError(f"configure all roles: {ROLES}")
    return {name: team[name] for name in ROLES if team[name]}


def windows():
    if subprocess.run(["tmux", "has-session", "-t", f"={SESSION}"],
                      stderr=subprocess.DEVNULL).returncode:
        return {}
    rows = subprocess.check_output(
        ["tmux", "list-windows", "-t", f"={SESSION}", "-F",
         "#{window_name} #{@spanish_lesson}"], text=True)
    return {row.partition(" ")[0]: row.partition(" ")[2] for row in rows.splitlines()}


def stop_tutor(running):
    subprocess.run(["tmux", "kill-window", "-t", f"={SESSION}:=tutor"], check=True)
    del running["tutor"]


def launch(team, running, lesson=None):
    names = ("tutor",) if lesson else ("orchestrator", "classroom")
    pending = [team[name] for name in names if name in team and
               (name not in running or lesson and running[name] != lesson)]
    for name, provider, *_ in pending:
        if not shutil.which(provider):
            raise ValueError(f"{provider} is missing. Rebuild the image.")
        (PROFILES / "agents" / name / provider).mkdir(parents=True, exist_ok=True)
        if provider == "codex":
            (PROFILES / "codex").mkdir(exist_ok=True)

    for name, provider, model, prompt in pending:
        if lesson and name in running:
            stop_tutor(running)
        command = (["new-window", "-d", "-t", f"{SESSION}:"]
                   if running else ["new-session", "-d", "-s", SESSION])
        args = ["tmux", *command, "-n", name, "-c", ROOT,
                ROOT / "providers/launch.sh", name, provider, model, prompt, PROFILES, LEARNING]
        if lesson:
            args.extend([lesson, ";", "set-option", "-w", "-t", f"={SESSION}:=tutor",
                         "@spanish_lesson", lesson])
        subprocess.run(args, check=True)
        running[name] = lesson
        print(f"Started {name} ({provider}). Use ./attach {name} to join.", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="validate only")
    mode.add_argument("--tutor", nargs=2, metavar=("ACTION", "ID"))
    parser.add_argument("--config", type=Path, default=ROOT / "config/team.json")
    args = parser.parse_args()
    action, lesson = args.tutor or (None, None)
    if action is not None and (action not in ("start", "stop") or
                   not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}", lesson)):
        parser.error("expected --tutor start|stop YYYYMMDD-HHMMSS-8hex")
    if action != "stop":
        team = validate(args.config)
        if args.check:
            print(f"Validated {len(team)} enabled agent(s).")
            return
    os.umask(0o077)
    with (PROFILES / ".team.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        running = windows()
        if action == "stop":
            if running.get("tutor") == lesson:
                stop_tutor(running)
            return
        if lesson:
            if "tutor" not in team:
                raise ValueError("tutor disabled in team configuration")
            if (LEARNING / "current").read_text().strip() != lesson:
                raise ValueError("lesson is no longer current")
            if not (LEARNING / "sessions" / lesson / "briefing.md").read_text().strip():
                raise ValueError("empty lesson briefing")
        launch(team, running, lesson)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"start-team: {error}")
