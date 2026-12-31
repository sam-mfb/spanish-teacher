"""Serve the classroom, publish worksheets and exchange turns with the tutor."""

import argparse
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
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "classroom"))
from journal import Journal
import speech

LEARNING = Path(os.environ.get("SPANISH_LEARNING", "/data/learning"))
MAX_BYTES = 2_000_000
WAKE = threading.Event()
SPEECH = None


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
        if SPEECH:
            SPEECH.select(session)
        if session is None:
            yield Journal(None)
            return
        if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}", session):
            raise ValueError("Invalid active session")
        yield Journal(session, LEARNING / "sessions" / session)


def append(log, **event):
    with log.open("a", encoding="utf-8") as records:
        records.write(json.dumps(event, ensure_ascii=False) + "\n")
        records.flush()
        os.fsync(records.fileno())


def publish(path):
    if os.environ.get("SPANISH_AGENT") != "classroom":
        raise ValueError("Only the classroom role can publish")
    with path.open("rb") as source:
        data = source.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Exercise file too large")
    payload = decode(data)
    session = string(payload.pop("session", None), 128)
    exercise = exercise_from(payload)
    with active() as lesson:
        state, log = lesson.state, lesson.log
        if state["phase"] != "active" or session != state["session"]:
            raise Conflict("No matching active lesson")
        submission = state["submission"]
        if submission and not submission["notified"] and submission["exercise_id"] in lesson.pending:
            raise Conflict("Previous submission still awaiting tutor notification")
        append(log, type="publish", exercise=exercise)
    print(exercise["id"])


