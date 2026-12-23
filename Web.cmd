@echo off & goto :start
r"""
:start
setlocal
chcp 65001 >nul
cd /d "D:\AITAM" || goto :missing
if not exist "tools\environment.cmd" goto :missing
call tools\environment.cmd
if not defined AITAM_PY goto :missing
"%AITAM_PY%" -B -x "%~f0"
if errorlevel 1 (
    echo Check the message above. Stop the previous website server with Ctrl+C before starting this one.
    pause
    exit /b 1
)
exit /b 0
:missing
echo Could not locate your AITAM Python installation in D:\AITAM.
pause
exit /b 1
"""
# Website add-on. Files under frontend, backend and hybrid15 stay unchanged.
import socket
import logging
import webbrowser
import time
import base64
import json
from pathlib import Path
import re
import sys
import threading

ROOT = Path.cwd()
for path in ('frontend/index.html','hybrid15/web15.py','backend/kokoro_speech.py',
             'backend/captions.py','models/kokoro_aitam/speech.onnx',
             'models/kokoro_aitam/voices.npz'):
    if not (ROOT/path).is_file():
        sys.exit('Missing file: ' + str(ROOT/path))
sys.path[:0] = [str(ROOT/'hybrid15'), str(ROOT/'backend')]
import web15
import captions
from kokoro_speech import Speaker
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field
import uvicorn

web15.PAGE = ROOT/'frontend'/'index.html'
# Let the existing Hybrid app handle /openapi.json, chat, history and transcription.
app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1','localhost','[::1]'])
synthesis_lock = threading.Lock()
speaker = None

# This runs on a copy of the fully assembled answer, never on the visible message.
LABEL = r'(?:sources?|records consulted|department names)'
CITATIONS = re.compile(
    rf'\(\s*{LABEL}\s*:(?:[^()\r\n]|\([^()\r\n]*\))*\)'
    rf'|\[\s*{LABEL}\s*:[^\]\r\n]*\]'
    rf'|\b{LABEL}[ \t]*:[^\r\n]*', re.I)
FILE = re.compile(r'(?i)(?:[\w.-]+[\\/])*[\w.-]+\.(?:xlsx?|docx?|txt|pdf|csv|pptx?)\b')

def word_pieces(answer):
    # Keep offsets into the exact display text while masking silent citations.
    def blank(match):
        return ' ' * len(match[0])
    masked=answer.replace('**','  ').replace('`',' ')
    masked=FILE.sub(blank,CITATIONS.sub(blank,masked))
    cursor=0
    for m in re.finditer(r'\S+',masked):
        _,spoken=next(captions.text_pieces(m[0]))
        yield answer[cursor:m.end()],spoken
        cursor=m.end()
    # A trailing source is shown on completion and never synthesized.

class SpeechRequest(BaseModel):
    text: str = Field(max_length=80000)

def generate(text):
    global speaker
    try:
        with synthesis_lock:
            if speaker is None:
                speaker = Speaker('George',rate=24000)
        end=0
        for batch in speaker.batches(text,word_pieces):
            with synthesis_lock:
                pcm,times = speaker.prepare(batch)
            marks=[]
            for seconds,piece in times:
                # JavaScript String.slice uses UTF-16 offsets, including emojis.
                end += len(piece.encode('utf-16-le')) // 2
                if piece:
                    marks.append([round(float(seconds),5),end])
            if pcm:
                yield (json.dumps({'audio':base64.b64encode(pcm).decode('ascii'),
                                   'marks':marks},separators=(',',':'))+'\n').encode('ascii')
        yield b'{"done":true}\n'
    except Exception:
        web15.log.exception('George could not speak the reply')
        yield b'{"error":true}\n'

@app.post('/aitam/george')
def speak(body:SpeechRequest, request:Request):
    if request.headers.get('x-aitam-voice') != 'George':
        raise HTTPException(403,'Local website requests only')
    return StreamingResponse(generate(body.text),
        media_type='application/x-ndjson', headers={'Cache-Control':'no-store'})

