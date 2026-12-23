"""Offline speech recognition for AITAM, with selective acoustic confirmation."""

import re
import time
import numpy as np
from voice_settings import (
    WHISPER_MODEL_PATH, WHISPER_DEVICE, WHISPER_COMPUTE_TYPE,
    LANGUAGE, BEAM_SIZE, SAMPLE_RATE,
    MIN_AUDIO_DURATION, MIN_AUDIO_RMS, MIN_AUDIO_PEAK,
    VAD_THRESHOLD, MIN_SPEECH_DURATION_MS, MIN_SILENCE_DURATION_MS,
    SPEECH_PAD_MS, MIN_AVG_LOGPROB, MAX_NO_SPEECH_PROB,
    MAX_COMPRESSION_RATIO, REPETITION_PENALTY, NO_REPEAT_NGRAM_SIZE,
)


from speech_terms import correct_college_name


# Limit vocabulary assistance to clips that actually sound like campus questions.
# An unconditional college prompt can produce campus terms in unrelated questions.
_CAMPUS = re.compile(r"\b(?:AITAM|Aditya Institute|(?:our|this) college)\b", re.I)
_ACADEMIC = re.compile(
    r"\b(?:attendance|exams?|examinations?|semesters?|regulations?|syllabus|credits?)\b", re.I
)
_SEMESTER = re.compile(r"\bsemi[\s-]+stairs?\b(?=[\s-]+(?:end\s+)?exam)", re.I)
_DEGREE = re.compile(r"\bb[.\s-]*tec\b", re.I)
_BTECH = re.compile(r"\bb[.\s-]*tech\b", re.I)
_CODE = re.compile(r"\b([ae])[.\s-]*r[.\s-]*(\d{2})\b", re.I)
# Only repair this joining word between the institution name and a regulation.
_UNDER = re.compile(r"\b(AITAM)\s+condor\b[,\s]+(?=[ae][.\s-]*r[.\s-]*\d{2}\b)", re.I)
_ITEM_BEFORE_RULE = re.compile(
    r"(\b(?:at|of)\s+)item(?=\s+(?:under|condor)\b[,\s]+[ae][.\s-]*r[.\s-]*\d{2}\b)", re.I
)
_BTEC_QUALIFICATION = re.compile(
    r"\b(?:UK|British|Pearson|diploma|qualification|equivalent|equivalence|versus|vs|compare)\b", re.I
)

_NUMBER_WORDS = {
    "thirteen": 13, "sixteen": 16, "eighteen": 18, "twenty": 20,
    "twenty one": 21, "twenty two": 22, "twenty three": 23,
    "twenty four": 24, "twenty five": 25, "twenty six": 26,
}
_SPOKEN_CODE = re.compile(
    r"\b([ae])[.\s-]*r[\s-]+(twenty(?:[\s-]+(?:one|two|three|four|five|six))?"
    r"|thirteen|sixteen|eighteen)\b(?![\s-]+(?:seven|eight|nine|hundred|thousand)\b)", re.I
)


def format_terms(text):
    text = correct_college_name(text)
    text = _BTECH.sub("B.Tech", text)
    if _ACADEMIC.search(text):
        def format_spoken_code(match):
            number = _NUMBER_WORDS[re.sub(r"[\s-]+", " ", match[2].lower())]
            return match[1].upper() + "R" + str(number)
        text = _SPOKEN_CODE.sub(format_spoken_code, text)
    # Preserve the spoken letter and the two digits; ER23 can be a real identifier.
    return _CODE.sub(lambda m: m[1].upper() + "R" + m[2], text)


def campus_candidate(text):
    """Return a possible reading and only the short hints that need checking."""
    candidate, count = _ITEM_BEFORE_RULE.subn(r"\1AITAM", text)
    if not (_CAMPUS.search(candidate) and _ACADEMIC.search(candidate)):
        return text, ()
    hints = ["AITAM"] if count else []
    if _SEMESTER.search(candidate):
        candidate = _SEMESTER.sub("semester", candidate)
        hints.append("semester")
    if _DEGREE.search(candidate) and not _BTEC_QUALIFICATION.search(candidate):
        candidate = _DEGREE.sub("B.Tech", candidate)
        hints.append("B.Tech")
    if _UNDER.search(candidate):
        candidate = _UNDER.sub(r"\1 under ", candidate)
        hints.append("under")
    # A regulation hint can bias the decoder; never include a guessed number.
    if re.search(r"\b(?:under|regulations?)\s+ER\d{2}\b", candidate, re.I):
        candidate = re.sub(r"(\b(?:under|regulations?)\s+)ER(?=\d{2}\b)", r"\1AR",
                           candidate, flags=re.I)
        hints.append("AR")
    return candidate, tuple(hints)


def transcript_words(text):
    """Ignore typography while keeping words, numbers and negations distinct."""
    return re.findall(r"[a-z0-9]+", text.replace("’", "'").lower())


