"""Read the local model's NDJSON and forward complete, screened sentences."""
import asyncio
import contextvars
import http.client
import json
import logging
import re
import socket
import threading
import time

_active = contextvars.ContextVar("aitam_web_reply", default=None)
_BLOCKED = re.compile(
    r"\b(?:a[ .-]*i[ .-]*t[ .-]*a[ .-]*m|aditya institute|tekkali)\b"
    r"|(?:sources?|records consulted)\s*:|\.(?:docx?|xlsx?)\b", re.I
)
_BOUNDARY = re.compile(r"""[.!?]+["')\]]*(?=\s)|\n(?=\S)""")
_SHORT = re.compile(r"\b(?:[A-Za-z]|e\.g|i\.e|Dr|Mr|Mrs|Ms|Prof|vs|No|\d{1,2})\.$", re.I)
UNVERIFIED = "I couldn't verify this response. Please separate the general topic from any college details."


class Cancelled(Exception):
    pass


class Turn:
    def __init__(self):
        self.loop = asyncio.get_running_loop()
        self.events = asyncio.Queue()
        self.stop = threading.Event()
        self.sock = None
        self.sent = ""

    def send(self, **event):
        if not self.stop.is_set():
            self.loop.call_soon_threadsafe(self.events.put_nowait, event)

    def publish(self, text):
        if text and not self.stop.is_set():
            self.sent += text
            self.send(answer=text, progressive=True)

    def cancel(self):
        self.stop.set()
        sock = self.sock
        if sock:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def _packets(turn, args, timeout):
    """Read from loopback only, with bounded output and no redirect or proxy."""
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=timeout)
    deadline = time.monotonic() + timeout
    remaining = 2_000_000
    try:
        if turn.stop.is_set():
            raise Cancelled()
        payload = json.dumps(dict(args, stream=True)).encode()
        conn.request("POST", "/api/chat", payload, {"Content-Type": "application/json"})
        turn.sock = conn.sock
        if turn.stop.is_set():
            raise Cancelled()
        response = conn.getresponse()
        if response.status != 200:
            raise OSError(f"Ollama HTTP {response.status}")
        while not turn.stop.is_set():
            if time.monotonic() > deadline:
                raise TimeoutError("Local model timed out")
            line = response.readline(remaining + 1)
            remaining -= len(line)
            if not line or remaining < 0:
                raise ValueError("Incomplete or oversized local reply")
            if line.strip():
                packet = json.loads(line)
                if not isinstance(packet, dict) or packet.get("error"):
                    raise ValueError("Invalid local reply")
                yield packet
                if packet.get("done") is True:
                    return
        raise Cancelled()
    finally:
        turn.sock = None
        conn.close()


def generate(api, args, timeout):
    turn = _active.get()
    if turn is None:
        result = api("chat", args, timeout)
        text = result["message"]["content"].strip()
        if not text or result.get("done") is False:
            raise ValueError("Empty or incomplete local reply")
        if _BLOCKED.search(text):
            return None, UNVERIFIED
    else:
        text = ""
        for result in _packets(turn, args, timeout):
            piece = result.get("message", {}).get("content", "")
            if not isinstance(piece, str):
                raise ValueError("Invalid model text")
            text = (text + piece).lstrip()
            if len(text) > 32000:
                raise ValueError("Answer too long")
            # Scan across token boundaries before releasing another sentence.
            if _BLOCKED.search(text):
                return None, UNVERIFIED
            for mark in _BOUNDARY.finditer(text, len(turn.sent)):
                end = mark.end()
                if not _SHORT.search(text[:end]) and text[len(turn.sent):end].strip():
                    turn.publish(text[len(turn.sent):end])
        text = text.strip()
        if not text:
            raise ValueError("No text")
    if result.get("done_reason") == "length":
        text += "\n[Answer shortened by the model limit.]"
    return text, None


async def stream(request, req, answer):
    turn = Turn()

    def worker():
        try:
            result = answer(req, turn)["answer"]
            if turn.sent:
                if not result.startswith(turn.sent):
                    # A model error after a valid sentence must be visible as an interruption.
                    turn.send(answer="\n\nThe response was interrupted. Please try again.", progressive=True, final=True)
                    return
                turn.send(answer=result[len(turn.sent):], progressive=True, final=True)
            else:
                turn.send(answer=result, final=True)
        except Cancelled:
            pass
        except Exception:
            if not turn.stop.is_set():
                logging.getLogger("uvicorn.error").exception("Local reply failed")
                turn.send(error=True, final=True)

    task = asyncio.create_task(asyncio.to_thread(worker))
    try:
        while True:
            try:
                event = await asyncio.wait_for(turn.events.get(), 0.25)
            except asyncio.TimeoutError:
                if await request.is_disconnected():
                    return
                continue
            yield json.dumps(event, ensure_ascii=False) + "\n"
            if event.get("final"):
                return
    finally:
        turn.cancel()
        if not task.done():
            task.cancel()


def ask(session, question, turn, single):
    if turn is None:
        return session.answer(question)
    if turn.stop.is_set():
        raise Cancelled()
    # Mixed replies are assembled by the existing router before release.
    token = _active.set(turn if single else None)
    try:
        result = session.answer(question)
        if turn.stop.is_set():
            raise Cancelled()
        return result
    finally:
        _active.reset(token)


def cancelled():
    turn = _active.get()
    return turn is not None and turn.stop.is_set()
