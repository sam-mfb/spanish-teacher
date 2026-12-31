"""Offline lesson lifecycle with a local tutor stub and temporary learning volume."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class LessonTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.data = root / "learning"
        (root / "scripts").mkdir()
        (root / "classroom").mkdir()
        shutil.copy(ROOT / "classroom/journal.py", root / "classroom")
        self.script = shutil.copy(ROOT / "scripts/lesson", root / "scripts")
        tutor = root / "scripts/tutor"
        tutor.write_text('''#!/bin/sh
set -eu
cd "$SPANISH_LEARNING"
test "$(cat current)" = "$2"
test -s "sessions/$2/briefing.md"
test -f "sessions/$2/exercises.jsonl"
if [ "$1" = stop ]; then test -s "sessions/$2/assessment.md"; fi
echo "$1 $2" >> calls
echo "launcher output"
test ! -e "fail-$1"
''')
        tutor.chmod(0o755)

    def lesson(self, command, body="", role="", lesson="", fail=False):
        env = dict(PATH=os.environ["PATH"], SPANISH_LEARNING=str(self.data),
                   SPANISH_AGENT=role, SPANISH_LESSON_ID=lesson)
        result = subprocess.run([self.script, command], env=env, input=body,
                                text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode != 0, fail, result)
        return result.stdout.strip()

    def test_lifecycle(self):
        self.assertEqual(self.lesson("status"), "idle")
        lesson = self.lesson("start", "Viajes", "orchestrator")
        self.assertRegex(lesson, r"^[0-9]{8}-[0-9]{6}-[a-f0-9]{8}$")
        directory = self.data / "sessions" / lesson
        self.assertEqual(self.lesson("status"), lesson)
        self.lesson("start", "duplicate", fail=True)
        for text in ("¿Dónde?", "En México."):
            self.lesson("observe", text, "tutor", lesson)
        self.lesson("handover", "Sin pistas", "tutor", lesson)
        self.lesson("assess", "Next steps", "orchestrator")
        self.assertEqual(self.lesson("status"), "idle")
        self.assertEqual((self.data / "calls").read_text(), f"start {lesson}\nstop {lesson}\n")
        self.assertEqual((directory / "briefing.md").read_text(), "Viajes\n")
        self.assertEqual((directory / "assessment.md").read_text(), "Next steps\n")
        self.assertIn("Sin pistas", (directory / "handover.md").read_text())
        self.assertRegex((directory / "observations.md").read_text(), r"(?s)¿Dónde\?.*En México")
        self.assertNotEqual(self.lesson("start", "New"), lesson)
        self.lesson("observe", "late", "tutor", lesson, fail=True)

    def test_rejections(self):
        for command in ("observe", "handover", "assess"):
            self.lesson(command, "orphan", fail=True)
        self.lesson("start", "   ", fail=True)
        lesson = self.lesson("start", "Brief")
        self.lesson("assess", "No", "tutor", lesson, fail=True)
        self.lesson("observe", "No", "orchestrator", fail=True)
        self.lesson("handover", "No", "tutor", fail=True)
        self.lesson("assess", " ", fail=True)
        self.assertEqual(self.lesson("status"), lesson)
        (self.data / "current").write_text("../outside")
        self.lesson("observe", "No", fail=True)

    def test_recovery(self):
        self.data.mkdir()
        (self.data / "fail-start").touch()
        self.lesson("start", "Brief", fail=True)
        self.assertEqual(self.lesson("status"), "idle")
        (self.data / "fail-start").unlink()
        lesson = self.lesson("start", "Retry")
        (self.data / "fail-stop").touch()
        self.lesson("assess", "Interrupted", fail=True)
        self.assertEqual(self.lesson("status"), lesson)
        (self.data / "fail-stop").unlink()
        self.lesson("assess", "Interrupted")
        self.assertEqual(self.lesson("status"), "idle")

    def test_concurrent_start(self):
        def start(_):
            return subprocess.run([self.script, "start"], text=True, input="Brief",
                                  capture_output=True, timeout=10,
                                  env=dict(PATH=os.environ["PATH"], SPANISH_LEARNING=str(self.data)))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(start, range(2)))
        self.assertEqual(sorted(r.returncode for r in results), [0, 1])
        self.assertEqual(len(list((self.data / "sessions").iterdir())), 1)


if __name__ == "__main__":
    unittest.main()
