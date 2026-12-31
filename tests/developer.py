"""Offline developer acceptance tests using disposable Git repos, tmux and kkt."""
import fcntl
import json
from pathlib import Path
import shutil
import subprocess
import time
import unittest

from bus import BusFixture

ROOT = Path(__file__).resolve().parents[1]
MOCK = """#!/usr/bin/env python3
import json, os, pathlib, sys, time
args = sys.argv[1:]
env = os.environ
target = env["SPANISH_TARGET"]
prompt = sys.stdin.read()
record = [args, env["SPANISH_AGENT"], target, env["CODEX_HOME"], prompt,
          env.get("SPANISH_LEARNING")]
path = pathlib.Path("invocation.json")
pending = path.with_suffix(".tmp")
pending.write_text(json.dumps(record))
pending.replace(path)
print("private output", flush=True)
print("private diagnostics", file=sys.stderr)
if "simulate failure" in prompt:
    sys.exit(7)
for _ in range(600):
    if pathlib.Path("release").exists():
        break
    time.sleep(.05)
else:
    sys.exit(8)
option = "-o" if "-o" in args else "--output-last-message"
pathlib.Path(args[args.index(option) + 1]).write_text("Revisado " + target + "\\nListo.")
"""


class DeveloperTest(BusFixture):
    def setUp(self):
        super().setUp()
        self.current.unlink()
        self.teacher = self.root / "teacher"
        self.learner = self.root / "learning"
        home = self.root / "shared codex"
        home.mkdir()
        # Only the mock provider is on PATH. Ignore inherited TMUX and user config.
        # Pin even "env -i" workers to the disposable server.
        wrapper = self.root / "tmux"
        wrapper.write_text(f'#!/bin/sh\nexec "{shutil.which("tmux")}" -f /dev/null '
                           f'-S "{self.root}/socket" "$@"\n')
        wrapper.chmod(0o700)
        mock = self.root / "codex"
        mock.write_text(MOCK)
        mock.chmod(0o700)
        self.env.update(PATH=f"{self.root}:/usr/bin:/bin", TMUX_TMPDIR=str(self.root),
                        SPANISH_AGENT="orchestrator", SPANISH_DEV_STATE=str(self.root),
                        SPANISH_LEARNING=str(self.learner), CODEX_HOME=str(home))
        for repo in (self.teacher, self.learner):
            subprocess.run(["git", "init", "-q", repo], check=True, env=self.env)
        (self.teacher / "scripts").mkdir()
        for name in ("developer", "bus", "lesson"):
            shutil.copy(ROOT / "scripts" / name, self.teacher / "scripts")
        instructions = self.teacher / "agents/developer/AGENT.md"
        instructions.parent.mkdir(parents=True)
        instructions.write_text("Synthetic developer instructions.")
        self.tmux("new-session", "-d", "-s", "spanish", "-n", "orchestrator", "sleep 120")
        self.addCleanup(subprocess.run, ["tmux", "kill-server"], env=self.env, timeout=5)

    def tmux(self, *args):
        return subprocess.check_output(["tmux", *args],
                                       env=self.env, text=True, timeout=5).strip()

    def developer(self, *args, task="", code=0, role="orchestrator"):
        result = subprocess.run([self.teacher / "scripts/developer", *args],
                                env=dict(self.env, SPANISH_AGENT=role), cwd=self.teacher,
                                input=task, text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, code, result)
        for marker in ("private output", "private diagnostics"):
            self.assertNotIn(marker, result.stdout + result.stderr)
        return result.stdout.strip()

    def until(self, predicate):
        for _ in range(150):
            if predicate():
                return
            time.sleep(.05)
        self.fail(f"Timed out with status {self.developer('status')}")

    def windows(self):
        return self.tmux("list-windows", "-F", "#{window_name} #{window_active}").splitlines()

    def test_round_trip(self):
        self.assertEqual(self.developer("status"), "idle")
        self.bus("classroom", "send", "orchestrator", "pending")
        self.bus("orchestrator", "send", "developer", "[job " + "0" * 32 + "] obsolete")
        self.bus("developer", "send", "orchestrator", "[job " + "0" * 32 + "] obsolete")
        for target, repo in (("teacher", self.teacher), ("learner", self.learner)):
            task = f"¡Prueba {target}!\nLiteral $(touch expanded) 'quotes' & *"
            start = self.developer("start", target, task=task)
            record = repo / "invocation.json"
            self.until(record.exists)
            self.assertCountEqual(self.windows(), ["orchestrator 1", "developer 0"])
            self.assertNotIn("private", self.tmux("capture-pane", "-pt", "spanish:developer"))
            self.assertIn(target, start)
            self.assertIn("running", self.developer("status"))
            args, role, actual, home, prompt, learning = json.loads(record.read_text())
            self.assertEqual((role, actual, home), ("developer", target, self.env["CODEX_HOME"]))
            self.assertEqual(learning, str(repo) if target == "learner" else None)
            policy = next(arg for arg in args if arg.startswith("shell_environment_policy.set="))
            self.assertIn('SPANISH_AGENT="developer"', policy)
            self.assertIn(f'SPANISH_TARGET="{target}"', policy)
            self.assertEqual("SPANISH_LEARNING" in policy, target == "learner")
            self.assertEqual(args[0], "exec")
            settings = [value for flag, value in zip(args, args[1:]) if flag == "-c"]
            self.assertIn('model_reasoning_effort="high"', settings)
            self.assertIn(policy, settings)
            self.assertEqual(args[-1], "-")
            self.assertNotIn("resume", args)
            self.assertEqual(args[args.index("--sandbox") + 1], "danger-full-access")
            self.assertIn("Synthetic developer instructions.", prompt)
            self.assertIn(task, prompt)
            self.assertNotIn("obsolete", prompt)
            self.assertFalse((repo / "expanded").exists())
            # The browser must still be able to read lesson state during maintenance.
            with (self.learner / ".lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            rejected = subprocess.run([self.teacher / "scripts/lesson", "start"],
                                      input="Brief", env=self.env, text=True,
                                      capture_output=True, timeout=3)
            self.assertEqual(rejected.returncode, 1)
            self.assertFalse((self.learner / "sessions").exists())
            self.developer("start", "learner", task="duplicate", code=1)
            self.developer("wait", "--timeout", "0", code=3)
            (repo / "release").touch()
            report = self.developer("wait", "--timeout", "8")
            self.assertIn(f"Revisado {target}\nListo.", report)
            self.assertIn("completed", self.developer("status"))
            self.until(lambda: self.windows() == ["orchestrator 1"])
        self.assertEqual(self.bus("orchestrator", "wait", "--timeout", "0"), "classroom: pending")
        self.bus("developer", "wait", "--timeout", "0", code=3)

    def test_rejections_and_failure(self):
        self.developer("start", "teacher", task=" ", code=1)
        self.developer("start", "learner", role="classroom", task="reject", code=2)
        current = self.learner / "current"
        lesson = "20260101-000000-11111111"
        (self.learner / "sessions" / lesson).mkdir(parents=True)
        current.write_text(lesson + "\n")
        for target in ("teacher", "learner"):
            self.developer("start", target, task="reject", code=1)
        current.unlink()
        self.assertEqual(self.developer("status"), "idle")
        self.developer("start", "teacher", task="simulate failure")
        report = self.developer("wait", "--timeout", "8", code=1)
        self.assertIn("failed", report)
        self.assertTrue((self.teacher / "invocation.json").exists())
        self.assertIn("failed", self.developer("status"))
        self.until(lambda: self.windows() == ["orchestrator 1"])


if __name__ == "__main__":
    unittest.main()
