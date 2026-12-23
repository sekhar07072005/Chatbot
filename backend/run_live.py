"""Add-on for Hybrid v15. Only this CMD session uses live captions."""
import sys
import re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[1:1]=[str(ROOT/'hybrid15'),str(ROOT/'backend')]
import audio15
import console15
from listening import LiveVoice,paint
from captions import render
from routing import Session

def say(text):
    print('AITAM: ',end='',flush=True)
    render(text)

def run():
    args=sys.argv[1:]
    if '--check' in args or '--test-mic' in args or '--test' in args:
        return console15.run()
    if '--test-speaker' in args:
        return audio15.speaker_test()
    if '--demo' in args:
        return say("Live captions are on. These words should appear as you hear them. The source stays on screen.\nSource: Caption test")
    if '--tests' in args:
        import live_tests
        return live_tests.run()
    print("AITAM | Live captions | Hybrid v15",flush=True)
    console15.ai.ensure_local()
    status=console15.ai.status()
    if not status.startswith('Ready'):print(status)
    voice=None
    talking='--text' not in args
    read='--read-aloud' in args
    announce='--no-announce' not in args
    session=Session()
    if announce:
        def thinking():
            if talking or read:say("I am thinking.")
            else:print("AITAM: I am thinking.")
        session.thinking=thinking
    try:
        if announce and (talking or read):
            say("Hello, I am Autonomous AI Assistance. How can I help you?")
        while True:
            if talking:
                try:
                    if voice is None:voice=LiveVoice(strict='--strict' in args)
                    question=voice.listen()
                except Exception as exc:
                    paint('')
                    print('Microphone or recognition unavailable:',exc)
                    print('Text mode. Enter /voice to retry.')
                    talking=False
                    continue
                if question:print("You:",question,flush=True)
            else:
                question=input("You: ").strip()
            if not question:continue
            cmd=question.lower().strip().rstrip(".!?")
            if cmd in ("exit","stop","quit","stop listening","stop assistant","shutdown assistant","goodbye","/exit"):break
            if cmd in ("/voice","voice mode","switch to voice"):
                talking=True
                continue
            if cmd in ("/text","text mode","switch to text"):
                talking=False
                continue
            if cmd=="/check":
                console15.check(True)
                continue
            if re.search(r"(?i)python(?:\.exe)?\s+.*\.py|start_(?:aitam|hybrid|live)\.cmd",question):
                print("The assistant is already running.")
                continue
            question={"/clear":"clear memory","/history":"history","/repeat":"repeat"}.get(cmd,question)
            try:
                answer=session.answer(question)
                if not (talking or read):
                    print("AITAM:",answer)
                else:
                    full=cmd in ("repeat","repeat answer","repeat the answer","read more","/repeat","continue reading")
                    if '--brief' in args and not full and len(audio15.speech_text(answer).split())>65:
                        say(console15.summary(audio15.speech_text(answer)))
                        print("Full reply:",answer)
                    else:
                        say(answer)
            except Exception as exc:
                print("Could not finish this request:",exc)
    finally:
        paint('')
        if voice:voice.close()
        session.clear()
    if announce and (talking or read):say("Goodbye. Have a nice day.")
    else:print("AITAM: Goodbye!")

if __name__=='__main__':
    try:run()
    except (EOFError,KeyboardInterrupt):print("\nAITAM: Goodbye!")
