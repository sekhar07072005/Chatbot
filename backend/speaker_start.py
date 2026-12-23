"""Optional offline Windows speaker for AITAM Documents v14. No disk audio."""
import argparse
import array
import base64
import io
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import wave


# The script is constant. Only base64-encoded plain text is passed on stdin.
SYNTH = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$text = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd()))
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$stream = New-Object System.IO.MemoryStream
try {
    $synth.Volume = 100
    $synth.Rate = 0
    $format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(
        22050, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
        [System.Speech.AudioFormat.AudioChannel]::Mono)
    $synth.SetOutputToAudioStream($stream, $format)
    $synth.Speak($text)
    $synth.SetOutputToNull()
    [Console]::Out.Write([Convert]::ToBase64String($stream.ToArray()))
} finally {
    $synth.Dispose()
    $stream.Dispose()
}
"""
RATE = 22050


def synthesize(text):
    shell = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    result = subprocess.run(
        [str(shell), '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', SYNTH],
        input=base64.b64encode(text.encode('utf-8')), capture_output=True, timeout=60)
    if result.returncode:
        raise RuntimeError("Windows speech synthesis failed. " +
                           result.stderr.decode('utf-8', 'replace').strip()[:650])
    pcm = base64.b64decode(result.stdout.strip(), validate=True)
    if len(pcm) < 100 or len(pcm) % 2 or not any(pcm):
        raise RuntimeError("Windows returned empty or silent speech. Check installed Windows speech voices.")
    return pcm


def tone():
    n = RATE // 2
    return array.array('h', (int(3700 * min(1, i/300, (n-i)/300) *
                                 math.sin(2*math.pi*520*i/RATE)) for i in range(n))).tobytes()


def wav_bytes(pcm):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as audio:
        audio.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
        audio.writeframes(pcm)
    return buf.getvalue()


def outputs():
    import pyaudio
    pa = pyaudio.PyAudio()
    try:
        # MME supports sample rate conversion for ordinary Windows speakers.
        mme = pa.get_host_api_info_by_type(pyaudio.paMME)['index']
        return {i: d['name'] for i in range(pa.get_device_count())
                if (d := pa.get_device_info_by_index(i))['maxOutputChannels'] > 0
                and d['hostApi'] == mme}
    finally:
        pa.terminate()


def play(pcm, device):
    if device is None:
        import winsound
        winsound.PlaySound(wav_bytes(pcm), winsound.SND_MEMORY | winsound.SND_NODEFAULT)
        return
    import pyaudio
    pa = pyaudio.PyAudio()
    try:
        stream = pa.open(format=pyaudio.paInt16, channels=1, rate=RATE,
                         output=True, output_device_index=device)
        try:
            stream.write(pcm)
            stream.stop_stream()
        finally:
            stream.close()
    finally:
        pa.terminate()


def speech_text(text):
    """Keep source labels on screen and out of spoken replies."""
    text = re.sub(r"(?im)^[ \t]*(?:sources?|records consulted|department names)[ \t]*:[^\r\n]*", "", text)
    text = re.sub(r"(?i)\((?:sources?|records consulted):[^()\r\n]*(?:\([^()\r\n]*\)[^()\r\n]*)*\)", "", text)
    text = re.sub(r"(?i)\b(?:sources?|records consulted):[ \t]*[^\r\n]*", "", text)
    text = re.sub(r"(?i)(?:[\w.-]+[\\/])*[\w.-]+\.(?:xlsx?|docx?|txt|pdf|csv)\b", "the saved records", text)
    return re.sub(r"[ \t]+\n","\n",text).strip()


def speak(text, device):
    spoken = speech_text(text)
    if not spoken:
        return
    spoken = re.sub(r"\b(CSE|ECE|EEE|CSM|CSD|HOD|DBMS|BSH)\b",
                    lambda m: " ".join(m[1]), spoken)
    spoken = spoken.replace("₹", " rupees ").replace("|", ", ")
    play(synthesize(spoken), device)
    time.sleep(.25)


def launch(device):
    import start
    import voice_settings
    from quiet import QuietMicrophone
    from speech_engine import OfflineSpeechRecognition

    class WindowsVoice(start.Voice):
        """Reuse v14 listening and recognition without starting pyttsx3."""
        def __init__(self, strict=False):
            self.mic = QuietMicrophone(voice_settings, strict)
            self.rec = OfflineSpeechRecognition()
            print("Calibrating microphone. Stay quiet for two seconds.", flush=True)
            self.mic.calibrate()

        def say(self, text):
            speak(text, device)

        def close(self):
            # Microphone and speaker streams are scoped to each turn.
            pass

    original_voice, original_summary = start.Voice, start.summary
    start.Voice = WindowsVoice
    start.summary = lambda text: original_summary(speech_text(text))
    try:
        start.run()
    finally:
        start.Voice, start.summary = original_voice, original_summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--test-speaker', action='store_true')
    parser.add_argument('--output', type=int, metavar='N', help='output number from the speaker test')
    parser.add_argument('--strict', action='store_true', help='stricter microphone trigger')
    parser.add_argument('--voice', action='store_true', help='start voice mode (default)')
    args = parser.parse_args()
    if args.test_speaker or args.output is not None:
        try:
            devices = outputs()
        except Exception as exc:
            if args.output is not None:
                raise
            print("Cannot list alternate outputs:", exc)
            devices = {}
        for index, name in devices.items():
            print(f"  {index}  {name}")
        if args.output is not None and args.output not in devices:
            parser.error('Choose an output number from the list above.')
    print("Playing through", "Windows default output" if args.output is None else devices[args.output], flush=True)
    if args.test_speaker:
        print("1. Listen for a short tone.", flush=True)
        play(tone(), args.output)
        print("2. Listen for two spoken messages.", flush=True)
        speak("This is the first speaker test.", args.output)
        speak("This is the second speaker test.", args.output)
        print("If you heard both, start with Start_Speaker.cmd --strict" +
              ('' if args.output is None else f' --output {args.output}'))
        print("If silent, check Windows Volume mixer or retry with --test-speaker --output N.")
        return
    if '--voice' not in sys.argv:
        sys.argv.append('--voice')
    launch(args.output)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as error:
        print("Speaker launcher error:", error)
        sys.exit(1)
