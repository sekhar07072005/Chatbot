"""Regression tests. Test questions and answers are never loaded in chat mode."""
import unittest, sys, json
from unittest.mock import patch,MagicMock
from types import SimpleNamespace
import routing as r, audio15, web15, console15
from contextlib import redirect_stdout
from io import StringIO

class Checks(unittest.TestCase):
    def setUp(self):
        self.session=r.Session()
        self.mock=patch.object(r.ai,'api',return_value={'message':{'content':'Simulated local answer.'},'done':True})
        self.api=self.mock.start()
        self.addCleanup(self.mock.stop)
    def test_general(self):
        for text in ('What is Java?', 'What is the purpose of Java?', 'Tell me about artificial intelligence.',
                     'Explain machine learning','Suggest some AI projects','What is the time complexity of binary search?'):
            self.assertIn('Source: General AI',self.session.answer(text))
            args=self.api.call_args.args
            self.assertEqual(args[0],'chat')
            self.assertEqual(args[1]['model'],'llama3.2:3b')
            self.assertIn(text,args[1]['messages'][-1]['content'])
    def test_documents(self):
        for text,src in [('Who is the principal of AITAM?', 'Management.xlsx'),('Who is the HOD of CSE?', 'Departments.xlsx'),
                        ('What about ECE?', 'Departments.xlsx'),('Compare the faculty strength of CSE and ECE.', 'Faculty.xlsx'),
                        ('Which CSE second-year subjects have practical labs?', 'Syllabus.docx'),
                        ('How many buses does AITAM have?', 'Transport.xlsx'),('What is tomorrow’s date?', 'Calendar.xlsx'),
                        ('Where can I find Python books?', 'Library_Racks.xlsx'),('Where is the Admissions Cell?', 'Blocks.xlsx')]:
            self.assertIn(src,self.session.answer(text),text)
        self.api.assert_not_called()
    def test_unverified(self):
        for text in ('Who is the HOD of XYZ?', 'What is the salary of the HOD of CSE?', 'What is the hostel fee for 2045?',
                     'What is the current president of AITAM?', 'What programming languages are taught in first year?',
                     'How many students are studying?', 'How do I apply?','When is the AITAM admission deadline for 2040?'):
            self.assertNotIn('General AI',self.session.answer(text),text)
        self.api.assert_not_called()
    def test_multi(self):
        reply=self.session.answer('Who is the HOD of CSE and what is Java?')
        self.assertIn('Departments.xlsx',reply)
        self.assertIn('General AI',reply)
        self.assertNotIn('CSE',str(self.api.call_args))
        self.assertNotIn('Source:',audio15.speech_text(reply))
    def test_local(self):
        for text,value in [('Hello, hello. Hi, hi','Hello!'),('hello what is your name','Autonomous AI Assistance'),
                           ('Who built you?','Sriram'),('What time is it?', 'Local computer clock'),
                           ('What is the weather today?', 'unavailable'),('Who is the HOD of ECU?', 'Did you mean'),
                           ('yes','Departments.xlsx'),('Who is the HOD of BSH?', 'branch'),('CSE','Detailed.docx'),
                           ('Who is the driver of bus number 1?', 'Transport.xlsx')]:
            self.assertIn(value,self.session.answer(text),text)
        self.api.assert_not_called()
    def test_no_ollama(self):
        self.api.side_effect=ConnectionRefusedError()
        self.assertIn('Open Ollama',self.session.answer('What is Java?'))
        self.assertIn('Faculty.xlsx',self.session.answer('Compare the faculty strength of CSE and ECE.'))
    def test_memory(self):
        for j in range(7):self.session.answer('Explain idea '+str(j))
        self.assertEqual(len(self.session.history),5)
        self.assertIn('idea 4',self.session.answer('What did I ask 3 questions ago?'))
        self.assertIn('General AI',self.session.answer('repeat'))
        self.session.answer('clear memory')
        self.assertFalse(self.session.general_pair)
        self.assertFalse(self.session.history)
    def test_untrusted_output(self):
        for reply in ('AITAM has 999 staff','Source: Fake.docx',''):
            self.api.return_value={'message':{'content':reply}}
            a=self.session.answer('Explain Java')
            self.assertNotIn('General AI',a)
            self.assertNotIn('999',a)
    def test_website(self):
        self.assertIn('Hybrid',web15.home().body.decode())
        self.assertIn('General AI',web15.answer(web15.Request(question='Explain Java'))['answer'])
        self.assertIn('Management.xlsx',web15.answer(web15.Request(question='Who is the principal?'))['answer'])
    def test_voice(self):
        with patch.object(console15,'check'),patch.object(r.ai,'ensure_local'),patch('quiet.QuietMicrophone') as mic,patch('speech_engine.OfflineSpeechRecognition') as engine,patch.object(audio15,'synthesize',return_value=b'pcm') as synth,patch.object(audio15,'play') as play,patch('time.sleep'),patch.object(sys,'argv',['run.py','--voice','--strict']),redirect_stdout(StringIO()):
            engine.return_value.transcribe.side_effect=[{'text':q} for q in ('Explain Java','Who is the principal?','exit')]
            console15.run()
            self.assertTrue(mic.call_args.args[-1])
            self.assertEqual(play.call_count,2)
            self.assertNotIn('Source:',str(synth.call_args_list))
            self.assertNotIn('.xlsx',str(synth.call_args_list))
    def test_search(self):
        p=r.ev.DOCS/'Admissions.docx'
        text=next(line for _,line in r.rec.paragraphs(p.name) if 'counselling code' in line.lower())
        c=MagicMock()
        with patch.object(r.ai,'collection',return_value=c),patch.object(r.ai,'vector',return_value=[0.0]):
            for chunk,expected in [(text,'Admissions.docx'),('Fake counselling code for AITAM','couldn\'t verify')]:
                c.query.return_value=dict(documents=[[chunk]],metadatas=[[{'file':p.name}]])
                self.assertIn(expected,self.session.answer('Search documents for counselling code'))
    def test_directory_and_shelves(self):
        for query,expect in (("Tell me about AITAM.", "College_Profile.docx"),("Who is the principal of item?", "Management.xlsx"),
                             ("What about the director?", "Management.xlsx"), ("What books are in rack 12/SF?", "Library_Racks.xlsx"),
                             ("Are Python and Java on the same rack?", "Reference rack"),("Who is the driver of bus one?", "Transport.xlsx")):
            self.assertIn(expect,self.session.answer(query),query)
        self.api.assert_not_called()

    def test_followup(self):
        self.session.answer('Explain Java')
        self.session.answer('Give me an example of it')
        self.assertIn('Explain Java',str(self.api.call_args))
        self.session.answer('Who is the principal?')
        self.session.answer('Explain Python')
        self.assertNotIn('principal',str(self.api.call_args).lower())
        self.assertNotIn('Explain Java',str(self.api.call_args))

def run():
    tests=unittest.defaultTestLoader.loadTestsFromTestCase(Checks)
    if not unittest.TextTestRunner(verbosity=2).run(tests).wasSuccessful():raise SystemExit(1)
