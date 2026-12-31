#!/usr/bin/env python3
"""Run from the checkout with Docker Compose v2.24.4+ and a built spanish-tutor image.

In the dev container use python3 tests/e2e.py --workspace.
Uses temporary volumes and container loopback only. No CLI login required.
The same script doubles as a deterministic codex in tmux.
"""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
import traceback
from urllib.request import Request, urlopen

LESSONS = Path("/data/learning")
TRACE = Path("/tmp/e2e")
URL = "http://localhost:8080/api/"


def run(*args, stdin=None):
    return subprocess.check_output(args, input=stdin, text=True, timeout=60).strip()


def wait_for(description, check):
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        for failure in TRACE.glob("*.failure"):
            raise RuntimeError(failure.read_text())
        result = check()
        if result:
            return result
        time.sleep(0.2)
    raise TimeoutError(description)


def orchestrate():
    def git(*args):
        return run("git", "-C", LESSONS, *args)

    assert not os.environ.get("LEARNER_REPO")
    assert Path(os.environ["SPANISH_LEARNING"]) == LESSONS
    assert git("rev-parse", "--show-toplevel") == str(LESSONS)
    assert not git("remote")
    (LESSONS / "profile.md").write_text("Practice partner: Alex. Prefer short exercises.\n")
    (LESSONS / "scratch.txt").write_text("Synthetic scratch data, exclude from Git.\n")
    expected = {"profile.md", "progress.md", "review.md"}
    previous = None
    for n in range(2):
        sid = run("scripts/lesson", "start", stdin=f"Practice greetings {n}\n")
        session = LESSONS / "sessions" / sid
        handover = session / "handover.md"
        wait_for("handover", lambda: handover.exists() and "Saludó" in handover.read_text())
        assert "Hola" in (session / "observations.md").read_text()
        run("scripts/lesson", "assess", stdin="Review greetings tomorrow.\n")
        assert "tomorrow" in (session / "assessment.md").read_text()
        assert run("scripts/lesson", "status") == "idle"
        assert "tutor" not in windows()
        (LESSONS / "progress.md").write_text(f"Completed {n + 1} greetings lessons.\n")
        (LESSONS / "review.md").write_text(f"Review greetings from {sid} tomorrow.\n")
        run("scripts/learner", "sync")
        expected.update(f"sessions/{sid}/{name}" for name in (
            "briefing.md", "observations.md", "handover.md", "assessment.md", "exercises.jsonl",
        ))
        assert set(git("ls-tree", "-r", "--name-only", "HEAD").splitlines()) == expected
        git("diff", "--exit-code", "HEAD")
        assert not git("remote")
        if previous:
            assert git("rev-parse", "HEAD^") == previous
        previous = git("rev-parse", "HEAD")
        (TRACE / f"done-{n}").write_text(sid)


def teach():
    sid = os.environ["SPANISH_LESSON_ID"]
    assert sid in sys.argv[-1] and "briefing.md" in sys.argv[-1]
    session = LESSONS / "sessions" / sid
    assert "Practice greetings" in (session / "briefing.md").read_text()
    (TRACE / sid).write_text(str(os.getpid()))

    def say(key, text, reply_to=None):
        payload = dict(id=key, text=text)
        if reply_to:
            payload["reply_to"] = reply_to
        run("scripts/classroom", "message", stdin=json.dumps(payload))

    def receive():
        while True:
            event = json.loads(run("scripts/classroom", "wait", "--team"))
            assert event["session"] == sid
            if event["type"] != "team":
                return event

    say("welcome", "¡Hola!")
    run("scripts/bus", "send", "classroom", f"Greetings exercise {sid}")
    greeting = receive()
    assert greeting["type"] == "learner" and greeting["text"] == "¡Buenos días!"
    say("reply", "¿Cómo saludas?", greeting["id"])
    work = receive()
    events = [json.loads(line) for line in (session / "exercises.jsonl").read_text().splitlines()]
    publish, submit = [e for e in events if e["type"] in ("publish", "submit")]
    assert publish["type"] == "publish" and submit["type"] == "submit"
    exercise_id = publish["exercise"]["id"]
    assert work["type"] == "exercise" and work["id"] == exercise_id
    assert submit["submission"]["exercise_id"] == exercise_id
    assert submit["submission"]["answers"] == {"q": "Hola"}
    say("feedback", "¡Bien!", work["id"])
    end = receive()
    assert end["type"] == "end"
    say("bye", "¡Hasta pronto!", end["id"])
    run("scripts/lesson", "observe", stdin="Respondió Hola.\n")
    run("scripts/lesson", "handover", stdin="Saludó sin ayuda.\n")


def classroom():
    for n in range(2):
        request = run("scripts/bus", "wait")
        sid = (LESSONS / "current").read_text().strip()
        assert f"Greetings exercise {sid}" in request
        path = TRACE / f"exercise-{n}.json"
        path.write_text(json.dumps({
            "session": sid, "title": "Saludos",
            "questions": [{"id": "q", "type": "text", "prompt": "¿Cómo saludas?"}],
        }))
        run("scripts/classroom", "publish", path)


