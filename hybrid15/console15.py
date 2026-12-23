"""Run from Start_Hybrid.cmd or with the project's Python."""
from layout import DATA, EXCEL, DB, BACKUP, DOCS
import re, sys, importlib.util, sqlite3
from assistant import summary, x, rec
from routing import Session
import local_model as ai
from voice_io import model_dir
from audio15 import Voice, speech_text, speak, speaker_test, outputs

def check(full=False):
    print("Data folder:",DATA)
    missing=[b for b in x.BOOKS if not (EXCEL/(b+".xlsx")).exists()]
    print("Excel:", "missing "+", ".join(missing) if missing else "all seven files present")
    print("Chroma index:", "present" if (DB/"chroma.sqlite3").is_file() else "missing")
    try: print("Whisper:",model_dir())
    except Exception as exc: print("Voice check:",exc)
    print("College: local documents | General:",ai.status())
    if full:
        if (DB/"chroma.sqlite3").is_file():
            try:
                conn=sqlite3.connect((DB/"chroma.sqlite3").as_uri()+"?mode=ro",uri=True)
                try:print("Indexed records:",conn.execute("select count(*) from embeddings").fetchone()[0])
                finally:conn.close()
            except sqlite3.Error:print("Could not read local index.")
        try:print("Semantic vectors:",len(ai.anchors()))
        except Exception:print("Semantic vectors unavailable. Check nomic-embed-text in Ollama.")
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
        for name in ("chromadb","fastapi","uvicorn","numpy","pyttsx3","pyaudio","speech_recognition","faster_whisper","docx","openpyxl"):
            print(name,"installed" if importlib.util.find_spec(name) else "missing")

def run():
    print("AITAM | Autonomous AI Assistance | Hybrid v15",flush=True)
    if "--test-mic" in sys.argv or "--test" in sys.argv:
        import voice_settings
        from quiet import test_microphone
        return test_microphone(voice_settings, "--strict" in sys.argv)
    if "--check" in sys.argv:
        check(True)
        return
    ai.ensure_local()
    check()
    print("Commands: /voice  /text  /check  /history  /clear  /repeat  exit")
    if '--test-speaker' in sys.argv:
        return speaker_test()
    session=Session()
    read_typed="--read-aloud" in sys.argv
    if "--announce" in sys.argv:
        def thinking():
            print("AITAM: I am thinking.",flush=True)
            if talking or read_typed: speak("I am thinking.",None)
        session.thinking=thinking
    voice=None
    mode="voice" if "--voice" in sys.argv else "text" if "--text" in sys.argv else input("Press Enter for voice or type T for text: ").strip().lower()
    talking=mode in ("","v","voice","1")
    try:
        if "--announce" in sys.argv and (talking or read_typed):
            speak("Hello, I am Autonomous AI Assistance. How can I help you?", None)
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
                if cmd in ("exit","stop","quit","stop listening","stop assistant","shutdown assistant","goodbye","/exit"): break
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
                if talking or read_typed:
                    try:
                        spoken=speech_text(answer)
                        full=cmd in ("repeat","repeat answer","repeat the answer","read more","/repeat","continue reading")
                        speak(spoken if full else summary(spoken),None)
                    except Exception as exc:
                        print("Speaker unavailable:",exc)
                        read_typed=False
                        talking=False
            except (EOFError,KeyboardInterrupt): break
            except Exception as exc: print("Could not finish this request:",exc)
    finally:
        if voice: voice.close()
        session.clear()
        print("\nAITAM: Goodbye!")
        if "--announce" in sys.argv and (talking or read_typed):
            try: speak("Goodbye. Have a nice day.",None)
            except Exception as exc: print("Speaker unavailable:",exc)
if __name__=="__main__":
    try: run()
    except (EOFError,KeyboardInterrupt): pass
