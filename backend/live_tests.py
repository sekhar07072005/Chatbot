"""Local checks for draft isolation, playback timing, ordering and transcript text."""
import unittest,sys,io,re,base64
from contextlib import redirect_stdout,nullcontext
from types import SimpleNamespace as Box
from unittest.mock import patch,MagicMock
from concurrent.futures import Future
import captions as c
import listening as l
import audio15

class Captions(unittest.TestCase):
    def test_audio_marks(self):
        pcm=b'\1\0'*audio15.RATE
        out=b'0,0\r\n4,5000000\r\n'+base64.b64encode(pcm)
        with patch.object(c.subprocess,"run",return_value=Box(returncode=0,stdout=out)):
            audio,cues=c.prepare(list(c.words("one two")))
            self.assertEqual(audio,pcm)
            self.assertEqual(cues,[(0.,'one'),(.5,' two')])
    def test_missing_times(self):
        with patch.object(c,'timed_audio',return_value=(b'\1\0'*22050,[])):
            _,cues=c.prepare(list(c.words("One two three")))
            self.assertTrue(0<cues[1][0]<cues[2][0]<1)
    def test_screen_and_speech(self):
        text="CSE: 50 (Source: Faculty.xlsx)\n\nECE: 46\nSource: Report.docx (table 2, row 1)\nCost ₹8.\nSource: General AI · Llama 3.2 (offline)"
        with patch.object(c,'timed_audio',return_value=(b'\1\0'*100,[])) as make:
            pcm,cues=c.prepare(list(c.words(text)))
            spoken=make.call_args.args[0]
            self.assertNotRegex(spoken,r"(?i)source|xlsx|docx|llama|table 2")
            self.assertIn("rupees",spoken)
            self.assertIn("C S E",spoken)
            self.assertEqual("".join(s for t,s in cues),text)
    def test_long_reply(self):
        text=('Many words and lines.\n'*62)+'Source: File.docx'
        with patch.object(c,'timed_audio',return_value=(b'\1\0'*80,[])),patch.object(audio15,'play') as play,redirect_stdout(io.StringIO()) as out:
            c.render(text,3)
        self.assertEqual(out.getvalue(),text+'\n')
        self.assertGreater(play.call_count,1)
        self.assertEqual(play.call_args.args[-1],3)
    def test_audio_error_keeps_text(self):
        with patch.object(c,'timed_audio',side_effect=OSError('no speaker')),redirect_stdout(io.StringIO()) as out:
            c.render('Visible reply\nSource: Example.docx')
        self.assertIn('Visible reply\nSource: Example.docx',out.getvalue())
    def test_draft_and_final_separate(self):
        voice=object.__new__(l.LiveVoice)
        voice.mic=MagicMock()
        voice.drafts=True
        voice.rec=MagicMock()
        voice.rec.transcribe.return_value={'text':'final question'}
        voice.pool=MagicMock()
        job=Future()
        voice.pool.submit.return_value=job
        def record(mic,preview):
            preview.offer(29,[b'x'])
            preview.offer(88,[b'y'])
            self.assertEqual(voice.pool.submit.call_count,1)
            job.set_result('exit')
            preview.poll()
            return 'complete recording'
        with patch.object(l,'capture',side_effect=record),patch.object(l,'paint') as paint:
            self.assertEqual(voice.listen(),'final question')
        self.assertIn('You: exit ...',str(paint.call_args_list))
        voice.rec.transcribe.assert_called_once_with('complete recording')
    def test_gate(self):
        for strict in (False,True):
            samples=iter([0]*12+[1]*104+[0]*80)
            m=Box(strict=strict,filter=Box(clean=lambda v:v),mic=nullcontext(),rate=16000,
                  read=lambda _:bytes([next(samples)]),level=lambda d:d[0],
                  start_level=.5,keep_level=.3,cfg=Box(PAUSE_THRESHOLD=1.05,LISTEN_TIMEOUT=7,PHRASE_TIME_LIMIT=22))
            observer=MagicMock()
            with patch.object(l,'pcm16k',side_effect=lambda a,b:a):
                audio=l.capture(m,observer)
            self.assertEqual(audio.count(b'\1'),104)
            self.assertTrue(observer.offer.called)
    def test_preview_decoder(self):
        seg=Box(text='Hello',avg_logprob=-.3,no_speech_prob=.15)
        model=MagicMock()
        model.transcribe.return_value=([seg],None)
        m=Box(rate=16000,filter=Box(clean=lambda x:x))
        with patch.object(l,'pcm16k',return_value=bytes(16000)):
            self.assertEqual(l.draft(m,model,[b'ab']),'Hello')
            seg.no_speech_prob=.99
            self.assertEqual(l.draft(m,model,[b'ab']),'')
    def test_only_sources(self):
        with patch.object(c,'timed_audio') as make:
            pcm,cues=c.prepare(list(c.words('Source: Faculty.xlsx')))
            self.assertFalse(pcm)
            make.assert_not_called()
            self.assertEqual(cues[0][1],'Source: Faculty.xlsx')

def run():
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Captions)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():raise SystemExit(1)
