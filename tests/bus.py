"""Run with python3 tests/bus.py using a disposable local kkt server."""
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest

BUS = Path(__file__).resolve().parents[1] / "scripts/bus"


class BusFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.kkt = self.root / "kkt"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.env = dict(PATH=os.environ["PATH"], HOME=tmp.name, XDG_CONFIG_HOME=tmp.name,
                        SPANISH_KKT_DIR=str(self.kkt), SPANISH_KKT_PORT=str(port),
                        SPANISH_LEARNING=tmp.name)
        server = subprocess.Popen(["kkt", "serve", "--bind", f"127.0.0.1:{port}",
                                   "--db", self.root / "test.db"], env=self.env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(server.wait, timeout=5)
        self.addCleanup(server.terminate)
        for _ in range(100):
            try:
                with socket.create_connection(("127.0.0.1", port)):
                    break
            except ConnectionRefusedError:
                time.sleep(.05)
        else:
            self.fail("test server failed to start")
        self.bus("", "init")
        self.current = self.root / "current"
        self.current.write_text("lesson1\n")

    def bus(self, agent, *args, code=0, lesson=""):
        env = dict(self.env, SPANISH_AGENT=agent, SPANISH_LESSON_ID=lesson)
        result = subprocess.run([BUS, *args], env=env, timeout=6, capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout.rstrip()


class BusTest(BusFixture):
    def test_delivery(self):
        channels = self.kkt / "channels.json"
        routes = json.loads(channels.read_text())
        self.assertEqual(len({c for peers in routes.values() for c in peers.values()}), 4)
        self.assertEqual(routes["developer"], {"orchestrator": routes["orchestrator"]["developer"]})
        for role in ("classroom", "tutor"):
            self.assertNotIn("developer", routes[role])
            self.bus(role, "send", "developer", "forbidden", code=1)
            self.bus("developer", "send", role, "forbidden", code=1)
            self.bus(role, "wait", "--from", "developer", "--timeout", "0", code=1)
        for role in routes:
            for name in ("token", "recovery"):
                path = self.kkt / "agents" / role / name
                self.assertEqual(path.stat().st_mode & 0o077, 0)
        self.bus("tutor", "send", "classroom", "¡Hola!\n¿Listo?")
        self.bus("orchestrator", "send", "classroom", "second")
        self.bus("orchestrator", "wait", "--timeout", "0", code=3)
        self.assertEqual(self.bus("classroom", "wait"), "[lesson1] tutor: ¡Hola!\n¿Listo?")
        self.bus("", "init")
        self.assertEqual(json.loads(channels.read_text()), routes)
        self.assertEqual(self.bus("classroom", "wait"), "orchestrator: second")
        self.bus("classroom", "wait", "--timeout", "1", code=3)
        text = "á" * 4080
        self.bus("classroom", "send", "tutor", text)
        self.assertEqual(self.bus("tutor", "wait"), "[lesson1] classroom: " + text)

    def test_developer(self):
        reports = ("wait", "--from", "developer", "--timeout", "0")
        ordinary = ("wait", "--timeout", "0")
        self.current.unlink()
        task = "job1\nReview changes"
        self.assertTrue(self.bus("orchestrator", "send", "developer", task).isdigit())
        self.assertEqual(self.bus("developer", *ordinary), "orchestrator: " + task)
        self.current.write_text("lesson2")
        self.bus("tutor", "send", "orchestrator", "question")
        self.bus("developer", "send", "orchestrator", "job1 done")
        self.assertEqual(self.bus("orchestrator", *reports), "developer: job1 done")
        self.assertEqual(self.bus("orchestrator", *ordinary), "[lesson2] tutor: question")
        self.bus("developer", "send", "orchestrator", "job2 done")
        self.bus("classroom", "send", "orchestrator", "ready")
        self.assertEqual(self.bus("orchestrator", *ordinary), "classroom: ready")
        self.assertEqual(self.bus("orchestrator", *reports), "developer: job2 done")
        self.bus("orchestrator", *ordinary, code=3)
        self.bus("orchestrator", *reports, code=3)
        self.bus("developer", *ordinary, code=3)

    def test_blocking_wait(self):
        env = dict(self.env, SPANISH_AGENT="orchestrator")
        with subprocess.Popen([BUS, "wait", "--timeout", "4"], env=env, text=True,
                              stdout=subprocess.PIPE) as waiter:
            time.sleep(.2)
            self.bus("orchestrator", "wait", "--timeout", "0", code=1)
            self.bus("developer", "send", "orchestrator", "done")
            self.assertEqual(self.bus("orchestrator", "wait", "--from", "developer",
                                      "--timeout", "0"), "developer: done")
            self.bus("tutor", "send", "orchestrator", "ready")
            output, _ = waiter.communicate(timeout=5)
            self.assertEqual(waiter.returncode, 0)
            self.assertEqual(output, "[lesson1] tutor: ready\n")

    def test_classroom_wait(self):
        session = "20261228-221000-abcdef12"
        directory = self.root / "sessions" / session
        directory.mkdir(parents=True)
        self.current.write_text(session)
        journal = directory / "exercises.jsonl"
        journal.write_text(json.dumps(dict(type="learner", id="learner-1", text="Hola",
                                            time="2026-12-28T22:10:00Z")) + "\n")
        env = dict(self.env, SPANISH_AGENT="tutor", SPANISH_LESSON_ID=session)
        cli = BUS.with_name("classroom")

        def wait():
            return json.loads(subprocess.check_output(
                [cli, "wait", "--team", "--timeout", "3"], env=env, timeout=6))

        self.bus("classroom", "send", "tutor", "Publicado")
        self.assertEqual(wait()["id"], "learner-1")
        subprocess.run([cli, "message"], env=env, input=json.dumps(
            dict(id="reply", reply_to="learner-1", text="¿Qué tal?")),
            capture_output=True, check=True, text=True, timeout=5)
        self.assertEqual(wait()["text"], f"[{session}] classroom: Publicado")
        self.assertNotIn("Publicado", journal.read_text())

    def test_session_change(self):
        self.bus("classroom", "send", "tutor", "stale")
        self.bus("tutor", "send", "classroom", "old exercise")
        self.current.write_text("lesson2")
        self.bus("classroom", "send", "tutor", "late", lesson="lesson1", code=1)
        self.bus("tutor", "wait", lesson="lesson1", code=1)
        self.bus("orchestrator", "send", "tutor", "new")
        self.assertEqual(self.bus("tutor", "wait", lesson="lesson2"), "[lesson2] orchestrator: new")
        self.bus("classroom", "wait", "--timeout", "0", code=3)
        self.current.unlink()
        self.bus("tutor", "send", "classroom", "hello", code=1)
        self.bus("", "wait", code=2)
        self.bus("orchestrator", "send", "orchestrator", "loop", code=1)


if __name__ == "__main__":
    unittest.main()
