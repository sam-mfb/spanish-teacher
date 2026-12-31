"""Exercise the actual classroom CLI and HTTP handler with a temporary lesson and bus."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
import importlib.util
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import tempfile
import threading

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("server", root / "classroom/server.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


def request(path="/api/state", payload=None, origin=None, expected=200, headers=None):
    client = HTTPConnection("127.0.0.1", port, timeout=5)
    if payload is None:
        client.request("GET", path)
    else:
        if headers is None:
            headers = {"Origin": origin or f"http://127.0.0.1:{port}"}
        headers = {"Content-Type": "application/json", **headers}
        client.request("POST", path, json.dumps(payload).encode(), headers)
    response = client.getresponse()
    if path == "/api/audio" and response.status == 200:
        assert response.getheader("Content-Type") == "audio/mpeg"
        assert response.getheader("Cache-Control") == "no-store"
    body = response.read()
    client.close()
    if expected is None:
        return response.status
    assert response.status == expected, (response.status, body[:100])
    return json.loads(body) if response.getheader("Content-Type").startswith("application/json") else body


def publish(data, ok=True):
    path = learning / "exercise.json"
    path.write_text(json.dumps(data))
    result = subprocess.run([root / "scripts/classroom", "publish", path],
                            env={**os.environ, "SPANISH_LEARNING": str(learning),
                                 "SPANISH_AGENT": "classroom"}, capture_output=True, text=True)
    assert (result.returncode == 0) == ok, result.stderr
    return result.stdout.strip()


def check():
    assert request("/health")["ok"]
    assert request()["session"] is None
    request("/../scripts/bus", expected=404)
    for route, (filename, _) in server.STATIC.items():
        assert request(route) == (root / "classroom/static" / filename).read_bytes()
    sid = "20261228-221000-abcdef12"
    exercise = {"session": sid, "title": "Práctica", "questions": [
        {"type": "text", "id": "a", "prompt": "¿Cómo estás?"},
        {"type": "choice", "id": "b", "prompt": "Elige", "options": ["sí", "no"]},
        {"type": "longtext", "id": "c", "prompt": "Escribe"},
    ]}
    publish(exercise, ok=False)
    session = learning / "sessions" / sid
    session.mkdir(parents=True)
    current = learning / "current"
    current.write_text(sid + "\n")
    publish(dict(exercise, session="old"), ok=False)
    publish(dict(exercise, questions=exercise["questions"] * 2), ok=False)
    publish(dict(exercise, solutions=["sí"]), ok=False)
    key = publish(exercise)
    log = session / "exercises.jsonl"
    record = json.loads(log.read_text())
    record["exercise"]["notes"] = "private"
    record["exercise"]["questions"][0]["solution"] = "private"
    log.write_text(json.dumps(record) + "\n")
    assert "private" not in json.dumps(request())
    assert request()["exercise"]["id"] == key
    answers = {"a": "bien", "b": "sí", "c": "¡Hola!\nAdiós"}
    payload = {"session": sid, "exercise_id": key, "answers": answers}
    path = "/api/submit"
    request(path, payload, origin="https://example.org", expected=403)
    request(path, dict(payload, exercise_id="old"), expected=409)
    for bad in [{}, dict(answers, a=" "), dict(answers, b="tal vez"), dict(answers, c="a"*4001)]:
        request(path, dict(payload, answers=bad), expected=400)
    with ThreadPoolExecutor(2) as pool:
        statuses = pool.map(lambda _: request(path, payload, expected=None), range(2))
        assert sorted(statuses) == [200, 409]
    assert request()["submission"]["answers"] == answers
    server.ROOT = learning
    bus = learning / "scripts/bus"
    bus.parent.mkdir()
    bus.write_text("#!/bin/sh\nexit 1\n")
    bus.chmod(0o755)
    try:
        server.notify()
    except subprocess.CalledProcessError:
        pass
    else:
        raise AssertionError("Expected bus failure")
    assert not request()["submission"]["notified"]
    publish(exercise, ok=False)
    bus.write_text("""#!/bin/sh
