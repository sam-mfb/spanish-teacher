"""Local classroom HTTP service and exercise publisher. Requires only Python on Linux."""

from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
LEARNING = Path(os.environ.get("SPANISH_LEARNING", "/data/learning"))
MAX_BYTES = 2_000_000
WAKE = threading.Event()


class Conflict(ValueError):
    """The active lesson or exercise changed."""


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def decode(data):
    try:
        value = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        raise ValueError("Invalid JSON") from None
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def string(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"Expected nonempty text of at most {limit} characters")
    value.encode("utf-8")
    return value


def exercise_from(data):
    if data.keys() - {"session", "title", "instructions", "questions"}:
        raise ValueError("Unexpected exercise fields")
    string(data.get("title"), 200)
    if "instructions" in data:
        string(data["instructions"], 4000)
    questions = data.get("questions")
    if not isinstance(questions, list) or not 1 <= len(questions) <= 30:
        raise ValueError("Expected 1 to 30 questions")
    ids = set()
    for q in questions:
        if not isinstance(q, dict) or q.get("type") not in ("choice", "text", "longtext"):
            raise ValueError("Question type must be choice, text or longtext")
        key = string(q.get("id"), 64)
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", key) or key in ids:
            raise ValueError("Invalid or duplicate question id")
        ids.add(key)
        string(q.get("prompt"), 4000)
        fields = {"id", "type", "prompt"}
        if q["type"] == "choice":
            fields.add("options")
            options = q.get("options")
            if not isinstance(options, list) or not 2 <= len(options) <= 10:
                raise ValueError("Expected 2 to 10 options")
            if len({string(option, 500) for option in options}) != len(options):
                raise ValueError("Duplicate options")
        if q.keys() != fields:
            raise ValueError("Unexpected question fields")
    return {**data, "id": uuid4().hex, "published_at": timestamp()}


@contextmanager
def active():
    # Share the lesson lifecycle lock with scripts/lesson and other publishers.
    with (LEARNING / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            session = (LEARNING / "current").read_text().strip()
        except FileNotFoundError:
            session = None
        state = dict(session=session, exercise=None, submission=None)
        if session is None:
            yield state, None
            return
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", session):
            raise ValueError("Invalid active session")
        log = LEARNING / "sessions" / session / "exercises.jsonl"
        if log.exists():
            with log.open(encoding="utf-8") as records:
                for line in records:
                    event = json.loads(line)
                    if event["type"] == "publish":
                        state.update(exercise=event["exercise"], submission=None)
                    elif event["type"] == "submit":
                        state["submission"] = event["submission"]
                    elif event["type"] == "notified":
                        state["submission"]["notified"] = True
        yield state, log


def append(log, **event):
    with log.open("a", encoding="utf-8") as records:
        records.write(json.dumps(event, ensure_ascii=False) + "\n")
        records.flush()
        os.fsync(records.fileno())


def publish(path):
    if os.environ.get("SPANISH_AGENT", "classroom") != "classroom":
        raise ValueError("Only the classroom role can publish")
    with path.open("rb") as source:
        data = source.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Exercise file too large")
    payload = decode(data)
    session = string(payload.pop("session"), 128) if "session" in payload else None
    exercise = exercise_from(payload)
    with active() as (state, log):
        if not log or session is not None and state["session"] != session:
            raise Conflict("No matching active lesson")
        if state["submission"] and not state["submission"]["notified"]:
            raise Conflict("Previous submission still awaiting tutor notification")
        append(log, type="publish", exercise=exercise)
    print(exercise["id"])


def submit(data):
    with active() as (state, log):
        exercise = state["exercise"]
        if (not exercise or data.get("session") != state["session"]
                or data.get("exercise_id") != exercise["id"]):
            raise Conflict("Exercise no longer active")
        if state["submission"]:
            raise Conflict("Answers already submitted")
        answers = data.get("answers")
        questions = exercise["questions"]
        if not isinstance(answers, dict) or answers.keys() != {q["id"] for q in questions}:
            raise ValueError("Answer every question")
        for q in questions:
            answer = string(answers[q["id"]], 4000 if q["type"] == "longtext" else 500)
            if q["type"] == "choice" and answer not in q["options"]:
                raise ValueError("Invalid choice")
        state["submission"] = dict(exercise_id=exercise["id"], answers=answers,
                                   submitted_at=timestamp(), notified=False)
        append(log, type="submit", submission=state["submission"])
    WAKE.set()
    return state


def notify():
    # Replay unacknowledged submissions after restarts. Never hold the lifecycle
    # lock across a bus call. Delivery is at least once, keyed by exercise ID.
    with active() as (state, log):
        submission = state["submission"]
        if not submission or submission["notified"]:
            return
        session = state["session"]
        key = submission["exercise_id"]
    subprocess.run(
        [ROOT / "scripts/bus", "send", "tutor",
         f"Lesson {session}, exercise {key} submitted. Read the answers in {log}."],
        env={**os.environ, "SPANISH_AGENT": "classroom", "SPANISH_LESSON_ID": session},
        check=True, timeout=15, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    with active() as (latest, current_log):
        if current_log == log and latest["submission"] == submission:
            append(log, type="notified", exercise_id=key, notified_at=timestamp())


def deliver():
    while True:
        WAKE.clear()
        try:
            notify()
        except (OSError, ValueError, subprocess.SubprocessError):
            print("Classroom notification failed, retrying in 5 seconds", file=sys.stderr)
        WAKE.wait(5)


STATIC = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
          "/app.js": ("app.js", "text/javascript")}


class Handler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        # Avoid recording learner input or logging every classroom poll.
        if int(code) >= 400:
            self.log_message("request failed (%s)", code)

    def reply(self, status, data, mime="application/json"):
        if mime == "application/json":
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.partition("?")[0]
        if path == "/health":
            return self.reply(200, {"ok": True})
        if path == "/api/state":
            try:
                with active() as (state, _):
                    pass
            except (OSError, ValueError):
                return self.reply(500, {"error": "Cannot read lesson"})
            return self.reply(200, state)
        if path in STATIC:
            filename, mime = STATIC[path]
            try:
                content = (ROOT / "classroom/static" / filename).read_bytes()
            except OSError:
                return self.reply(404, {"error": "File unavailable"})
            return self.reply(200, content, mime)
        self.reply(404, {"error": "Not found"})

    def do_POST(self):
        if self.path != "/api/submit":
            return self.reply(404, {"error": "Not found"})
        origin = self.headers.get("Origin")
        host = self.headers.get("Host")
        if ((origin is not None and origin not in (f"http://{host}", f"https://{host}"))
                or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"):
            return self.reply(403, {"error": "Cross-origin submission rejected"})
        if self.headers.get_content_type() != "application/json":
            return self.reply(415, {"error": "Expected application/json"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BYTES:
                return self.reply(413, {"error": "Invalid request size"})
            state = submit(decode(self.rfile.read(length)))
        except Conflict as error:
            return self.reply(409, {"error": str(error)})
        except ValueError as error:
            return self.reply(400, {"error": str(error)})
        except OSError:
            return self.reply(500, {"error": "Cannot save answers"})
        self.reply(200, state)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "publish":
        try:
            publish(Path(sys.argv[2]))
        except (ValueError, OSError) as error:
            sys.exit(str(error))
    else:
        address = os.getenv("CLASSROOM_HOST", "0.0.0.0"), int(os.getenv("CLASSROOM_PORT", "8080"))
        with ThreadingHTTPServer(address, Handler) as server:
            threading.Thread(target=deliver, daemon=True).start()
            server.serve_forever()
