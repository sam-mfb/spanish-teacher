"""Offline launcher checks. No provider login, live tmux socket or kkt required."""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("team", "scripts/start-team.py")
team = importlib.util.module_from_spec(spec)
spec.loader.exec_module(team)


def main(*args):
    with patch.object(sys, "argv", ["start-team", "--config", str(path), *args]):
        team.main()


def reject(operation, *args):
    try:
        operation(*args)
    except ValueError:
        return
    raise AssertionError(f"unexpected success: {args}")


def validate(*agents, url=team.URL):
    path.write_text(json.dumps({"agents": agents, "kkt_url": url}))
    return team.validate(path)


def wait_for_role(role, lesson=""):
    record = tmp / f"{role}{lesson}.json"
    for _ in range(200):
        if record.exists():
            break
        time.sleep(.02)
    home, shared, cwd, args = json.loads(record.read_text())
    assert home == str(team.PROFILES / "agents" / role / "codex")
    assert shared == str(team.PROFILES / "codex")
    assert cwd == str(team.ROOT)
    assert "resume" not in args and "memories" in args
    assert "Spanish tutor architecture plan" in args[-1]
    if lesson:
        assert str(tmp / "sessions" / lesson / "briefing.md") in args[-1]
        assert args[-3:-1] == ["--model", "sample model"]


def lifecycle(tmux):
    # Pin every tmux call to an isolated socket, even when running inside tmux.
    wrapper = tmp / "tmux"
    wrapper.write_text(f'#!/bin/sh\nexec "{tmux}" -f "{team.ROOT}/config/tmux.conf" -S "{tmp}/socket" "$@"\n')
    wrapper.chmod(0o700)
    provider = tmp / "codex"
    provider.write_text("""#!/usr/bin/env python3
import json, os, pathlib, sys, time
env = os.environ
path = pathlib.Path(env["SPANISH_LEARNING"]) / (env["SPANISH_AGENT"] + env.get("SPANISH_LESSON_ID", "") + ".json")
pending = path.with_suffix(".tmp")
pending.write_text(json.dumps([env["HOME"], env["CODEX_HOME"], os.getcwd(), sys.argv[1:]]))
pending.replace(path)
time.sleep(60)
""")
    provider.chmod(0o700)
    with patch.dict(os.environ, {"PATH": f"{tmp}:/usr/bin:/bin", "HOME": str(tmp),
                                 "SPANISH_LESSON_ID": "stale"}, clear=True):
        try:
            main()
            assert subprocess.check_output([wrapper, "show-options", "-gv", "prefix"], text=True).strip() == "C-a"
            main()
            assert team.windows() == {"orchestrator": "", "classroom": ""}
            for role in team.windows():
                wait_for_role(role)
            first, second = "20260101-000000-11111111", "20260101-000000-22222222"
            for lesson in (first, second):
                (tmp / "current").write_text(lesson)
                directory = tmp / "sessions" / lesson
                directory.mkdir(parents=True)
                briefing = directory / "briefing.md"
                briefing.touch()
                reject(main, "--tutor", "start", lesson)
                briefing.write_text("Lesson plan")
                main("--tutor", "start", lesson)
                wait_for_role("tutor", lesson)
                main("--tutor", "start", lesson)
                main()
                assert team.windows()["tutor"] == lesson
            reject(main, "--tutor", "start", first)
            main("--tutor", "stop", first)
            assert team.windows()["tutor"] == second
            main("--tutor", "stop", second)
            main("--tutor", "stop", second)
            assert team.windows() == {"orchestrator": "", "classroom": ""}
        finally:
            subprocess.run([wrapper, "kill-server"], check=False)


with tempfile.TemporaryDirectory() as directory:
    tmp = Path(directory)
    team.LEARNING = tmp
    team.PROFILES = tmp / "profiles"
    team.PROFILES.mkdir()
    path = tmp / "team.json"
    agents = [{"name": name, "instructions": "plan.md", "provider": "codex"}
              for name in team.ROLES]
    for invalid in [{"name": "orchestrator"}, {"name": "admin-bot"}, {"name": "../escape"},
                    {"provider": "unknown"}, {"enabled": "no"}, {"instructions": "../plan.md"},
                    {"instructions": "/etc/passwd"}, {"model": "--flag"}, {"model": ";"}]:
        reject(validate, *agents[:2], {**agents[2], **invalid})
    reject(validate, *agents[:2])
    reject(lambda: validate(*agents, url="https://example.invalid/mcp"))
    assert "tutor" not in validate(*agents[:2], {**agents[2], "enabled": False})
    assert validate(*agents[:2], {**agents[2], "provider": "muse"})["tutor"][1] == "muse"
    validate(*agents[:2], {**agents[2], "model": "sample model"})
    if tmux := shutil.which("tmux"):
        lifecycle(tmux)
    else:
        print("tmux unavailable, skipping isolated lifecycle check")
print("Offline team smoke checks passed.")
