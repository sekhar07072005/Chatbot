"""Two selectable offline voices for the existing AITAM live console."""
from pathlib import Path
import re
import sys
import run_live as live
import captions
import audio15
from kokoro_speech import Speaker, VOICES, DATA

PREF = DATA / 'selected_voice.txt'


def save(name):
    try:
        PREF.write_text(name+'\n',encoding='utf8')
    except OSError:
        print('Cannot save the voice choice. It will work for this session.')


def choose(args):
    for name in VOICES:
        if '--'+name.lower() in args:
            save(name)
            return name
    try:
        current = PREF.read_text('utf8').strip()
    except (OSError,UnicodeError):
        current = ''
    if current in VOICES and '--choose' not in args:
        return current
    print('1  George  | British English\n2  Heart   | American English')
    while True:
        key = input('Choose a voice [1/2, Enter for George] > ').strip().lower()
        if key in ('1','2','george','heart',''):
            name = 'Heart' if key in ('2','heart') else 'George'
            save(name)
            return name
        print('Enter 1 or 2.')


def requested(text,current):
    q = ' '.join(re.sub(r'[^a-z/ ]',' ',text.lower()).split())
    q = q.removeprefix('please ').removesuffix(' please')
    if q in ('change voice','change the voice','switch voice','switch voices','/switch'):
        return 'Heart' if current == 'George' else 'George'
    m = re.fullmatch(r'(?:/|(?:switch|change|set|use|select)(?: (?:the |your )?voice)?(?: to)? (?:the )?)(george|heart|hart)(?: s)?(?: voice)?',q)
    if m:
        return 'George' if m[1]=='george' else 'Heart'
    return None


def enable(speaker):
    # Connect only this process to the already installed live input and display loop.
    captions.batches = lambda text: speaker.batches(text,captions.words)
    captions.prepare = speaker.prepare

    class SelectableSession(live.Session):
        def answer(self,raw):
            new = requested(raw,speaker.name)
            if new:
                speaker.select(new)
                save(new)
                return 'I have switched to the '+new+' voice.'
            return super().answer(raw)
    live.Session = SelectableSession


def main():
    args = sys.argv[1:]
    if any(flag in args for flag in ('--check','--test','--test-mic','--tests')):
        return live.run()
    demo = '--demo' in args or '--test-speaker' in args
    name = 'George' if demo else choose(args)
    print('Loading offline voice...',flush=True)
    speaker = Speaker(name,audio15.RATE)
    enable(speaker)
    if demo:
        for choice in VOICES:
            speaker.select(choice)
            live.say('Hello, this is '+choice+'. Welcome to AITAM. How can I help you?\nSource: Voice test')
        return
    print('Voice | '+name+'  •  Say “switch to Heart” or “switch to George”.',flush=True)
    return live.run()


if __name__ == '__main__':
    try:
        main()
    except (EOFError,KeyboardInterrupt):
        print('\nAITAM: Goodbye!')
