"""Run the team launcher against temporary profiles and simulated CLI commands."""

import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("team", "scripts/start-team.py")
team = importlib.util.module_from_spec(spec)
spec.loader.exec_module(team)


def fake_run(args, **kwargs):
    if args[:2] == ["tmux", "has-session"]:
        return subprocess.CompletedProcess(args, 0 if active else 1)
    if args[:2] == ["kkt", "register"]:
        token = args[args.index("--token-file") + 1]
        assert not token.exists()
        token.write_text("dummy")
        registered.append(token.parent.name)
    elif args[:2] == ["kkt", "connect"]:
        homes.append(kwargs["env"]["HOME"])
    elif args[0] == "tmux":
        assert args[1] == ("new-window" if active else "new-session")
        name = args[args.index("-n") + 1]
        assert name not in active
        active.add(name)
    else:
        raise AssertionError(args)
    return subprocess.CompletedProcess(args, 0)


with tempfile.TemporaryDirectory() as tmp:
    team.KKT = Path(tmp) / "kkt"
    team.PROFILES = Path(tmp) / "profiles"
    path = Path(tmp) / "team.json"
    first = {"name": "uno", "instructions": "plan.md", "provider": "codex"}
    second = {**first, "name": "dos"}

    def load(*agents, url=team.URL):
        path.write_text(json.dumps({"agents": agents, "kkt_url": url}))
        return team.validate(path)

    for invalid in [{"name": "UNO"}, {"name": "admin-bot"}, {"name": "../escape"},
                    {"provider": "unknown"}, {"enabled": "no"}, {"instructions": "../plan.md"},
                    {"instructions": "/etc/passwd"}, {"model": "--flag"}]:
        try:
            load(first, {**second, **invalid})
        except ValueError:
            pass
        else:
            raise AssertionError(invalid)
    try:
        load(first, url="https://example.invalid/mcp")
    except ValueError:
        pass
    else:
        raise AssertionError("external kkt server accepted")
    assert not load({**first, "enabled": False})

    active, registered, homes = set(), [], []
    with patch.object(team.shutil, "which", return_value="/fake"), \
            patch.object(subprocess, "run", fake_run), \
            patch.object(subprocess, "check_output", side_effect=lambda *a, **k: "\n".join(active)):
        team.launch(load(first, second))
        team.launch(load(first, second))
        assert active == {"uno", "dos"} and len(set(homes)) == len(homes) == 2
        active.remove("dos")
        team.launch(load(first, {**second, "provider": "muse"}))
        assert len(set(homes)) == 3 and registered == ["uno", "dos"]
print("Offline team smoke checks passed.")