PLAYER = r"""
let georgeContext = null;
const GeorgeContext = window.AudioContext || window.webkitAudioContext;
function canSpeak(){ return !!GeorgeContext; }
function unlockGeorge(){
    if (!GeorgeContext) return;
    try {
        if(!georgeContext || georgeContext.state === 'closed')
            georgeContext = new GeorgeContext();
        if(georgeContext.state !== 'running') georgeContext.resume().catch(()=>{});
    } catch (_) {}
}
for(const evt of ['pointerdown','keydown','click'])
    document.addEventListener(evt,unlockGeorge,{capture:true,passive:true});
function stopReply(){ if(audio) audio.stop(); }
function toggleSpeech(){
    voiceResponseEnabled = !voiceResponseEnabled;
    preferences();
    if(!voiceResponseEnabled) stopReply();
    else if(!canSpeak()) notify("Voice playback is unavailable in this browser.");
}
function createPlayer(req,replay=false,onFinish=null){
    stopReply();
    let text="", finished=false, ended=false, nextTime=0, frame=0;
    let cursor=0, last=0;
    const marks=[], sources=new Set(), controller=new AbortController();
    const panel=$("playback"), caption=panel.querySelector("span:not(.audio-wave)");
    const player={
        // req.text contains the original answer even if the UI streams it in pieces.
        add(){},
        done(){
            if(audio!==player || finished) return;
            finished=true;
            text=req.text;
            if(!text.trim()) return player.stop();
            if(replay) updateText(req.view,"…");
            if(caption) caption.textContent="Loading George…";
            panel.hidden=false;
            play().catch(err=>{
                if(audio!==player) return;
                console.error("George playback",err);
                player.stop();
                notify("Could not play George. Click Read aloud or check the server window.");
            });
        },
        stop(){
            if(audio!==player) return;
            audio=null;
            cancelAnimationFrame(frame);
            controller.abort();
            for(const node of sources){
                node.onended=null;
                try { node.stop(); node.disconnect(); }catch(_){}
            }
            sources.clear();
            panel.hidden=true;
            // Complete the answer and show any trailing source on stop, mute or error.
            updateText(req.view,req.text);
            if(onFinish){const commit=onFinish; onFinish=null; commit();}
        }
    };
    function tick(){
        if(audio!==player) return;
        const ctx=georgeContext;
        // Use the audio clock at the output device, including any gaps between clips.
        let now=Math.max(0,ctx.currentTime-(ctx.outputLatency||0));
        if(typeof ctx.getOutputTimestamp==="function"){
            const t=ctx.getOutputTimestamp();
            if(t.performanceTime>0 && t.contextTime>0 && ctx.state==="running")
                now=Math.min(ctx.currentTime,t.contextTime+Math.max(0,performance.now()-t.performanceTime)/1000);
        }
        let end=last;
        while(cursor<marks.length && marks[cursor][0]<=now){
            end=marks[cursor++][1];
        }
        if(end>last){
            last=end;
            const visible=text.slice(0,end);
            const view=req.view;
            if(view.row.isConnected){
                const atBottom=timeline.scrollHeight-timeline.scrollTop-timeline.clientHeight<90;
                view.row.classList.remove("pending");
                view.bubble.removeAttribute("aria-label");
                // Only the already spoken prefix and the current word exist in the DOM.
                const part=visible.match(/\S+\s*$/u);
                const start=part?part.index:visible.length;
                const word=document.createElement("span");
                word.className="george-now";
                word.textContent=visible.slice(start);
                view.bubble.replaceChildren(document.createTextNode(visible.slice(0,start)),word);
                if(atBottom) scrollToEnd(); else updateScroll();
            }
        }
        if(ended && !sources.size && now>=nextTime){
            player.stop();
            return;
        }
        frame=requestAnimationFrame(tick);
    }
    function enqueue(line,ctx){
        if(!line || audio!==player) return;
        const packet=JSON.parse(line);
        if(packet.done){ended=true;return;}
        if(packet.error) throw Error("George synthesis failed");
        const raw=atob(packet.audio);
        const buffer=ctx.createBuffer(1,raw.length/2,24000);
        const samples=buffer.getChannelData(0);
        for(let i=0,j=0;i<samples.length;i++,j+=2){
            const v=raw.charCodeAt(j) | raw.charCodeAt(j+1)<<8;
            samples[i]=(v>=32768?v-65536:v)/32768;
        }
        const source=ctx.createBufferSource();
        source.buffer=buffer;
        source.playbackRate.value=rate;
        const speed=source.playbackRate.value;
        source.connect(ctx.destination);
        source.onended=()=>{sources.delete(source);source.disconnect();};
        sources.add(source);
        const start=Math.max(nextTime,ctx.currentTime+0.055);
        for(const [seconds,end] of packet.marks) marks.push([start+seconds/speed,end]);
        source.start(start);
        nextTime=start+buffer.duration/speed;
        if(caption) caption.textContent="George speaking";
    }
    async function play(){
        unlockGeorge();
        const ctx=georgeContext;
        if(!ctx) throw Error("No browser audio context");
        if(ctx.state!=="running") await Promise.race([ctx.resume(),new Promise((_,reject)=>
            setTimeout(()=>reject(Error("Click the speaker button to enable sound")),3000))]);
        if(audio!==player) return;
        frame=requestAnimationFrame(tick);
        const result=await fetch("/aitam/george",{
            method:"POST",signal:controller.signal,cache:"no-store",
            headers:{"Content-Type":"application/json","X-AITAM-Voice":"George"},
            body:JSON.stringify({text})
        });
        if(!result.ok) throw Error("George HTTP "+result.status);
        const reader=result.body.getReader(),decoder=new TextDecoder();
        let partial="";
        while(audio===player){
            const chunk=await reader.read();
            if(chunk.done) break;
            partial+=decoder.decode(chunk.value,{stream:true});
            const lines=partial.split("\n");
            partial=lines.pop();
            for(const line of lines) enqueue(line.trim(),ctx);
        }
        if(audio===player && !ended) throw Error("Incomplete audio");
    }
    audio=player;
    return player;
}
"""

