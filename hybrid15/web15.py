"""Local web interface for the same hybrid engine as start.py."""
import copy
import reply_flow
import web_playback
import logging
import secrets
from collections import OrderedDict
from threading import Lock
from time import monotonic

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from layout import ROOT, DATA
import routing as assistant
import simple_calendar
from fastapi import Request as WebRequest
from starlette.concurrency import run_in_threadpool

PAGE = ROOT / "hybrid15" / "index.html"
app = FastAPI(title="AITAM AI - Hybrid", version="15")
log = logging.getLogger("uvicorn.error")
NO_CACHE = {"Cache-Control": "no-store"}
sessions = OrderedDict()
engine_lock = Lock()


class Request(BaseModel):
    question: str = Field(min_length=1, max_length=5000)
    chat_id: str = Field(default="", max_length=160)


@app.get("/", response_class=HTMLResponse)
def home():
    if not PAGE.is_file():
        raise HTTPException(404, "Missing hybrid15/index.html")
    # The page prefix separates chats in different browser tabs.
    page = PAGE.read_text(encoding="utf-8-sig").replace("__AITAM_PAGE_ID__", secrets.token_hex(16))
    # Whisper already passes the transcript through the shared Python rules.
    # Keep the function declaration for the George player, skip the second spelling pass.
    page = page.replace('correctCollegeName(result.text||"")', '(result.text||"")')
    return HTMLResponse(web_playback.install(page), headers=NO_CACHE)


def answer(req, turn=None):
    question = req.question.strip()
    if not question:
        raise HTTPException(422, "Enter a question.")
    # v13's calendar keeps two module-level fields. Swap them along with each
    # conversation and serialize access. Clients without IDs get independent calls.
    with engine_lock:
        now = monotonic()
        while sessions and now - next(iter(sessions.values()))[0] > 1800:
            sessions.popitem(last=False)
        previous = sessions.get(req.chat_id)
        if previous:
            _, saved, month, until = previous
            session = copy.deepcopy(saved)
        else:
            session, month, until = assistant.Session(), "", 0
        simple_calendar.pending_month, simple_calendar.repeat_until = month, until
        try:
            single = len(assistant.base.split_requests(assistant.base.college_queries.separate_numbered(question))) == 1
            result = reply_flow.ask(session, question, turn, single)
            if not result:
                raise RuntimeError("The offline engine returned no answer.")
            if req.chat_id:
                sessions[req.chat_id] = (monotonic(), session, simple_calendar.pending_month,
                                         simple_calendar.repeat_until)
                sessions.move_to_end(req.chat_id)
                if len(sessions) > 32:
                    sessions.popitem(last=False)
            return {"answer": result}
        except reply_flow.Cancelled:
            raise
        except Exception as exc:
            log.exception("Documents could not answer the request.")
            raise HTTPException(503, "Check the local server window and local data.") from exc
        finally:
            simple_calendar.pending_month, simple_calendar.repeat_until = "", 0


@app.post("/chat")
def chat(req: Request):
    return JSONResponse(answer(req), headers=NO_CACHE)


@app.post("/chat/stream")
def chat_stream(req: Request, request: WebRequest):
    if not req.question.strip():
        raise HTTPException(422, "Enter a question.")
    return StreamingResponse(reply_flow.stream(request, req, answer),
                             media_type="application/x-ndjson", headers=NO_CACHE)


voice_lock = Lock()
decoder = None

def decode(data):
    global decoder
    import numpy as np
    from speech_engine import OfflineSpeechRecognition
    with voice_lock:
        if decoder is None:
            decoder=OfflineSpeechRecognition()
        audio=np.frombuffer(data,dtype="<i2").astype(np.float32)/32768.0
        return decoder.transcribe(audio)["text"]


@app.post("/transcribe")
async def transcribe(request: WebRequest):
    if request.headers.get("content-type")!="application/octet-stream":
        raise HTTPException(415,"Expected 16 kHz mono PCM.")
    data=bytearray()
    async for block in request.stream():
        if len(data)+len(block)>16000*2*24:
            raise HTTPException(413,"Audio too long.")
        data.extend(block)
    if not data or len(data)%2:
        raise HTTPException(400,"Invalid audio.")
    try:
        text=await run_in_threadpool(decode,data)
    except Exception as exc:
        raise HTTPException(503,"Check local Whisper and voice dependencies.") from exc
    return JSONResponse({"text":text},headers=NO_CACHE)


@app.get("/hybrid/status")
def model_status():
    return JSONResponse({"model": assistant.ai.status()},headers=NO_CACHE)

def run():
    assistant.ai.ensure_local()
    print(assistant.ai.status())
    print("AITAM | Hybrid | http://127.0.0.1:8000")
    print("Data folder:", DATA)
    uvicorn.run(app, host="127.0.0.1", port=8000, access_log=False)
