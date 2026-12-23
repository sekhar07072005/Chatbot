"""Half-duplex microphone and Windows speech. All audio is processed in RAM."""
import re
import time
from layout import WHISPER


def model_dir():
    for filename in ("model.bin", "tokenizer.json", "vocabulary.txt", "config.json"):
        if not (WHISPER / filename).is_file():
            raise FileNotFoundError(f"Missing Whisper file: {WHISPER / filename}")
    return WHISPER


def speech_text(text):
    """Keep source labels on screen and out of spoken replies."""
    text = re.sub(r"(?im)^[ \t]*(?:sources?|records consulted|department names)[ \t]*:[^\r\n]*", "", text)
    text = re.sub(r"(?i)\((?:sources?|records consulted):[^()\r\n]*(?:\([^()\r\n]*\)[^()\r\n]*)*\)", "", text)
    text = re.sub(r"(?i)\b(?:sources?|records consulted):[ \t]*[^\r\n]*", "", text)
    text = re.sub(r"(?i)(?:[\w.-]+[\\/])*[\w.-]+\.(?:xlsx?|docx?|txt|pdf|csv)\b", "the saved records", text)
    return re.sub(r"[ \t]+\n","\n",text).strip()


class Voice:
    def __init__(self, strict=False):
        import pyttsx3
        import voice_settings
        from quiet import QuietMicrophone
        from speech_engine import OfflineSpeechRecognition
        self.mic = QuietMicrophone(voice_settings, strict)
        self.rec = OfflineSpeechRecognition()
        print("Calibrating microphone. Stay quiet for two seconds.",flush=True)
        self.mic.calibrate()
        self.speaker = pyttsx3.init()
        self.speaker.setProperty("rate",175)

    def listen(self):
        print("Listening... Speak now.",flush=True)
        audio = self.mic.record_samples()
        if audio is None:
            print("No speech detected.")
            return ""
        print("Recognizing speech...",flush=True)
        result = self.rec.transcribe(audio)
        if not result["text"]:
            print("No clear speech detected.")
        return result["text"]

    def say(self,text):
        spoken=speech_text(text)
        if not spoken: return
        spoken=re.sub(r"\b(CSE|ECE|EEE|CSM|CSD|HOD|DBMS|BSH)\b",lambda m:" ".join(m[1]),spoken)
        self.speaker.say(spoken.replace("₹"," rupees ").replace("|",", "))
        self.speaker.runAndWait()
        time.sleep(.25)
    def close(self):
        self.speaker.stop()