def connect_george(html):
    # Replace just the speech player in memory, preserving controls and storage.
    start = re.search(r'function\s+canSpeak\s*\(\s*\)\s*\{',html)
    end = re.search(r'function\s+correctCollegeName\s*\(',html)
    if not (start and end and start.start()<end.start() and
            'function createPlayer' in html[start.start():end.start()] and
            'id="playback"' in html):
        raise ValueError('Unrecognized frontend version. Original HTML left untouched.')
    html = html[:start.start()] + PLAYER + '\n' + html[end.start():]
    # Replace both incoming text handling and final rendering for all original UI variants.
    begin=html.index('function append(part)', html.index('async function sendMessage('))
    finish=html.index('if (filePreview) throw',begin)
    html=html[:begin]+'''function append(part) {
        if (typeof part==="string" && active===req) req.text+=part;
    }
    try {
        '''+html[finish:]
    first=html.index('if (!req.text.trim()) throw new Error("Empty reply");',begin)
    last=html.index('} catch (err)',first)
    html=html[:first]+'''if (!req.text.trim()) throw new Error("Empty reply");
        // The answer is private to this request until the last spoken word.
        let saved=false;
        function commit(){
            if(saved) return;
            saved=true;
            const answer={role:"assistant",text:req.text};
            chat.messages.push(answer);
            chat.updatedAt=Date.now();
            saveHistory();
            if(view.row.isConnected){
                const atEnd=$("jump").hidden;
                toolsFor(view.row,answer);
                if(atEnd) scrollToEnd();
            }
        }
        if(voiceResponseEnabled && canSpeak()){
            req.player=createPlayer(req,false,commit);
            req.player.done();
        }else{
            updateText(view,req.text);
            commit();
        }
    '''+html[last:]
    html=html.replace('const player = createPlayer(null);',
        'const player = createPlayer({view:{row,bubble:row.querySelector(".bubble")},text:m.text},true);')
    html=html.replace('class="voice-label">Voice replies</span>',
                       'class="voice-label">George Sync 2</span>')
    html=html.replace('</head>', '''<style>
    .george-now{color:var(--primary);background:var(--tint);border-radius:4px}
    @media(max-width:700px){#speakerButton .voice-label{display:inline;font-size:11px}}
    </style></head>''',1)
    if 'George Sync 2' not in html or 'speechSynthesis.speak(' in html:
        raise ValueError('Unexpected frontend audio player. No project files were edited.')
    return html

@app.get('/')
def homepage():
    html=web15.home().body.decode('utf-8')
    return HTMLResponse(connect_george(html),headers={'Cache-Control':'no-store'})

app.mount('/',web15.app)

def reserve_local_socket():
    for port in (8000,8015,0):
        sock=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
        try:
            if hasattr(socket,'SO_EXCLUSIVEADDRUSE'):
                sock.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
            sock.bind(('127.0.0.1',port))
            return sock
        except OSError:
            sock.close()
    raise RuntimeError('Cannot reserve a local port.')

def open_when_ready(server,url):
    for _ in range(200):
        if server.started:
            print('Opening '+url,flush=True)
            try:
                webbrowser.open_new_tab(url)
            except Exception:
                print('Open the address above manually.',flush=True)
            return
        time.sleep(.05)

def run_website():
    connect_george(web15.PAGE.read_text('utf-8-sig'))
    with reserve_local_socket() as sock:
        port=sock.getsockname()[1]
        if port!=8000:
            print('Port 8000 is busy. Leave the old tab and use the address below.')
        url='http://127.0.0.1:'+str(port)+'/'
        print('AITAM | George Sync 2',flush=True)
        print('Voice files load on the first spoken reply. Leave this window open.',flush=True)
        web15.assistant.ai.ensure_local()
        print(web15.assistant.ai.status(),flush=True)
        class WebsiteServer(uvicorn.Server):
            async def startup(self, sockets=None):
                await super().startup(sockets=sockets)
                if self.started:
                    logging.getLogger("uvicorn.error").info("Uvicorn running on %s (Press Ctrl+C to stop the server)", url)

        server=WebsiteServer(uvicorn.Config(app,host='127.0.0.1',port=port,access_log=False))
        if '--open' in sys.argv and '--no-open' not in sys.argv:
            threading.Thread(target=open_when_ready,args=(server,url),daemon=True).start()
        server.run(sockets=[sock])

if __name__ == '__main__':
    try:
        run_website()
    except KeyboardInterrupt:
        # Ctrl+C can be re-raised after Uvicorn has finished its shutdown.
        # Exit successfully so the CMD launcher's error handler stays silent.
        pass
