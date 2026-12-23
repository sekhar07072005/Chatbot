"""Run from Start_AITAM.cmd or with the project's Python."""
from layout import DATA, EXCEL, DB, BACKUP, DOCS
import re, sys, importlib.util
from assistant import Session, summary, x, rec
from voice_io import Voice, model_dir, speech_text

def check(full=False):
    print("Data folder:",DATA)
    missing=[b for b in x.BOOKS if not (EXCEL/(b+".xlsx")).exists()]
    print("Excel:", "missing "+", ".join(missing) if missing else "all seven files present")
    print("Archived Chroma index:", "present" if (DB/"chroma.sqlite3").is_file() else "missing")
    try: print("Whisper:",model_dir())
    except Exception as exc: print("Voice check:",exc)
    print("Documents only | Offline | Word and Excel")
    if full:
        for b in x.BOOKS:
            try:
                if b=="Calendar":
                    import simple_calendar as cal
                    dates,_=cal.read_calendar(cal.FILE.stat().st_mtime_ns)
                    print("Calendar dates:",sum(isinstance(key,cal.date) for key in dates))
                else: print(b,"rows:",len(x.records(b)))
            except Exception as exc: print(b,exc)
        print("Word sources:", len(list(DOCS.glob("*.docx"))))
        for f in sorted(BACKUP.glob("*.docx")):
            try: print(f.name,"backup paragraphs:",len(rec.paragraphs(f.name,f.parent)))
            except Exception as exc: print(f.name,exc)
        print("Active sources: documents/Word, documents/Excel, reference directory and Assistant.txt")
        for name in ("fastapi","uvicorn","numpy","pyttsx3","pyaudio","speech_recognition","faster_whisper","docx","openpyxl"):
            print(name,"installed" if importlib.util.find_spec(name) else "missing")

def run():
    print("AITAM | Autonomous AI Assistance | Documents v14",flush=True)
    if "--test-mic" in sys.argv or "--test" in sys.argv:
        import voice_settings
        from quiet import test_microphone
        return test_microphone(voice_settings, "--strict" in sys.argv)
    if "--check" in sys.argv:
        check(True)
        return
    check()
    print("Commands: /voice  /text  /check  /history  /clear  /repeat  exit")
    session=Session()
    voice=None
    mode="voice" if "--voice" in sys.argv else "text" if "--text" in sys.argv else input("Press Enter for voice or type T for text: ").strip().lower()
    talking=mode in ("","v","voice","1")
    try:
        while True:
            try:
                if talking:
                    try:
                        if voice is None: voice=Voice(strict="--strict" in sys.argv)
                        question=voice.listen()
                    except Exception as exc:
                        print("Voice unavailable:",exc,"\nUsing text mode. Enter /voice to retry.")
                        talking=False
                        continue
                    if question: print("You:",question)
                else:
                    question=input("\nYou: ").strip()
                if not question: continue
                cmd=question.lower().strip().rstrip(".!?")
                if cmd in ("exit","stop","quit","stop listening","goodbye","/exit"): break
                if cmd in ("/voice","voice mode","switch to voice"):
                    talking=True
                    continue
                if cmd in ("/text","text mode","switch to text"):
                    talking=False
                    continue
                if cmd=="/check":
                    check(True)
                    continue
                if cmd in ("/clear","/history","/repeat"):
                    question={"/clear":"clear memory","/history":"history","/repeat":"repeat"}[cmd]
                if re.search(r"(?i)python(?:\.exe)?\s+.*\.py|start_aitam\.cmd",question):
                    print("The assistant is already running.")
                    continue
                answer=session.answer(question)
                print("\nAITAM:",answer,flush=True)
                if talking:
                    try:
                        voice.say(answer if cmd in ("repeat","repeat answer","read more","/repeat","continue reading") else summary(speech_text(answer)))
                    except Exception as exc:
                        print("Speaker unavailable:",exc)
                        talking=False
            except (EOFError,KeyboardInterrupt): break
            except Exception as exc: print("Could not finish this request:",exc)
    finally:
        if voice: voice.close()
        session.clear()
        print("\nAITAM: Goodbye!")
if __name__=="__main__":
    try: run()
    except (EOFError,KeyboardInterrupt): pass
