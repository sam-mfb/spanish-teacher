"""Optional, server-only ElevenLabs speech with a per-lesson memory cache."""

from concurrent.futures import Future
from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import re
import threading
import time

DEFAULT_VOICE = "UNIruiz09F4kWYjRpOvy"
TIMEOUT = 30
MAX_AUDIO = 8 * 1024 * 1024
MAX_CACHE_BYTES = 64 * 1024 * 1024
MAX_CLIPS = 1024  # Bound message keys and futures even for tiny responses.


def configured(path=Path("/run/secrets/elevenlabs_key")):
    voice = os.getenv("ELEVENLABS_VOICE_ID", DEFAULT_VOICE)
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", voice):
        return None
    try:
        with path.open("rb") as source:
            raw = source.read(515)
    except OSError:
        return None
    if re.fullmatch(rb"[!-~]{1,512}(?:\r?\n)?", raw):
        return Speech(raw.strip(), voice)


class Speech:
    def __init__(self, key, voice):
        self.key = key
        self.voice = voice
        self.lock = threading.Lock()
        self.session = None
        self.cache = {}
        self.cached_bytes = 0
        self.pending = {}
        self.slots = threading.BoundedSemaphore(2)

    def select(self, session):
        with self.lock:
            if session != self.session:
                self.session = session
                self.cache.clear()
                self.cached_bytes = 0
                self.pending.clear()

    def request(self, message):
        # Called under the lesson lock. Never wait for the network here.
        key = (message["id"], message["text"])
        with self.lock:
            if key in self.cache:
                return self.cache[key]
            if key in self.pending:
                return self.pending[key]
            # Reserve a full clip for each pending call before spending credits.
            pending = len(self.pending)
            if (len(self.cache) + pending >= MAX_CLIPS
                    or self.cached_bytes + (pending + 1) * MAX_AUDIO > MAX_CACHE_BYTES):
                return None
            if not self.slots.acquire(blocking=False):
                return None
            result = self.pending[key] = Future()
            try:
                threading.Thread(target=self.generate, args=(key, result), daemon=True).start()
            except RuntimeError:
                del self.pending[key]
                self.slots.release()
                return None
            return result

    def generate(self, key, result):
        audio = None
        try:
            audio = self.fetch(key[1])
        except (OSError, ValueError, HTTPException):
            # Never forward provider diagnostics, headers or submitted text.
            pass
        finally:
            with self.lock:
                self.slots.release()
                # A lesson change discards even late completions with identical IDs.
                if self.pending.get(key) is not result:
                    audio = None
                else:
                    del self.pending[key]
                    if audio:
                        self.cache[key] = result
                        self.cached_bytes += len(audio)
                result.set_result(audio)

    def fetch(self, text):
        deadline = time.monotonic() + TIMEOUT
        connection = HTTPSConnection("api.elevenlabs.io", timeout=TIMEOUT)
        try:
            connection.request(
                "POST", f"/v1/text-to-speech/{self.voice}?output_format=mp3_44100_128",
                json.dumps(dict(text=text, model_id="eleven_multilingual_v2")).encode(),
                {"xi-api-key": self.key, "Content-Type": "application/json", "Accept": "audio/mpeg"},
            )
            # No redirects, retries, provider error bodies or arbitrary content.
            with connection.getresponse() as response:
                if response.status != 200 or response.headers.get_content_type() != "audio/mpeg":
                    return None
                if response.length is not None and not 0 < response.length <= MAX_AUDIO:
                    return None
                audio = bytearray()
                while time.monotonic() < deadline:
                    chunk = response.read1(65536)
                    if not chunk:
                        if not response.length:
                            return bytes(audio)
                        return None
                    audio.extend(chunk)
                    if len(audio) > MAX_AUDIO:
                        return None
        finally:
            connection.close()
