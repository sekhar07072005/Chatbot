"""Speak in memory, using Windows speech progress positions where available."""
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path
from bisect import bisect_right
import base64
import os
import re
import sys
import subprocess
import time
import audio15

# Subscribe without a PowerShell callback. SpeakProgress runs on a worker
# thread. The PowerShell event queue holds timestamps until synthesis ends.
SYNTH=audio15.SYNTH.replace('$synth.Speak($text)',r'''
    $watching=$false
    try {
        $null=Register-ObjectEvent -InputObject $synth -EventName SpeakProgress -SourceIdentifier AITAMWord
        $watching=$true
    } catch {}
    $synth.Speak($text)
    if ($watching) {
        try {
            foreach ($event in @(Get-Event -SourceIdentifier AITAMWord -ErrorAction SilentlyContinue)) {
                $a=$event.SourceEventArgs
                [Console]::Out.WriteLine(('{0},{1}' -f $a.CharacterPosition, $a.AudioPosition.Ticks))
            }
        } catch {}
        Unregister-Event -SourceIdentifier AITAMWord -ErrorAction SilentlyContinue
    }
''')

def timed_audio(spoken):
    shell=Path(os.environ.get("SystemRoot",r"C:\Windows"))/'System32/WindowsPowerShell/v1.0/powershell.exe'
    try:
        response=subprocess.run([str(shell),'-NoLogo','-NoProfile','-NonInteractive','-Command',SYNTH],
                input=base64.b64encode(spoken.encode('utf8')),capture_output=True,timeout=60)
        if response.returncode:
            raise ValueError("Timing unavailable")
        lines=response.stdout.strip().splitlines()
        pcm=base64.b64decode(lines[-1],validate=True)
        if len(pcm)<100 or len(pcm)%2 or not any(pcm):
            raise ValueError("Empty audio")
    except (ValueError,IndexError,OSError):
        return audio15.synthesize(spoken),[]
    points=[]
    for line in lines[:-1]:
        if re.fullmatch(rb'\d+,\d+',line):
            pos,ticks=map(int,line.split(b','))
            points.append((pos,ticks/10000000))
    return pcm,points

# A display piece can retain punctuation, indentation and silent source labels.
# Character positions from System.Speech are in UTF-16 code units.
SOURCE=re.compile(r'(?im)^[ \t]*(?:sources?|records consulted|department names)[ \t]*:[^\r\n]*|'
                  r'\((?:sources?|records consulted):[^()\r\n]*(?:\([^()\r\n]*\)[^()\r\n]*)*\)|'
                  r'\b(?:sources?|records consulted):[^\r\n]*')
def words(answer):
    pos=0
    for m in SOURCE.finditer(answer):
        yield from text_pieces(answer[pos:m.start()])
        yield m.group(), ''
        pos=m.end()
    yield from text_pieces(answer[pos:])

def text_pieces(text):
    for m in re.finditer(r'\s*\S+|\s+$',text):
        raw=m.group()
        spoken=audio15.speech_text(raw)
        spoken=re.sub(r'\b(CSE|ECE|EEE|CSM|CSD|HOD|DBMS|BSH)\b',lambda v:' '.join(v[0]),spoken)
        spoken=spoken.replace('₹',' rupees ').replace('|',', ').strip()
        if spoken in ('*','**','-','•','#','##'):spoken=''
        yield raw,spoken

def batches(answer):
    # Small sections bound memory consumption and keep the first reply quick.
    batch=[]
    size=0
    for raw,word in words(answer):
        if size>=95 or (size>=48 and ('\n' in raw or batch[-1][0].endswith(('.','?','!')))):
            yield batch
            batch=[]
            size=0
        batch.append((raw,word))
        size+=bool(word)
    if batch:yield batch

def prepare(batch):
    spoken=''
    positions=[]
    for raw,word in batch:
        if word:
            if spoken:spoken+='\n' if '\n' in raw else ' '
            pos=len(spoken.encode('utf-16-le'))//2
            positions.append((pos,word,raw))
            spoken+=word
        else:
            if positions:
                p,w,s=positions[-1]
                positions[-1]=(p,w,s+raw)
            else:
                positions.append((-1,'',raw))
    if not spoken:return b'',[(0,''.join(a for a,b in batch))]
    pcm,marks=timed_audio(spoken)
    duration=len(pcm)/(2*audio15.RATE)
    starts=[t[0] for t in positions]
    direct={}
    for pos,sec in marks:
        i=bisect_right(starts,pos)-1
        if 0<=i<len(starts) and 0<=sec<duration and pos<starts[i]+len(positions[i][1].encode('utf-16-le'))//2:
            direct.setdefault(i,sec)
    # A voice may supply sparse or no word timings. Interpolate only within
    # the measured duration of the audio, retaining all original display text.
    weights=[0]
    for _,word,_ in positions:
        weights.append(weights[-1]+(max(2,len(word))**.6 if word else 0))
    anchors=[(0,0.)]
    for i,sec in sorted(direct.items()):
        if i and sec>anchors[-1][1] and sec<duration:
            anchors.append((i,sec))
    anchors.append((len(positions),duration))
    cues=[]
    for (i,a),(j,b) in zip(anchors,anchors[1:]):
        for k in range(i,j):
            fraction=(weights[k]-weights[i])/max(1,weights[j]-weights[i])
            cues.append((a+(b-a)*fraction,positions[k][2]))
    return pcm,cues

def render(answer,device=None):
    if device is None:device=audio15.output_number()
    sent=0
    def show(piece):
        nonlocal sent
        print(piece,end='',flush=True)
        sent+=len(piece)
    try:
        with ThreadPoolExecutor(max_workers=2,thread_name_prefix='speech') as pool:
            parts=iter(batches(answer))
            first=next(parts,None)
            job=pool.submit(prepare,first) if first else None
            while job:
                pcm,cues=job.result()
                nxt=next(parts,None)
                job=pool.submit(prepare,nxt) if nxt else None
                if not pcm:
                    for _,piece in cues: show(piece)
                    continue
                started=time.monotonic()
                playing=pool.submit(audio15.play,pcm,device)
                for sec,piece in cues:
                    remaining=started+sec-time.monotonic()
                    if remaining>0 and not playing.done():
                        wait([playing],timeout=remaining)
                    show(piece)
                playing.result()
    except Exception as e:
        show(answer[sent:])
        print('\nSpeaker unavailable:',e)
        return
    finally:
        print(flush=True)
    time.sleep(.22)
