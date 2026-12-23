"""Windows CMD live draft line. The final decoding path stays on v15."""
import sys
import shutil
import re
from concurrent.futures import ThreadPoolExecutor
from collections import deque
from quiet import pcm16k
from speech_engine import format_terms, is_repetitive
import audio15

def paint(value):
    if not sys.stdout.isatty():
        return
    width=max(10,shutil.get_terminal_size((80,24)).columns-2)
    value=' '.join(value.split())
    if len(value)>width:
        value='You: ... '+value[-(width-9):]
    print('\r'+value.ljust(width)+'\r',end='',flush=True)

def draft(mic,model,frames):
    x=mic.filter.clean(pcm16k(b''.join(frames),mic.rate))
    segments,_=model.transcribe(x,language='en',task='transcribe',beam_size=1,
        temperature=0.0,condition_on_previous_text=False,without_timestamps=True,
        vad_filter=False,max_new_tokens=min(136,16+int(len(x)/1600)))
    raw=' '.join(s.text.strip() for s in segments
                 if s.avg_logprob>=-1.1 and s.no_speech_prob<=.62).strip()
    return format_terms(raw) if raw and not is_repetitive(raw) else ''

class Preview:
    """At most one decode in progress. Never build up work during a long turn."""
    def __init__(self,voice):
        self.voice=voice
        self.job=None
        self.next_frame=0
        self.last=''
    def offer(self,i,frames):
        if self.voice.drafts and self.job is None and i>=self.next_frame:
            self.next_frame=i+27
            self.job=self.voice.pool.submit(draft,self.voice.mic,self.voice.rec.model,tuple(frames))
    def poll(self,finish=False):
        if self.job is None or (not finish and not self.job.done()):
            return
        try:
            value=self.job.result()
            if value and value!=self.last:
                self.last=value
                paint("You: "+value+" ...")
        except Exception as exc:
            self.voice.drafts=False
            paint('')
            print('Preview unavailable ('+type(exc).__name__+'). Final transcription is still active.')
        finally:
            self.job=None

class LiveVoice(audio15.Voice):
    def __init__(self,strict=False):
        super().__init__(strict=strict)
        self.drafts=True
        self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='draft')
    def listen(self):
        paint("Listening... Speak now.")
        while True:
            preview=Preview(self)
            try:
                audio=capture(self.mic,preview)
            finally:
                # Do not run Whisper twice simultaneously or reuse an old draft.
                preview.poll(finish=True)
            if audio is None:
                continue
            if not preview.last:
                paint('Recognizing speech...')
            result=self.rec.transcribe(audio)['text']
            paint('')
            if not result:
                print("No clear speech detected. Please repeat.")
            return result
    def close(self):
        self.pool.shutdown(wait=True,cancel_futures=True)
        super().close()

# v14's calibrated microphone gate, with a nonblocking preview added.

def capture(self, preview):
    if self.filter is None:
        self.calibrate()
    lead = deque(maxlen=40)  # up to 800 ms of context before the trigger
    hot = deque(maxlen=10)
    follow = deque(maxlen=4)
    frames = None
    last_active = 0
    pause = max(20, int(round(self.cfg.PAUSE_THRESHOLD * 50)))
    max_idle = int((self.cfg.LISTEN_TIMEOUT or 15) * 50)
    max_speech = int((self.cfg.PHRASE_TIME_LIMIT or 30) * 50)
    with self.mic as src:
        for i in range(max_idle + max_speech):
            data = self.read(src)
            level = self.level(data)
            if frames is None:
                lead.append(data)
                hot.append(level >= self.start_level)
                if sum(hot) >= (6 if self.strict else 4):
                    frames = list(lead)
                    last_active = len(frames)
                    onset = i
                elif i + 1 >= max_idle:
                    return None
                continue
            frames.append(data)
            follow.append(level >= self.keep_level)
            if sum(follow) >= 2:
                last_active = len(frames)
            # Keep the capture thread free of resampling and inference.
            preview.poll()
            if i - onset >= 29 and len(frames) - last_active < 12:
                preview.offer(i, frames)
            if len(frames) - last_active >= pause or i - onset >= max_speech:
                break
    if frames is None:
        return None
    # Retain soft endings. Existing Silero speech detection runs on this result.
    clean = self.filter.clean(pcm16k(b"".join(frames[:last_active + 26]), self.rate))
    return clean