def fake_codex():
    role = os.environ["SPANISH_AGENT"]
    try:
        if role != "tutor":
            assert "SPANISH_LESSON_ID" not in os.environ
        {"orchestrator": orchestrate, "classroom": classroom, "tutor": teach}[role]()
    except Exception:
        failure = TRACE / f"{role}.tmp"
        failure.write_text(traceback.format_exc())
        failure.replace(TRACE / f"{role}.failure")
        raise
    # Like a CLI, remain in the window until stopped.
    time.sleep(300)


def windows():
    return set(run("tmux", "list-windows", "-t", "spanish", "-F", "#{window_name}").splitlines())


def http_client():
    # Run on the container's loopback, even when Docker is on a different host.
    seen = set()
    for n in range(2):
        def published():
            with urlopen(URL + "state", timeout=5) as response:
                state = json.load(response)
            if state["exercise"] and state["submission"] is None:
                return state

        state = wait_for("published exercise", published)
        sid = state["session"]
        pid = (TRACE / sid).read_text()
        assert pid not in seen
        seen.add(pid)
        assert windows() == {"orchestrator", "classroom", "tutor"}
        assert state["messages"][0]["text"] == "¡Hola!"

        def post(route, **data):
            req = Request(URL + route, json.dumps(dict(session=sid, **data)).encode(), {
                "Content-Type": "application/json", "Origin": "http://localhost:8080",
            })
            with urlopen(req, timeout=15) as response:
                return json.load(response)

        post("message", id="intro", text="¡Buenos días!")
        result = post("submit", exercise_id=state["exercise"]["id"], answers={"q": "Hola"})
        assert result["submission"]["answers"] == {"q": "Hola"}
        assert post("end", id="finish")["phase"] == "ending"
        marker = TRACE / f"done-{n}"
        wait_for("assessment", lambda: marker.exists() and marker.read_text() == sid)
        print(f"Lesson {n + 1} and local learner sync passed", flush=True)
    assert windows() == {"orchestrator", "classroom"}
    with urlopen(URL + "state", timeout=5) as response:
        assert json.load(response)["session"] is None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", action="store_true", help="use compose.workspace.yml")
    parser.add_argument("--image", default="spanish-tutor:latest")
    args = parser.parse_args()
    os.chdir(Path(__file__).resolve().parents[1])
    project = "spanish-e2e-" + secrets.token_hex(8)
    env = os.environ.copy()
    env.pop("SPANISH_VOLUME_PREFIX", None)
    env.pop("LEARNER_REPO", None)
    compose = ["docker", "compose", "-p", project, "-f", "compose.yml"]
    if args.workspace:
        compose[:0] = ["sudo", "-n"]
        compose.extend(["-f", "compose.workspace.yml"])
    with tempfile.TemporaryDirectory() as tmp:
        override = Path(tmp) / "override.yml"
        override.write_text(f"""services:
  tutor:
    image: {json.dumps(args.image)}
    network_mode: none
    ports: !override []
    environment:
      LEARNER_REPO: ""
      GIT_CREDENTIAL_FORWARDER_SERVER: 127.0.0.1:1
      OAUTH2_FORWARDER_SERVER: 127.0.0.1:1
""")
        settings = Path(tmp) / "test.env"
        settings.write_text(f"SPANISH_VOLUME_PREFIX={project}\nLEARNER_REPO=\n")
        compose.extend(["--env-file", str(settings), "-f", str(override)])
        config = json.loads(subprocess.check_output([*compose, "config", "--format", "json"], env=env))
        tutor = config["services"]["tutor"]
        if tutor.get("network_mode") != "none" or tutor["environment"].get("LEARNER_REPO"):
            raise RuntimeError("Refusing to run outside offline mode")
        if not any(m["type"] == "volume" and m["source"] == "learning"
                   and m["target"] == str(LESSONS) for m in tutor["volumes"]):
            raise RuntimeError("Expected a temporary learner volume")
        for name, volume in config["volumes"].items():
            if name != "workspace" and volume["name"] != f"{project}-{name}":
                raise RuntimeError("Refusing to use non-test volumes")

        def invoke(*command, **kwargs):
            subprocess.run([*compose, *command], env=env, check=True, **kwargs)

        try:
            invoke("up", "--no-build", "--pull", "never", "-d", "--wait", "--wait-timeout", "60", "tutor")
            invoke("exec", "-T", "tutor", "bash", "-eu", "-c", """
mkdir /tmp/e2e
ln -s /opt/spanish/tests/e2e.py /tmp/e2e/codex
export PATH=/tmp/e2e:$PATH
test "$(command -v codex)" = /tmp/e2e/codex
jq -e 'all(.agents[]; .provider == "codex")' config/team.json >/dev/null
container/setup.sh >/dev/null
container/start-team.sh
python3 tests/e2e.py --client
""", timeout=180)
        finally:
            invoke("down", "-v", "--timeout", "5")


if __name__ == "__main__":
    if Path(sys.argv[0]).name == "codex":
        fake_codex()
    elif sys.argv[1:] == ["--client"]:
        http_client()
    else:
        main()
