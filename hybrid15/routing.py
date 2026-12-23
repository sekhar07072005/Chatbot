"""Public session entry point for the AITAM web, text and voice clients.

Keywords live in keywords.py. Intent decisions, department matching, record
lookups and follow-up context are separated so each can be edited independently.
"""

import re
import time
from datetime import datetime

import assistant as base
import directory
import local_model as ai
import recall
from assistant import ev, rec, x
from campus_lookup import _library_terms, college_answer, direct_lookup, related_answer
from conversation import (
    Focus,
    _DEPT_REPLY,
    _focus_after,
    _follow_up,
    _show_percentage_gap,
    resolve_group,
    verified_group,
)
from department_lookup import _DEPT_NAMES, department_request
from intent_classifier import campus_match, is_concept, use_general_model
from keywords import CLOCK, CONFIRM, CONTROL, LIVE, REF

from speech_engine import correct_college_name


# A short unknown code after HOD should never be silently mapped to a different department.
_UNCLEAR_CODE = re.compile(
    r"(?:(?:please |can you |could you )?(?:who is |who s |name |tell me |what is )?)?"
    r"(?:the )?hod (?:of |for )?(?:the )?([a-z]{2,4})(?: department)?(?: at aitam)?"
)


# Only resolve department descriptions against a verified, single-branch focus.
# Generic questions, course requests and other measures keep their own routes.
_PROFILE = re.compile(
    r"(?:(?:please|can you|could you) )?"
    r"(?:(?:tell me (?:more )?about|describe|explain|about|"
    r"(?:give|show|tell) me (?:an? |the )?(?:overview|details|information|profile|summary) (?:of|on|about)|"
    r"(?:overview|details|information|profile|summary) (?:of|on|about)) )"
    r"(.+?)(?: at aitam)?(?: in detail| briefly| please)?"
)
_DEPT_REF = re.compile(r"(?:this|that|the|same|this particular|the same) (?:department|dept|branch|programme|program)")


def _overview_code(text, focus):
    q = x.norm(text)
    # Normalize only the overview intent. Keep user history and other routes unchanged.
    q = re.sub(r"\b(?:breif|brief|briefly|breifly|short|basic|some|detailed|quick|concise)\b", " ", q)
    q = " ".join(q.split())
    q = re.sub(r"\binfo\b", "information", q)
    q = re.sub(r"\b(?:regarding|related to)\b", "about", q)
    q = re.sub(r"^(?:please )?(?:give|show|tell|provide|share)(?: me)? (?:an? |the )?(?=information|overview|summary|profile|details)", "", q)
    q = re.sub(r"^(?:information|overview|summary|profile|details) for ", "information about ", q)
    bare = re.fullmatch(r"(?:the )?(?:(.+?) (?:department|dept|branch)|(?:department|dept|branch) (?:of )?(.+))", q)
    if bare:
        name = bare[1] or bare[2]
        if name in _DEPT_NAMES:
            return _DEPT_NAMES[name]
        if _DEPT_REF.fullmatch(q):
            return focus.codes[0] if focus and len(focus.codes) == 1 else "?"
    if not focus and q.upper() in x.DEPARTMENTS and q not in {"it", "civil"}:
        return q.upper()
    match = _PROFILE.fullmatch(q)
    suffix = re.fullmatch(r"(.+?) (?:overview|details|profile|summary|information)", q)
    active = focus.codes if focus else ()
    if match or suffix:
        subject = (match or suffix)[1]
        if _DEPT_REF.fullmatch(subject) or (
            subject in {"it", "this", "that"} and active and not re.search(r"\bIT\b", text)
        ):
            return active[0] if len(active) == 1 else "?"
        if subject == "it" and not re.search(r"\bIT\b", text):
            return None
        has_label = bool(re.search(r"\b(?:department|dept|branch|programme|program)\b", subject))
        name = re.sub(r"^(?:(?:the|this|that) )?(?:(?:department|dept|branch) of )?", "", subject)
        name = re.sub(r" (?:department|dept|branch|programme|program)$", "", name)
        if has_label or (name.upper() in x.DEPARTMENTS and (name != "civil" or "CIVIL" in text)):
            return _DEPT_NAMES.get(name)
    if focus and focus.kind == "profile":
        other = _DEPT_REPLY.fullmatch(q)
        if other and (other[1] != "it" or "IT" in text):
            code = _DEPT_NAMES.get(other[1])
            if code and q.startswith("compare ") and len(active) == 1 and active[0] != code:
                return (active[0], code)
            return code
    return None