def submit(data):
    with active() as lesson:
        state, log = lesson.state, lesson.log
        exercise = state["exercise"]
        if (state["phase"] != "active" or not exercise or data.get("session") != state["session"]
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
        submission = dict(exercise_id=exercise["id"], answers=answers,
                          submitted_at=timestamp(), notified=False)
        append(log, type="submit", submission=submission)
        lesson.apply(dict(type="submit", submission=submission))
    WAKE.set()
    return state


def notify():
    # Replay unacknowledged submissions after restarts. Never hold the lifecycle
    # lock across a bus call. Delivery is at least once, keyed by exercise ID.
    with active() as lesson:
        state, log = lesson.state, lesson.log
        submission = state["submission"]
        if (not submission or submission["notified"] or state["phase"] == "debrief"
                or submission["exercise_id"] not in lesson.pending):
            return
        session = state["session"]
        key = submission["exercise_id"]
    subprocess.run(
        [ROOT / "scripts/bus", "send", "tutor",
         f"Lesson {session}, exercise {key} submitted. Feedback via classroom wait only."],
        env={**os.environ, "SPANISH_AGENT": "classroom", "SPANISH_LESSON_ID": session},
        check=True, timeout=15, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    with active() as latest:
        if latest.log == log and latest.state["submission"] == submission:
            append(log, type="notified", exercise_id=key, notified_at=timestamp())


def deliver():
    while True:
        WAKE.clear()
        try:
            notify()
        except (OSError, ValueError, subprocess.SubprocessError):
            print("Classroom notification failed, retrying in 5 seconds", file=sys.stderr)
        WAKE.wait(5)


def tutor_audio(data):
    if data.keys() != {"session", "id"}:
        raise ValueError("Expected session and message ID")
    key = string(data["id"], 86)
    with active() as lesson:
        session = lesson.state["session"]
        message = lesson.sent.get(key)
        if not session or session != data["session"] or not message or message["type"] != "tutor":
            raise Conflict("No matching tutor message")
        string(message["text"], 4000)
        result = SPEECH.request(message)
    try:
        audio = result.result(timeout=speech.TIMEOUT) if result else None
    except TimeoutError:
        audio = None
    with active() as lesson:
        if session != lesson.state["session"] or message != lesson.sent.get(key):
            raise Conflict("Tutor message changed")
    return audio


STATIC = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
          "/audio.js": ("audio.js", "text/javascript"),
          "/app.js": ("app.js", "text/javascript")}


class Handler(BaseHTTPRequestHandler):
    def local_host(self):
        return re.fullmatch(r"(localhost|127\.0\.0\.1|\[::1\])(:[0-9]{1,5})?",
                            self.headers.get("Host", ""))

    def reply_state(self, state):
        self.reply(200, dict(state, speech=bool(SPEECH and self.local_host())))

    def log_request(self, code="-", size="-"):
        # Avoid recording learner input or logging every classroom poll.
        if int(code) >= 400:
            self.log_message("request failed (%s)", code)

    def reply(self, status, data, mime="application/json"):
        if mime == "application/json":
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime if mime == "audio/mpeg" else mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; media-src blob:; frame-ancestors 'none'; object-src 'none'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.partition("?")[0]
        if path == "/health":
            return self.reply(200, {"ok": True})
        if path == "/api/state":
            try:
                with active() as lesson:
                    state = lesson.state
            except (OSError, ValueError):
                return self.reply(500, {"error": "Cannot read lesson"})
            return self.reply_state(state)
        if path in STATIC:
            filename, mime = STATIC[path]
            try:
                content = (ROOT / "classroom/static" / filename).read_bytes()
            except OSError:
                return self.reply(404, {"error": "File unavailable"})
            return self.reply(200, content, mime)
        self.reply(404, {"error": "Not found"})

    def do_POST(self):
        if self.path not in ("/api/submit", "/api/message", "/api/end", "/api/audio"):
            return self.reply(404, {"error": "Not found"})
        audio = self.path == "/api/audio"
        origin = self.headers.get("Origin")
        host = self.headers.get("Host")
        if ((audio and (not origin or not self.local_host()))
                or (origin is not None and origin not in (f"http://{host}", f"https://{host}"))
                or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"):
            return self.reply(403, {"error": "Cross-origin submission rejected"})
        if self.headers.get_content_type() != "application/json":
            return self.reply(415, {"error": "Expected application/json"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= (512 if audio else MAX_BYTES):
                return self.reply(413, {"error": "Invalid request size"})
            if audio:
                self.connection.settimeout(10)
            body = self.rfile.read(length)
            if audio and len(body) != length:
                return self.reply(400, {"error": "Incomplete request"})
            data = decode(body)
            if audio:
                if not SPEECH:
                    return self.reply(503, {"error": "Audio disabled"})
                clip = tutor_audio(data)
            elif self.path == "/api/submit":
                state = submit(data)
            else:
                state = post(data, "end" if self.path == "/api/end" else "learner")
        except Conflict as error:
            return self.reply(409, {"error": str(error)})
        except ValueError as error:
            return self.reply(400, {"error": str(error)})
        except OSError:
            if audio:
                return self.reply(503, {"error": "Audio unavailable"})
            return self.reply(500, {"error": "Cannot save turn"})
        if audio:
            if not clip:
                return self.reply(503, {"error": "Audio unavailable"})
            try:
                return self.reply(200, clip, "audio/mpeg")
            except OSError:
                # Stop, mute and lesson changes can abort a pending fetch.
                return
        self.reply_state(state)


def tutor_session():
    session = os.environ.get("SPANISH_LESSON_ID")
    if os.environ.get("SPANISH_AGENT") != "tutor" or not session:
        raise Conflict("Expected a session-bound tutor")
    return session


def post(data, role):
    tutor = role == "tutor"
    session = tutor_session() if tutor else data.get("session")
    fields = {"id", "text", "reply_to"} if tutor else {"session", "id", "text"}
    if role == "end":
        fields.remove("text")
    if data.keys() - fields:
        raise ValueError("Unexpected message fields")
    key = string(data.get("id"), 80)
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", key):
        raise ValueError("Invalid message ID")
    event = dict(type=role, id=f"{role}-{key}",
                 text="Fin de clase solicitado." if role == "end" else string(data.get("text"), 4000))
    if "reply_to" in data:
        event["reply_to"] = string(data["reply_to"], 96)
    with active() as lesson:
        state = lesson.state
        if not session or session != state["session"]:
            raise Conflict("No matching active lesson")
        previous = lesson.sent.get(event["id"])
        if previous:
            if previous != dict(event, time=previous["time"]):
                raise Conflict("Message ID already used")
            return state
        if state["phase"] == "debrief" or (not tutor and state["phase"] != "active"):
            raise Conflict("Lesson ending")
        # Persist the acknowledgment in the reply itself. Interrupted waits
        # replay the same event until a reply commits under this lock.
        if "reply_to" in event and event["reply_to"] != next(iter(lesson.pending), None):
            raise Conflict("Reply must address the oldest pending turn")
        event["time"] = timestamp()
        append(lesson.log, **event)
        lesson.apply(event)
        return state


def wait(timeout, team):
    session = tutor_session()
    with active() as lesson:
        if lesson.state["session"] != session:
            raise Conflict("No matching active lesson")
        # A separate per-session lock excludes overlapping tutor waiters
        # without blocking browser writes, replies or a change of lesson.
        fd = os.open(lesson.log.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Conflict("A tutor wait is already running") from None
        return receive(session, timeout, team)
    finally:
        os.close(fd)


def receive(session, timeout, team):
    deadline = time.monotonic() + timeout
    notice = None
    while True:
        with active() as lesson:
            if lesson.state["session"] != session:
                raise Conflict("No matching active lesson")
            phase = lesson.state["phase"]
            result = dict(session=session, phase=phase)
            if phase == "debrief":
                return dict(result, type="closed")
            if notice:
                return dict(result, type="team", text=notice)
            if lesson.pending:
                return dict(result, **lesson.first())
            if phase == "ending":
                return dict(result, type="handover")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return dict(result, type="timeout")
        # The bus carries team coordination only. Never hold .lock while
        # waiting. Browser turns survive bus outages and late notifications.
        if team and remaining >= 1:
            try:
                bus = subprocess.run([ROOT / "scripts/bus", "wait", "--timeout", "1"],
                                     capture_output=True, text=True, timeout=min(4, remaining))
                if bus.returncode == 0:
                    notice = bus.stdout.rstrip()
                    continue
                if bus.returncode == 3:
                    continue
            except (OSError, subprocess.TimeoutExpired):
                pass
            print("Team bus unavailable. Continuing local wait.", file=sys.stderr)
            team = False
        time.sleep(max(0, min(0.4, deadline - time.monotonic())))


def main():
    global SPEECH
    if len(sys.argv) == 1:
        SPEECH = speech.configured()
        address = os.getenv("CLASSROOM_HOST", "0.0.0.0"), int(os.getenv("CLASSROOM_PORT", "8080"))
        with ThreadingHTTPServer(address, Handler) as server:
            threading.Thread(target=deliver, daemon=True).start()
            server.serve_forever()
        return
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("publish").add_argument("file", type=Path)
    commands.add_parser("message", help="Read one tutor message as JSON from stdin")
    waiting = commands.add_parser("wait", help="Read the next unacknowledged turn")
    waiting.add_argument("--timeout", type=int, default=45)
    waiting.add_argument("--team", action="store_true", help="Also receive private team messages")
    args = parser.parse_args()
    if args.command == "publish":
        return publish(args.file)
    if args.command == "message":
        raw = sys.stdin.buffer.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Message too large")
        data = decode(raw)
        state = post(data, "tutor")
        result = dict(session=state["session"], id="tutor-" + data["id"], phase=state["phase"])
    else:
        if args.timeout < 0:
            parser.error("timeout must be nonnegative")
        result = wait(args.timeout, args.team)
    print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as error:
        sys.exit(str(error))
