"""Replay the session journal under the lesson lifecycle lock."""

import json


def select(source, *fields):
    return {key: source[key] for key in fields if key in source}


class Journal:
    def __init__(self, session, directory=None):
        self.log = None
        self.state = dict(session=session, exercise=None, submission=None, messages=[], waiting=False,
                          phase="active" if session else "idle")
        self.pending = {}
        self.sent = {}
        if directory is None:
            return
        self.log = directory / "exercises.jsonl"
        if directory.is_symlink() or not directory.is_dir() or self.log.is_symlink():
            raise ValueError("Invalid lesson directory or journal")
        if self.log.exists():
            with self.log.open(encoding="utf-8") as records:
                for line in records:
                    self.apply(json.loads(line))
        # Only the presence of a completed handover belongs in browser state.
        for name in ("handover.md", "assessment.md"):
            path = directory / name
            if path.is_file() and path.stat().st_size:
                self.state["phase"] = "debrief"

    def apply(self, event):
        kind = event["type"]
        state = self.state
        if kind == "publish":
            # Rebuild the browser view explicitly. Internal annotations in a
            # private record must never become new API fields.
            source = event["exercise"]
            exercise = select(source, "id", "title", "instructions", "published_at")
            exercise["questions"] = [select(q, "id", "type", "prompt", "options")
                                     for q in source["questions"]]
            state.update(exercise=exercise, submission=None)
        elif kind == "submit":
            source = event["submission"]
            submission = select(source, "exercise_id", "submitted_at", "notified")
            key = submission["exercise_id"]
            if not state["exercise"] or key != state["exercise"]["id"]:
                raise ValueError("Submission does not match worksheet")
            submission["answers"] = {q["id"]: source["answers"][q["id"]]
                                     for q in state["exercise"]["questions"]}
            state["submission"] = submission
            self.pending[key] = dict(type="exercise", id=key, answers=submission["answers"])
        elif kind == "notified":
            state["submission"]["notified"] = True
        elif kind in ("learner", "end", "tutor"):
            key = event["id"]
            self.sent[key] = event
            if kind == "tutor":
                self.pending.pop(event.get("reply_to"), None)
            else:
                self.pending[key] = dict(type=kind, id=key, text=event["text"])
            if kind == "end":
                state["phase"] = "ending"
            state["messages"].append(dict(id=key, role=kind, text=event["text"],
                                          time=event["time"]))

        state["waiting"] = bool(self.pending)

    def first(self):
        return next(iter(self.pending.values()), None)
