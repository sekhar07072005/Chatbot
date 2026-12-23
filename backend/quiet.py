"""Microphone calibration, close speech gating and in-memory noise reduction."""
from collections import deque
import numpy as np
from speech_engine import OfflineSpeechRecognition

def pcm16k(raw, rate):
    import speech_recognition as sr
    b = sr.AudioData(raw, rate, 2).get_raw_data(convert_rate=16000, convert_width=2)
    return np.frombuffer(b, dtype="<i2").astype(np.float32) / 32768.0


class RoomFilter:
    """Reduce stationary room noise with a smoothed spectral gain and overlap-add."""
    size, hop = 512, 256

    def __init__(self, room):
        self.window = np.sqrt(np.hanning(self.size + 1)[:-1]).astype(np.float32)
        spectrum = self.analysis(room)
        # Ignore edge padding and reject short sounds during calibration.
        power = np.abs(spectrum[1:-1]) ** 2
        base = np.median(power, axis=0)
        self.noise = np.maximum(base, np.minimum(power.mean(axis=0), 1.6 * base))
        freq = np.fft.rfftfreq(self.size, 1 / 16000)
        self.lowcut = np.clip((freq - 32) / 70, 0.02, 1)
        self.room_rms = float(np.median(np.sqrt(np.mean(
            np.asarray(room[:len(room)//320*320]).reshape(-1, 320)**2, axis=1))))

    def analysis(self, x):
        block = np.pad(x, (self.hop, self.hop + (-len(x)) % self.hop))
        frames = np.lib.stride_tricks.sliding_window_view(block, self.size)[::self.hop]
        return np.fft.rfft(frames * self.window, axis=1)

    def clean(self, x):
        if len(x) == 0:
            return np.empty(0, dtype=np.float32)
        # Leave an already quiet input alone.
        if self.room_rms < 0.00018:
            return np.ascontiguousarray(x, dtype=np.float32)
        z = self.analysis(x)
        p = np.abs(z) ** 2
        # Smooth the power estimate to avoid isolated ringing frequencies.
        edge = np.pad(p, ((1,1),(0,0)), mode="edge")
        smoothed = (edge[:-2] + 2 * p + edge[2:]) / 4
        n = self.noise[None, :]
        gain = np.clip(1.0 - 1.22 * n / (smoothed + 1e-12), 0.14, 1.0)
        edge = np.pad(gain, ((0,0),(1,1)), mode="edge")
        gain = (edge[:, :-2] + 4 * gain + edge[:, 2:]) / 6
        # Preserve the original phase. The squared windows sum to one.
        frames = np.fft.irfft(z * gain * self.lowcut, n=self.size, axis=1) * self.window
        y = np.zeros((len(frames) + 1) * self.hop, dtype=np.float32)
        y[:-self.hop] += frames[:, :self.hop].reshape(-1)
        y[self.hop:] += frames[:, self.hop:].reshape(-1)
        return np.clip(y[self.hop:self.hop+len(x)], -1, 1)


class QuietMicrophone:
    """Look for sustained close speech in the voice band before passing audio to Whisper."""
    def __init__(self, config, strict=False):
        import speech_recognition as sr
        self.cfg = config
        if config.SAMPLE_RATE != 16000:
            raise ValueError("The AITAM recognizer requires 16 kHz input.")
        self.mic = sr.Microphone(device_index=config.MICROPHONE_INDEX, chunk_size=config.CHUNK_SIZE)
        self.strict = strict
        self.rate = self.mic.SAMPLE_RATE
        self.block = round(self.rate * 0.02)
        self.window = np.hanning(self.block).astype(np.float32)
        freqs = np.fft.rfftfreq(self.block, 1 / self.rate)
        self.band = (freqs >= 150) & (freqs <= 4400)
        self.scale = 2.0 / (self.block * float(np.sum(self.window**2)))
        self.filter = None
        self.room_rms = 0.0

    def read(self, src):
        if src.stream is None:
            raise RuntimeError("Cannot open the selected microphone. Check the Windows input device.")
        data = src.stream.read(self.block)
        if len(data) != self.block * 2:
            raise RuntimeError("No complete block arrived from the microphone.")
        return data

    def level(self, raw):
        block = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        spectrum = np.fft.rfft((block - block.mean()) * self.window)
        return float(np.sqrt(self.scale * np.sum(np.abs(spectrum[self.band])**2)))

    def calibrate(self):
        with self.mic as src:
            # Allow the Windows input stream to settle for about 0.2 seconds.
            for _ in range(10):
                self.read(src)
            count = max(75, round(self.cfg.CALIBRATION_DURATION * 50))
            samples = [self.read(src) for _ in range(count)]
        levels = np.array([self.level(s) for s in samples])
        typical = float(np.median(levels))
        # Robust to a few taps or a cough while learning the room.
        upper = float(np.quantile(levels, .75))
        floor = max(typical, min(upper, 1.4 * typical))
        self.start_level = max(0.013 if self.strict else 0.006,
                               floor * (3.1 if self.strict else 2.05))
        self.keep_level = max(self.start_level * .52, floor * 1.45)
        room = pcm16k(b"".join(samples), self.rate)
        self.filter = RoomFilter(room)
        self.room_rms = self.filter.room_rms

    def record_samples(self):
        if self.filter is None:
            self.calibrate()
        lead = deque(maxlen=40)  # up to 800 ms of context before the trigger
        hot = deque(maxlen=10)
        follow = deque(maxlen=4)
        frames = None
        last_active = 0
        pause = max(20, int(round(self.cfg.PAUSE_THRESHOLD * 50)))
        max_idle = int((self.cfg.LISTEN_TIMEOUT or 15) * 50)
        max_speech = int((self.cfg.PHRASE_TIME_LIMIT or 30) * 50)
        with self.mic as src:
            for i in range(max_idle + max_speech):
                data = self.read(src)
                level = self.level(data)
                if frames is None:
                    lead.append(data)
                    hot.append(level >= self.start_level)
                    if sum(hot) >= (6 if self.strict else 4):
                        frames = list(lead)
                        last_active = len(frames)
                        onset = i
                    elif i + 1 >= max_idle:
                        return None
                    continue
                frames.append(data)
                follow.append(level >= self.keep_level)
                if sum(follow) >= 2:
                    last_active = len(frames)
                if len(frames) - last_active >= pause or i - onset >= max_speech:
                    break
        if frames is None:
            return None
        # Retain soft endings. Existing Silero speech detection runs on this result.
        clean = self.filter.clean(pcm16k(b"".join(frames[:last_active + 26]), self.rate))
        return clean


def test_microphone(config, strict):
    """Play the same six seconds before and after filtering, entirely in memory."""
    import winsound
    import speech_recognition as sr
    mic = QuietMicrophone(config, strict)
    model = OfflineSpeechRecognition()
    print("Stay quiet for two seconds. Leave the fan running as usual.", flush=True)
    mic.calibrate()
    with mic.mic as src:
        idx = src.device_index
        device = (src.audio.get_default_input_device_info() if idx is None
                  else src.audio.get_device_info_by_index(idx))
        print("Microphone:", device["name"], flush=True)
        print("Speak one question now. Leave a little silence at the end.", flush=True)
        blocks = [mic.read(src) for _ in range(300)]
    raw = pcm16k(b"".join(blocks), mic.rate)
    clean = mic.filter.clean(raw)
    for label, samples in (("Original", raw), ("Noise reduced", clean)):
        print(label, flush=True)
        pcm = np.rint(np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
        wav = sr.AudioData(pcm, 16000, 2).get_wav_data()
        try:
            winsound.PlaySound(wav, winsound.SND_MEMORY)
        except RuntimeError:
            print("Playback unavailable. Check the Windows output device.")
            break
    levels = np.asarray([mic.level(b) for b in blocks])
    hits = np.convolve((levels >= mic.start_level).astype(int), np.ones(10), "valid")
    if hits.max() < (6 if strict else 4):
        print("Below the listening threshold. Try moving closer or using normal mode.")
    if np.mean(np.abs(raw) >= .999) > .001:
        print("Possible clipping. Try lowering the input volume.")
    result = model.transcribe(clean)
    text = result.get("text", "")
    if text:
        print("Recognized:", text)
    else:
        print("Recognition declined:",result.get("reason"))
    return 0