echo "$SPANISH_AGENT $SPANISH_LESSON_ID $*" >> "$(dirname "$0")/notice"
""")
    server.notify()
    server.notify()
    notice, = bus.with_name("notice").read_text().splitlines()
    assert notice.startswith(f"classroom {sid} send tutor ") and key in notice
    assert request()["submission"]["notified"]
    assert publish(exercise) != key and request()["submission"] is None
    events = [json.loads(line) for line in (session / "exercises.jsonl").read_text().splitlines()]
    assert [e["type"] for e in events] == ["publish", "submit", "notified", "publish"]
    server.ROOT = root
    current.unlink()
    assert request()["exercise"] is None
    request(path, payload, expected=409)


# Silent MPEG-1 Layer III frames. Exercise Chromium's actual decoder offline.
FRAME = b"\xff\xfb\x90\x64" + bytes(413)
CLIP = FRAME * 400


class MockSpeech(BaseHTTPRequestHandler):
    calls = []
    started = threading.Event()
    release = threading.Event()
    status = 200
    mime = "audio/mpeg"
    clip = CLIP

    def log_message(self, *args):
        pass

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.headers["xi-api-key"] == "synthetic"
        self.calls.append((self.path, payload))
        self.started.set()
        assert self.release.wait(4)
        self.send_response(self.status)
        self.send_header("Content-Type", self.mime)
        self.send_header("Content-Length", str(len(self.clip)))
        self.end_headers()
        self.wfile.write(self.clip)


def audio():
    sid = "20261228-221200-abcd3333"
    other = "20261228-221200-abcd4444"
    current = learning / "current"
    greeting = "¡Hola! Dijiste «sí»."
    for lesson in (sid, other):
        directory = learning / "sessions" / lesson
        directory.mkdir()
        log = directory / "exercises.jsonl"
        server.append(log, type="learner", id="learner-a", text="private", time="now")
        for name in ("hi", "two", "late"):
            server.append(log, type="tutor", id="tutor-" + name, text=greeting,
                          time="now", notes="private")
        server.append(log, type="tutor", id="tutor-long", text="a" * 4001, time="now")
    current.write_text(sid)
    path = "/api/audio"
    payload = dict(session=sid, id="tutor-hi")
    assert not request()["speech"]
    request(path, payload, expected=503)
    secret = learning.parent / "mock-key"
    assert server.speech.configured(secret) is None
    secret.write_text("invalid\nheader")
    assert server.speech.configured(secret) is None
    secret.write_text("synthetic\n")
    with patch.dict(os.environ, ELEVENLABS_VOICE_ID="bad/path"):
        assert server.speech.configured(secret) is None
    with patch.dict(os.environ, ELEVENLABS_VOICE_ID="custom"):
        assert server.speech.configured(secret).voice == "custom"
    server.SPEECH = server.speech.configured(secret)
    assert request()["speech"] and "synthetic" not in json.dumps(request())
    request(path, expected=404)
    for headers in [{}, {"Origin": "https://example.org"},
                    {"Origin": "https://example.org", "Host": "example.org"},
                    {"Origin": f"http://127.0.0.1:{port}", "Sec-Fetch-Site": "cross-site"}]:
        request(path, payload, headers=headers, expected=403)
    request(path, dict(payload, text="arbitrary"), expected=400)
    request(path, dict(payload, id="tutor-long"), expected=400)
    request(path, dict(payload, id="x"*600), expected=413)
    request(path, dict(payload, session=other), expected=409)
    for key in ("learner-a", "tutor-unknown", "../"):
        request(path, dict(payload, id=key), expected=409)
    assert not MockSpeech.calls
    with ThreadPoolExecutor(3) as pool:
        jobs = [pool.submit(request, path, payload) for _ in range(3)]
        assert MockSpeech.started.wait(2)
        assert request()["session"] == sid  # no network wait under the lesson lock
        MockSpeech.release.set()
        assert all(job.result() == CLIP for job in jobs)
    assert request(path, payload) == CLIP
    assert MockSpeech.calls == [("/v1/text-to-speech/UNIruiz09F4kWYjRpOvy?output_format=mp3_44100_128",
                                 dict(text=greeting, model_id="eleven_multilingual_v2"))]

    # A long lesson must still replay the original greeting without another charge.
    log = learning / "sessions" / sid / "exercises.jsonl"
    for i in range(1, 10):
        key = f"tutor-extra-{i}"
        server.append(log, type="tutor", id=key, text=f"Ejemplo {i}", time="now")
        with patch.object(MockSpeech, "clip", FRAME * i):
            assert request(path, dict(payload, id=key)) == MockSpeech.clip
    assert request(path, payload) == CLIP
    assert len(MockSpeech.calls) == 10

    second = dict(payload, id="tutor-two")
    for status, mime, clip in [(429, "application/json", b"private diagnostic"),
                               (302, "audio/mpeg", CLIP), (200, "text/html", b"error"),
                               (200, "audio/mpeg", b"")]:
        with patch.multiple(MockSpeech, status=status, mime=mime, clip=clip):
            assert request(path, second, expected=503) == {"error": "Audio unavailable"}
    with patch.object(server.speech, "MAX_AUDIO", 1024):
        request(path, second, expected=503)
    with patch.object(server.speech, "HTTPSConnection", side_effect=TimeoutError):
        request(path, second, expected=503)
    assert request(path, second) == CLIP

    MockSpeech.started.clear()
    MockSpeech.release.clear()
    with ThreadPoolExecutor(1) as pool:
        late = pool.submit(request, path, dict(payload, id="tutor-late"), expected=409)
        assert MockSpeech.started.wait(2)
        current.write_text(other)
        assert request()["session"] == other
        MockSpeech.release.set()
        late.result()
    request(path, payload, expected=409)
    count = len(MockSpeech.calls)
    assert request(path, dict(payload, session=other)) == CLIP
    assert len(MockSpeech.calls) == count + 1
    current.unlink()
    assert not request()["session"] and not server.SPEECH.cache


def audio_limits():
    speech = server.speech.Speech(b"synthetic", "voice")
    speech.select("first")
    a, b, c = [dict(id=key, text=key) for key in "abc"]
    started = threading.Event()
    release = threading.Event()

    def fetch(text):
        if text == "b":
            started.set()
            assert release.wait(4)
            return b"12345"
        return b"123"

    with (patch.multiple(server.speech, MAX_AUDIO=5, MAX_CACHE_BYTES=8),
          patch.object(speech, "fetch", side_effect=fetch) as provider):
        first = speech.request(a)
        assert first.result(timeout=2) == b"123"
        pending = speech.request(b)
        try:
            assert started.wait(2)
            assert speech.request(b) is pending
            assert speech.request(c) is None
            assert speech.request(a) is first
        finally:
            release.set()
        assert pending.result(timeout=2) == b"12345"
        assert speech.request(c) is None
        assert speech.request(a) is first
        assert provider.call_count == 2

        speech.select("second")
        assert speech.request(a).result(timeout=2) == b"123"
        with patch.object(server.speech, "MAX_CLIPS", 1):
            assert speech.request(c) is None
        assert provider.call_count == 3


def chat():
    sid = "20261228-221100-abcd1111"
    other = "20261228-221200-abcd2222"
    current = learning / "current"
    directory = learning / "sessions" / sid
    directory.mkdir()
    (learning / "sessions" / other).mkdir()
    for name in ("briefing", "observations"):
        (directory / f"{name}.md").write_text("private note")
    path = "/api/message"
    unsafe = '<img src=x onerror=alert(1)>\n$(false) `echo` ¿Sí?'
    turn = dict(session=sid, id="one", text=unsafe)
    request(path, turn, expected=409)
    assert request()["phase"] == "idle"
    current.write_text(sid)
    env = dict(PATH=os.environ["PATH"], SPANISH_LEARNING=str(learning), SPANISH_AGENT="tutor",
               SPANISH_LESSON_ID=sid)
    # Copy the CLI to run --team with a synthetic private bus only.
    for name in ("scripts/classroom", "classroom/server.py", "classroom/journal.py", "classroom/speech.py"):
        (learning / name).parent.mkdir(exist_ok=True)
        shutil.copy(root / name, learning / name)
    cli = learning / "scripts/classroom"
    bus = learning / "scripts/bus"
    bus.write_text('#!/bin/sh\necho "[$SPANISH_LESSON_ID] classroom: private team notice"\n')
    wait = [cli, "wait", "--timeout", "0"]

    def run(args, body="", ok=True, **changes):
        r = subprocess.run(args, input=body, env={**env, **changes}, timeout=6,
                           capture_output=True, text=True)
        assert (r.returncode == 0) == ok, r.stderr
        return json.loads(r.stdout or "null")

    def message(key, text, reply=None, **kwargs):
        data = dict(id=key, text=text)
        if reply:
            data["reply_to"] = reply
        return run([cli, "message"], json.dumps(data), **kwargs)

    assert run(wait)["type"] == "timeout"
    run(wait, ok=False, SPANISH_AGENT="classroom")
    run(wait, ok=False, SPANISH_LESSON_ID="")
    message("hi", "¡Hola!", ok=False, SPANISH_AGENT="orchestrator")
    message("hi", "¡Hola!")
    message("hi", "¡Hola!")
    message("hi", "changed", ok=False)
    assert run([cli, "wait", "--team", "--timeout", "2"])["type"] == "team"
    assert len(request()["messages"]) == 1
    assert "private" not in json.dumps(request())
    request(path, turn, origin="http://example.org", expected=403)
    for invalid in [dict(turn, role="tutor"), dict(turn, reply_to="hi"), dict(turn, id="../"),
                    dict(turn, text=" "), dict(turn, text="x"*4001)]:
        request(path, invalid, expected=400)
    exercise = dict(session=sid, title="Práctica",
                    questions=[dict(type="text", id="a", prompt="¿Bien?")])
    key = publish(exercise)
    bus.write_text('#!/bin/sh\ntouch "$SPANISH_LEARNING/waiting"\nexit 1\n')
    with subprocess.Popen([cli, "wait", "--team", "--timeout", "4"], env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as waiter:
        for _ in range(100):
            if (learning / "waiting").exists():
                break
            time.sleep(.02)
        assert (learning / "waiting").exists()
        run(wait, ok=False)
        with ThreadPoolExecutor(2) as pool:
            states = list(pool.map(lambda _: request(path, turn), range(2)))
        assert states[0] == states[1] == request()
        result = json.loads(waiter.communicate(timeout=5)[0])
    assert result["text"] == unsafe and result == run(wait)
    request(path, dict(turn, text="changed"), expected=409)
    request("/api/submit", dict(session=sid, exercise_id=key, answers={"a": unsafe}))
    request(path, dict(turn, id="two"))
    finish = dict(session=sid, id="finish")
    ending = request("/api/end", finish)
    assert ending == request("/api/end", finish) == request()
    assert ending["phase"] == "ending" and len(ending["messages"]) == 4
    request(path, dict(turn, id="three"), expected=409)
    publish(exercise, ok=False)
    handover = [root / "scripts/lesson", "handover"]
    run(handover, "too early", ok=False)
    message("bad", "¡Bien!", key, ok=False)
    for i, kind in enumerate(("learner", "exercise", "learner", "end")):
        event = run(wait)
        assert event["type"] == kind and event["phase"] == "ending"
        if kind == "exercise":
            assert event["answers"] == {"a": unsafe} and event["id"] == key
        message(str(i), "Gracias", event["id"])
        message(str(i), "Gracias", event["id"])
        message("duplicate", "Gracias", event["id"], ok=False)
    assert run(wait)["type"] == "handover"
    run(handover, "private handover")
    assert request()["phase"] == "debrief" and "private" not in json.dumps(request())
    assert run(wait)["type"] == "closed"
    message("late", "Hola", ok=False)
    request(path, dict(turn, id="four"), expected=409)
    current.write_text(other)
    assert not request()["messages"] and not request()["exercise"]
    request(path, turn, expected=409)
    request("/api/end", finish, expected=409)
    message("stale", "Hola", ok=False)
    run(wait, ok=False)
    with subprocess.Popen([cli, "wait", "--timeout", "4"], env={**env, "SPANISH_LESSON_ID": other},
                          stderr=subprocess.DEVNULL) as waiter:
        time.sleep(.2)
        current.unlink()
        assert waiter.wait(timeout=2) != 0
    assert request()["phase"] == "idle"
    if "--browser" in sys.argv:
        current.write_text(other)
        publish(dict(exercise, session=other))
        subprocess.run(["node", root / "tests/classroom-browser.js", str(port)], cwd=root,
                       env={**os.environ, **env, "SPANISH_LESSON_ID": other}, check=True, timeout=55)


with tempfile.TemporaryDirectory() as tmp:
    learning = server.LEARNING = Path(tmp) / "learning"
    learning.mkdir()

    def local_connection(host, timeout):
        assert host == "api.elevenlabs.io" and 0 < timeout <= 30
        return HTTPConnection(*provider.server_address, timeout=timeout)

    with (ThreadingHTTPServer(("127.0.0.1", 0), MockSpeech) as provider,
          patch.object(server.speech, "HTTPSConnection", local_connection),
          patch.dict(os.environ, ELEVENLABS_VOICE_ID=server.speech.DEFAULT_VOICE),
          server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler) as http):
        port = http.server_port
        worker = threading.Thread(target=http.serve_forever)
        mock = threading.Thread(target=provider.serve_forever)
        mock.start()
        worker.start()
        try:
            check()
            diagnostics = StringIO()
            with redirect_stderr(diagnostics):
                audio()
                audio_limits()
            assert not any(value in diagnostics.getvalue()
                           for value in ("synthetic", "private", "Dijiste", "tutor-hi", "Traceback"))
            chat()
        finally:
            http.shutdown()
            worker.join()
            provider.shutdown()
            mock.join()
print("Classroom checks passed.")
