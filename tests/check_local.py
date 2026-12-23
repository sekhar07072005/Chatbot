"""Local regression tests. Synthetic microphone data only, no network or hardware."""
import sqlite3
import sys
from pathlib import Path
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))
import assistant
import directory
import layout
import quiet
import speech_engine
import voice_io
import app


class Check(unittest.TestCase):
    def test_workbooks(self):
        for name in assistant.x.BOOKS:
            self.assertGreater((layout.EXCEL/(name+".xlsx")).stat().st_size,0)
    def test_whisper_files(self):
        self.assertTrue(voice_io.model_dir().is_dir())
    def test_index(self):
        uri=(layout.DB/"chroma.sqlite3").as_uri()+"?mode=ro"
        db=sqlite3.connect(uri,uri=True)
        try:
            self.assertEqual(db.execute("PRAGMA quick_check").fetchone()[0],"ok")
            count=db.execute("SELECT count(*) FROM embeddings").fetchone()[0]
            print("Indexed records",count)
            self.assertGreater(count,0)
        finally:
            db.close()
    def test_offices(self):
        for role in ("librarian","chief warden","academic dean","placement officer","controller of examinations"):
            self.assertIn("Management.xlsx",assistant.basic(role))
    def test_fallback(self):
        self.assertIn(directory.PROFILE.name,assistant.basic("grievance convener"))
    def test_name_correction(self):
        for s in ("item", "item college", "principal of item", "departments at item", "item placements"):
            self.assertIn("AITAM",speech_engine.format_terms(s))
        for s in ("a shopping item","remove an item from a list","library item number"):
            self.assertEqual(speech_engine.format_terms(s),s)
    def test_room_filter(self):
        rng=np.random.default_rng(343)
        room=rng.normal(0,0.009,32000).astype(np.float32)
        sample=rng.normal(0,0.009,16000).astype(np.float32)
        cleaner=quiet.RoomFilter(room)
        y=cleaner.clean(sample)
        self.assertEqual(len(y),len(sample))
        self.assertTrue(np.isfinite(y).all())
        self.assertLess(np.std(y),np.std(sample))
        tone=np.sin(np.arange(16000)*2*np.pi*440/16000).astype(np.float32)*0.15
        self.assertGreater(np.std(cleaner.clean(sample+tone)),0.8*np.std(tone))
    def test_strict_trigger(self):
        from contextlib import nullcontext
        m=object.__new__(quiet.QuietMicrophone)
        m.mic=nullcontext()
        m.cfg=SimpleNamespace(CALIBRATION_DURATION=2,PAUSE_THRESHOLD=0.8,
                              PHRASE_TIME_LIMIT=2,LISTEN_TIMEOUT=1)
        m.rate=16000
        m.read=lambda src: bytes(640)
        m.level=lambda b:0.
        with patch.object(quiet,"pcm16k",side_effect=lambda b,r:np.zeros(len(b)//2,np.float32)):
            for strict in (False,True):
                m.strict=strict
                m.level=lambda b:0.
                m.calibrate()
                levels=iter([0.009]*15+[0.]*100)
                m.level=lambda b:next(levels)
                self.assertEqual(m.record_samples() is None,strict)
    def test_decoder(self):
        engine=object.__new__(speech_engine.OfflineSpeechRecognition)
        segment=SimpleNamespace(text="item college",avg_logprob=-0.1,compression_ratio=1.,no_speech_prob=0.)
        info=SimpleNamespace(language="en",duration_after_vad=0.9)
        engine.model=SimpleNamespace(transcribe=lambda samples,**kwargs:([segment],info))
        self.assertFalse(engine.transcribe(np.zeros(16000,np.float32))["text"])
        self.assertEqual(engine.transcribe(np.ones(16000,np.float32)*0.1)["text"],"AITAM college")
    def test_session(self):
        s=assistant.Session()
        for role in ("librarian","principal","chief warden","director","placement officer","dean of academics"):
            s.answer(role)
        self.assertEqual(len(s.history),5)
        self.assertEqual(s.answer("previous question"),"dean of academics")
    def test_website(self):
        self.assertIn("Documents only",app.home().body.decode())
        self.assertIn("Management.xlsx",app.answer(app.Request(question="academic dean"))["answer"])


    def test_not_in_records(self):
        for request in ("Weather today","What is the salary of the HOD of CSE?", "CSE faculty in 2040",
                        "Who is the principal of Oxford University?", "Explain machine learning",
                        "Which team will win the World Cup?", "What is the hostel fee for 2045?"):
            self.assertIn("couldn't verify",assistant.Session().answer(request),request)
    def test_multi(self):
        s=assistant.Session()
        result=s.answer("CSE seat intake and faculty strength")
        self.assertIn("Departments.xlsx",result)
        self.assertIn("Faculty.xlsx",result)
    def test_syllabus(self):
        result=assistant.Session().answer("Compare CSE and CSM third year subjects")
        self.assertIn("Source: Syllabus.docx",result)
        self.assertNotIn("lookup_sources",result)
    def test_primary_admissions(self):
        result=assistant.Session().answer("Admission procedure and required documents")
        self.assertIn("Source: Admissions.docx",result)
        self.assertIn("Reporting documents",result)
    def test_no_network(self):
        with patch("socket.socket.connect",side_effect=AssertionError("Unexpected network connection")):
            a=assistant.Session()
            self.assertIn("College_Profile.docx",a.answer("Where is AITAM located?"))
            self.assertIn("Departments.xlsx",a.answer("Who is the HOD of CSE?"))
            self.assertIn("Departments.xlsx",a.answer("What about ECE?"))
            self.assertIn("couldn't verify",a.answer("Explain black holes"))
    def test_current_file(self):
        import tempfile
        from docx import Document
        import evidence
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"Notice.docx"
            with patch.object(evidence,"DOCS",Path(folder)):
                for value in ("Alpha","Beta revised"):
                    d=Document()
                    d.add_paragraph("Robotics symposium venue "+value)
                    d.save(p)
                    self.assertIn(value,evidence.search("robotics symposium venue"))
                p.unlink()
                self.assertEqual(evidence.search("robotics symposium venue"),evidence.UNKNOWN)

if __name__ == "__main__":
    unittest.main(verbosity=2)