def is_repetitive(text):
    """Reject obvious looping phrases; not a general accuracy detector."""
    words = re.findall(r"\b[\w']+\b", text.lower())
    # The former vocabulary hint sometimes came back as a looping campus name.
    if (words[:7] == ["aitam", "aditya", "institute", "of", "technology", "and", "management"]
            and words.count("institute") >= 3
            and not {"who", "what", "where", "when", "why", "which", "how",
                     "compare", "list", "tell", "does", "can"}.intersection(words)):
        return True
    if len(words) < 6:
        return False
    for size in range(1, 5):
        for i in range(len(words) - 3 * size + 1):
            if words[i:i+size] == words[i+size:i+2*size] == words[i+2*size:i+3*size]:
                return True
    return False


class OfflineSpeechRecognition:

    def __init__(self):
        from faster_whisper import WhisperModel
        print("Loading local Whisper...")
        for filename in ("model.bin", "config.json", "tokenizer.json"):
            if not (WHISPER_MODEL_PATH / filename).is_file():
                raise FileNotFoundError(f"Missing local Whisper file: {filename}")
        self.model = WhisperModel(
            str(WHISPER_MODEL_PATH), device=WHISPER_DEVICE,
            compute_type=WHISPER_COMPUTE_TYPE, local_files_only=True
        )

    def transcribe(self, audio):
        start = time.perf_counter()
        duration = len(audio) / SAMPLE_RATE
        rms = float(np.sqrt(np.mean(audio ** 2))) if len(audio) else 0.0
        peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
        result = {
            "text": "", "language": LANGUAGE, "audio_duration": duration,
            "processing_time": 0.0, "real_time_factor": 0.0,
            "audio_rms": rms, "audio_peak": peak,
            "speech_duration": None, "status": "rejected", "reason": "",
        }

        def finish(reason="", text=""):
            elapsed = time.perf_counter() - start
            result.update(
                text=text, status="accepted" if text else "rejected",
                reason=reason, processing_time=elapsed,
                real_time_factor=elapsed / duration if duration else 0.0,
            )
            return result

        if duration < MIN_AUDIO_DURATION:
            return finish("Recording is empty or too short.")
        if rms < MIN_AUDIO_RMS or peak < MIN_AUDIO_PEAK:
            return finish("Audio signal is too quiet; check microphone level.")

        options = dict(
            language=LANGUAGE, task="transcribe", beam_size=BEAM_SIZE,
            temperature=0.0, vad_filter=True,
            vad_parameters={
                "threshold": VAD_THRESHOLD,
                "min_speech_duration_ms": MIN_SPEECH_DURATION_MS,
                "min_silence_duration_ms": MIN_SILENCE_DURATION_MS,
                "speech_pad_ms": SPEECH_PAD_MS,
            },
            condition_on_previous_text=False,
            repetition_penalty=REPETITION_PENALTY,
            no_repeat_ngram_size=NO_REPEAT_NGRAM_SIZE,
            no_speech_threshold=MAX_NO_SPEECH_PROB,
            log_prob_threshold=MIN_AVG_LOGPROB,
            compression_ratio_threshold=MAX_COMPRESSION_RATIO,
            # Bound long outputs for short audio clips.
            max_new_tokens=min(160, max(16, int(duration * 12 + 12))),
        )

        def decode(settings):
            segments, info = self.model.transcribe(audio, **settings)
            speech_duration = getattr(info, "duration_after_vad", None)
            if speech_duration is not None and speech_duration <= 0:
                return "", info, False, "Voice activity detection found no speech."
            parts = []
            needs_check = False
            for segment in segments:
                phrase = segment.text.strip()
                if not phrase:
                    continue
                if (segment.avg_logprob < MIN_AVG_LOGPROB
                        or segment.compression_ratio > MAX_COMPRESSION_RATIO
                        or (segment.no_speech_prob > MAX_NO_SPEECH_PROB
                            and segment.avg_logprob < -0.5)):
                    return "", info, False, "A segment was unreliable; repeat the full question."
                if segment.avg_logprob < -0.85:
                    needs_check = True
                parts.append(phrase)
            text = " ".join(parts)
            if not text or is_repetitive(text):
                return "", info, False, "No reliable speech recognized."
            return text, info, needs_check, ""

        raw, info, needs_check, reason = decode(options)
        result["language"] = info.language
        result["speech_duration"] = getattr(info, "duration_after_vad", None)
        if reason:
            return finish(reason)

        first = format_terms(raw)
        candidate, hints = campus_candidate(first)
        if not hints and not needs_check:
            return finish(text=first)

        # Reuse the same in-memory samples. The first decode has no vocabulary prompt.
        # A wider beam explores other readings without giving the model the question.
        retry_options = dict(options, beam_size=max(8, BEAM_SIZE + 2), patience=1.3)
        if hints:
            retry_options["hotwords"] = ", ".join(hints)
        second_raw, _, _, reason = decode(retry_options)
        if reason:
            return finish(reason)
        second = format_terms(second_raw)
        if transcript_words(candidate) == transcript_words(second):
            return finish(text=second)
        # Two matching readings can also confirm a genuine BTEC qualification or ER code.
        if (transcript_words(first) == transcript_words(second)
                and not (_SEMESTER.search(first) or _UNDER.search(first) or _ITEM_BEFORE_RULE.search(first))):
            return finish(text=first)
        return finish("Speech unclear. Please repeat the full question.")
