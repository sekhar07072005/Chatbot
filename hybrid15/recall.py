"""Remember the last five spoken requests in one AITAM assistant conversation."""
from collections import deque
import re

_LIMIT = 5
_NUMBER_WORDS = (
    ("one", "first"), ("two", "second"), ("three", "third"), ("four", "fourth"),
    ("five", "fifth"), ("six", "sixth"), ("seven", "seventh"), ("eight", "eighth"),
    ("nine", "ninth"), ("ten", "tenth"),
)
_DIGITS = {word: str(i) for i, pair in enumerate(_NUMBER_WORDS, 1) for word in pair}
_RECENT = r"(?:previous|last|past|most recent)"
_SINGULAR = re.compile(
    rf"(?:{_RECENT}(?: (?P<after>[0-9]+))?|(?P<before>[0-9]+) (?:to )?{_RECENT}) question"
    r"(?: (?:that )?i asked)?"
)
_PLURAL = re.compile(rf"{_RECENT}(?: ([0-9]+))? questions(?: (?:that )?i asked)?")
_AGO = re.compile(r"(?:what did i ask|what was (?:my|the) question) ([0-9]+) questions? ago")
_PREVIOUS = {"what did i just ask", "what did i ask last", "what did i ask before",
             "what did i ask before this", "what did i ask before this one",
             "what did i ask you last", "what question did i just ask",
             "what was the last thing i asked", "repeat what i just asked"}
_CLEAR = {"clear my question history", "clear question history", "forget my previous questions"}
_SOCIAL = {"hi", "hello", "hey", "thanks", "thank you", "okay", "ok", "goodbye"}


def command_words(text):
    text = text.casefold().replace("’", "'").replace("what's", "what is")
    text = " ".join(re.findall(r"[a-z0-9]+", text))
    text = re.sub(r"\b([0-9]+)\s*(?:st|nd|rd|th)\b", r"\1", text)
    text = re.sub(r"\b(?:qestion|qustion)(s?)\b", r"question\1", text)
    return " ".join(_DIGITS.get(w, w) for w in text.split()).removeprefix("please ").removesuffix(" please")


def recall_request(text):
    if text in _PREVIOUS:
        return "one", "1"
    ago = _AGO.fullmatch(text)
    if ago:
        return "one", ago[1]
    text = re.sub(r"^(?:(?:can|could|would) you )?(?:tell me |remind me (?:of )?|repeat |"
                  r"list |show me |give me )", "", text)
    text = re.sub(r"^what (?:was|is|were|are) ", "", text)
    text = re.sub(r"^(?:my|the) ", "", text)
    if text == "question before last":
        return "one", "2"
    match = _SINGULAR.fullmatch(text)
    if match:
        return "one", match["after"] or match["before"] or "1"
    match = _PLURAL.fullmatch(text)
    if match:
        return "list", match[1] or str(_LIMIT)
    return None


class QuestionMemory:
    def __init__(self):
        self.questions = deque(maxlen=_LIMIT)

    def handle(self, question):
        """Return a control reply, or remember an ordinary request for normal routing."""
        text = command_words(question)
        if text in _CLEAR:
            self.questions.clear()
            return "Your question history is clear."
        request = recall_request(text)
        if request is None:
            if text and text not in _SOCIAL:
                self.questions.append(question.strip())
            return None

        kind, count = request
        if count not in {"1", "2", "3", "4", "5"}:
            return "I can recall your last five questions. Choose a number from one to five."
        if not self.questions:
            return "You haven’t asked a question in this session yet."
        n = int(count)
        if kind == "list":
            recent = list(reversed(self.questions))[:n]
            return "Most recent first. " + " ".join(
                f"{i}. {question}" for i, question in enumerate(recent, 1))
        if n > len(self.questions):
            available = len(self.questions)
            noun = "question" if available == 1 else "questions"
            return f"I have only {available} earlier {noun} in this session."
        return f"You asked: {self.questions[-n]}"