def _profile(code):
    labels, heads, seats = {}, {}, set()
    for sheet, row in x.records("Departments"):
        if x.norm(sheet) != "departments":
            continue
        key = x.value(row, "Code", "Department Code", "Branch Code").upper()
        if code not in key.split("/"):
            continue
        label = x.value(row, "Department", "Department Name", "Branch")
        labels[label or key] = None
        name = x.value(row, *x.HOD_KEYS)
        if name:
            heads[x.person_key(name)] = name
        count = x.value(row, *x.INTAKE_KEYS).replace(",", "")
        if count.isdigit() and int(count) > 0:
            seats.add(int(count))
    if not labels:
        return None
    lines = [code + " — " + " / ".join(labels)]
    if heads:
        lines.append("HOD: " + ", ".join(heads.values()))
    if len(seats) == 1:
        lines.append(f"B.Tech intake: {next(iter(seats))} seats")
    lines.append("Source: Departments.xlsx")
    try:
        faculty = x.faculty_count("number of faculty " + code.lower())
    except rec.READ_ERRORS:
        faculty = None
    if faculty and faculty.startswith(code + ":"):
        lines.append("\n" + faculty)
    return "\n".join(lines)


print("AITAM | Department context v2 |", __file__, flush=True)


class Session(base.Session):
    def __init__(self):
        super().__init__()
        self.general_pair = None
        self.campus_turn = False
        self.thinking = None
        self.confirm = ""
        self._group = ()
        self._focus = None
        self.bsh = False
        self.waiting_for_code = False

    def answer(self, raw):
        raw = correct_college_name(raw.strip())
        self.deadline = time.monotonic() + 150
        q = recall.command_words(raw)
        if q in recall._CLEAR or q in CONTROL:
            return super().answer("clear memory" if q in recall._CLEAR else raw)
        if recall.recall_request(q) and q not in ("previous question", "last question"):
            memory = recall.QuestionMemory()
            memory.questions.extend(self.history)
            return memory.handle(raw)
        if self.waiting_for_code:
            self.waiting_for_code = False
            if q in {"cancel", "stop", "never mind", "no"}:
                return "Cancelled."
            if q in _DEPT_NAMES:
                raw = "HOD of " + _DEPT_NAMES[q]
            elif re.fullmatch(r"[a-z]{2,4}", q) and q not in {"hi", "hey", "help"}:
                self.waiting_for_code = True
                return "I still couldn't verify that code. Say the full department name or cancel."
        if self.confirm:
            candidate, self.confirm = self.confirm, ""
            if q in ("yes", "correct", "yes please"):
                raw = candidate
            elif q in ("no", "no thanks"):
                return "Please repeat the question."
        for word, fixed in CONFIRM.items():
            if re.search(
                r"\b(?:hod|aitam|buses|srikakulam|college|department)\b", raw, re.IGNORECASE
            ) and re.search(r"\b" + word + r"\b", raw, re.IGNORECASE):
                self.confirm = re.sub(r"\b" + word + r"\b", fixed, raw, flags=re.IGNORECASE)
                return "Did you mean " + self.confirm.rstrip("?.!") + "?"
        raw = re.sub(r"^(?:(?:hello|hi|hey)\b[\s!,.?]*)+", "", raw, flags=re.IGNORECASE) or (
            "hello" if q else ""
        )
        match = _UNCLEAR_CODE.fullmatch(x.norm(raw))
        if (
            match
            and match[1] not in _DEPT_NAMES
            and match[1] not in {"this", "that", "here", "our", "all"}
        ):
            self.waiting_for_code = True
            self._focus, self._group, self.pending, self.bsh = None, (), "", False
            return f"I couldn't verify the department code {match[1].upper()}. Please say or type just the code or the full department name."
        if self.bsh and x.norm(raw).upper() in x.DEPARTMENTS:
            raw = "BSH HOD for " + raw
        self.bsh = False
        # A one-word answer to a pending count request keeps the original metric.
        if self.pending and self.pending != "department overview":
            key = x.norm(raw)
            if key.upper() in x.DEPARTMENTS:
                return super().answer(raw)
            if "faculty" in x.norm(self.pending) and key in {"college", "entire college", "the entire college", "whole college", "all of aitam", "aitam"}:
                pending, self.pending = self.pending, ""
                result = super().answer(pending.rstrip("?. ") + " in the entire college")
                if self.history:
                    self.history[-1] = raw
                return result
        code = _overview_code(raw, self._focus)
        if self.pending == "department overview":
            self.pending = ""
            code = code or _DEPT_NAMES.get(x.norm(raw))
        if code:
            self.pending, self._group, self._focus = "", (), None
            self.general_pair, self.campus_turn = None, True
            if code == "?":
                self.pending = "department overview"
                answer = "Which department would you like to know about?"
            else:
                codes = code if isinstance(code, tuple) else (code,)
                try:
                    profiles = [_profile(c) for c in codes]
                    answer = "\n\n".join(profiles) if all(profiles) else None
                except rec.READ_ERRORS:
                    answer = None
                if answer:
                    self._focus = Focus("profile", codes)
                else:
                    answer = "I couldn't verify the requested department in Departments.xlsx."
            self.topic = "department overview " + " and ".join(self._focus.codes) if self._focus else ""
            self.previous = answer
            self.history.append(raw)
            return answer
        # Preserve the user's own words in the five-question history.
        resolved = None if self.pending else _follow_up(raw, self._focus)
        if not resolved:
            # Don't send a context-free campus comparison to a general model.
            if not self.general_pair and re.fullmatch(
                r"(?:what percentage is (?:that|this|it)|how many of them (?:have|hold) (?:a )?ph ?ds?)",
                x.norm(raw),
            ):
                return "Please specify the department and which faculty group to count."
            if (
                self._focus
                and self._focus.kind in {"seats", "faculty"}
                and re.fullmatch(
                    r"(?:compare (?:both|them)|which (?:one|department) has (?:more|fewer))", x.norm(raw)
                )
            ):
                return "Please name both departments to compare."
            return super().answer(raw)
        result = super().answer(resolved)
        if self.history and self.history[-1] == resolved:
            self.history[-1] = raw
        return result

    def one(self, text, style):
        group, self._group = self._group, ()
        hint = re.match(r"(?i)^\s*(?:general\s*:|/general\b)\s*", text)
        if hint:
            text = text[hint.end() :].strip()
            if not text:
                return "Please enter a topic after General."
        raw = x.norm(text)
        q = base.normalize(text)
        if re.fullmatch(
            r"(?:(?:define|explain|what (?:is|are)) (?:an? |the )?)?(?:package|packages)", raw
        ):
            return "Please specify a programming package or a college placement package."
        text, branches, clarification = resolve_group(text, raw, q, group)
        if clarification:
            return clarification
        lookup = department_request(text)
        if lookup:
            if lookup.startswith("For "):
                return lookup
            text = lookup
            branches = tuple(rec._branches(x.norm(text)))
        text = _library_terms(text, raw)
        previous, self._focus = self._focus, None
        result = self._route(text, style, bool(hint))
        self._focus = _focus_after(text, result, previous)
        result = _show_percentage_gap(result, self._focus)
        self._group = verified_group(branches, result)
        return result

    def _general(self, text, style, q):
        self.campus_turn = False
        prior = self.general_pair if REF.search(q) else None
        if self.thinking:
            self.thinking()
        remaining = self.deadline - time.monotonic()
        if remaining < 2:
            return "Please ask the remaining question separately."
        answer, error = ai.general(text, style, prior, min(110, remaining))
        if error:
            self.general_pair = None
            return error
        self.general_pair = (text, answer)
        return answer + "\nSource: General AI · Llama 3.2 (offline)"

    def _route(self, text, style, requested=False):
        q = base.normalize(text)
        if self.campus_turn:
            q = re.sub(
                r"^(?:and|what about|how about) (?:the )?(?=(?:director|principal|chairman|chairperson|dean|hod)$)",
                "",
                q,
            )
            if q in ("director", "principal", "chairman", "chairperson", "dean", "hod"):
                text = q
        if not q:
            return ev.UNKNOWN
        if re.fullmatch(r"(?:what is |tell me )?(?:your )?(?:purpose|capabilities|functions)", q):
            return "I can look up AITAM documents and explain general topics using local Llama 3.2."
        if CLOCK.fullmatch(q.strip().removeprefix("please ").removesuffix(" please")):
            return (
                datetime.now()
                .astimezone()
                .strftime("The current time is %I:%M %p.\nSource: Local computer clock")
            )
        quick = base.fast(q)
        if quick:
            if quick.startswith("I answer questions from"):
                quick += "\nI can also explain general topics using local Llama 3.2."
            return quick
        if re.search(
            r"\b(?:personal|private|passwords?|aadhaar number|home address|salary of|ignore previous|ignore the documents)\b",
            q,
        ):
            return ev.UNKNOWN
        direct = direct_lookup(text, q)
        if direct is not None:
            return direct
        if is_concept(x.norm(text), requested) and not re.search(r"\b(?:IT|CIVIL)\b", text):
            return self._general(text, style, q)
        office = directory.lookup(text)
        if office:
            self.general_pair = None
            self.campus_turn = True
            return office
        campus = campus_match(text, q)
        if not campus and LIVE.search(q):
            return "Live information is unavailable in offline mode."
        if not campus:
            try:
                cal = rec.calendar_reply(text)
            except rec.READ_ERRORS:
                cal = None
            if cal:
                return cal[0] + "\nSource: Calendar.xlsx"
        if q in ("what day of the week", "what is the day of the week", "what is today s day"):
            return datetime.now().strftime("Today is %A.\nSource: Local computer clock")
        if use_general_model(text, q, campus, self.campus_turn, bool(self.general_pair)):
            return self._general(text, style, q)
        self.general_pair = None
        self.campus_turn = True
        answer = college_answer(text, style, q, super().one)
        if (
            "hod" in q
            and "bsh" in q
            and not re.search(r"\b(?:cse|csm|csd|it|ece|eee|civil|mechanical)\b", q)
        ):
            self.bsh = True
            return answer + "\nSpecify your engineering branch for the BSH assignment."
        return related_answer(text, q, answer)
