"""Exercise the actual classroom CLI and HTTP handler with a temporary lesson and bus."""

from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("server", root / "classroom/server.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


def request(path="/api/state", payload=None, origin=None, expected=200):
    client = HTTPConnection("127.0.0.1", port, timeout=5)
    if payload is None:
        client.request("GET", path)
    else:
        headers = {"Content-Type": "application/json", "Origin": origin or f"http://127.0.0.1:{port}"}
        client.request("POST", path, json.dumps(payload).encode(), headers)
    response = client.getresponse()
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
    current.unlink()
    assert request()["exercise"] is None
    request(path, payload, expected=409)


with tempfile.TemporaryDirectory() as tmp:
    learning = server.LEARNING = Path(tmp)
    with server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler) as http:
        port = http.server_port
        worker = threading.Thread(target=http.serve_forever)
        worker.start()
        try:
            check()
        finally:
            http.shutdown()
            worker.join()
print("Classroom checks passed.")
