"""Short-lived conversation context for department, course and library follow-ups."""

import re
from dataclasses import dataclass, replace

import assistant as base
from assistant import ev, rec, x
from department_lookup import _DEPT_NAMES
from keywords import _FOLLOW, _METRIC, _REF_GROUP, _RESTART, _TECH, CAMPUS, TOPIC

# Follow-up context is per Session. Keep lookup parameters, never copies of
# workbook rows. A follow-up reuses the existing readers and current records.


@dataclass(frozen=True)
class Focus:
    kind: str
    codes: tuple = ()
    role: str = "faculty"
    degree: bool = False
    percent: bool = False
    year: str = ""
    semester: str = ""
    view: str = ""
    book: str = ""
    pair: tuple = ()

    def query(self):
        names = " and ".join(self.codes)
        if self.kind == "hod":
            return "hod of " + names
        if self.kind == "seats":
            return "seat intake " + names
        if self.kind == "faculty":
            measure = (
                "percentage of" if self.percent else ("compare" if len(self.codes) > 1 else "number of")
            )
            return " ".join(filter(None, [measure, self.role, "with phd" if self.degree else "", names]))
        if self.kind == "subjects":
            term = " semester " + self.semester if self.semester else ""
            return f"{self.view} subjects {names} year {self.year}{term}".strip()
        if self.kind == "book":
            return "where can I find " + self.book + " books"
        return "library opening hours"


def _focus_after(text, answer, previous):
    if (
        not answer
        or ev.UNKNOWN in answer
        or "Source: " not in answer
        or "General AI" in answer
        or "could not verify" in answer.lower()
    ):
        return None
    q = base.normalize(text)
    if "Source: Library_Racks.xlsx" in answer and "Call number:" in answer:
        # Refer back to the search, not an arbitrarily selected matching book.
        return Focus("book", book=text)
    if "Source: Library.docx" in answer and re.search(
        r"\b(?:time|schedule|timings?|hours|open|close)\b", q
    ):
        return Focus("hours")
    codes = tuple(rec._branches(rec._branch_text(q)))
    if not codes or not all(re.search(r"\b" + re.escape(c) + r"\b", answer) for c in codes):
        return None
    if "Source: Syllabus.docx" in answer:
        years = rec.academic_period(q, "year|yr", rec.YEARS)
        if len(years) != 1:
            return None
        value = "|".join(rec.YEARS[years[0]])
        rest = re.sub(rf"\b(?:(?:{value}) (?:year|yr)|(?:year|yr) (?:{value}))\b", " ", q)
        terms = rec.academic_period(rest, "semester|sem", ("I", "II"))
        view = (
            "labs"
            if rec.LAB.search(q)
            else ("common" if re.search(r"\b(?:common|shared|overlap)\b", q) else "")
        )
        return Focus(
            "subjects", codes, year=years[0], semester=terms[0] if len(terms) == 1 else "", view=view
        )
    if "Source: Faculty.xlsx" in answer and "Source: Departments.xlsx" not in answer:
        if re.search(
            r"\b(?:m tech|b tech|masters?|postgraduate|qualification|combined|total together)\b", q
        ):
            return None
        role = x.role_filter(q).lower() or "faculty"
        focus = Focus(
            "faculty", codes, role=role, degree=bool(re.search(r"\bph ?d\b", q)), percent="%" in answer
        )
    elif "Source: Departments.xlsx" in answer and "Source: Faculty.xlsx" not in answer:
        hod = bool(re.search(r"\bhods?\b", q))
        seats = bool(re.search(r"\b(?:seats?|intake)\b", q))
        if hod == seats:
            return None
        focus = Focus("hod" if hod else "seats", codes)
    else:
        return None
    if previous and previous.kind == focus.kind and len(previous.codes) == len(codes) == 1:
        if previous.codes != codes:
            return replace(focus, pair=previous.codes + codes)
        return replace(focus, pair=previous.pair)
    return focus


_DEPT_REPLY = re.compile(
    r"(?:(?:and|also|what about|how about|same for|do the same for|how many (?:in|for)|"
    r"compare (?:it |that )?(?:to|with)|for|in) )?(?:the )?(.+?)(?: department)?$"
)
_YEAR_WORD = {word: roman for roman, words in rec.YEARS.items() for word in words}
_REQUEST_START = re.compile(
    r"^(?:(?:and|also|then|please|what about|how about|show me|tell me|give me|"
    r"what is|what s|what are|which of (?:them|these)|which ones?|which|"
    r"how many|who is|who are|what|the|their|its|those|these|only|just|list) )+"
)


def _follow_up(text, focus):
    """Resolve only short, specific continuations. Preserve unrelated questions."""
    q = x.norm(text)
    if not focus or not q or len(q) > 110 or re.search(r"[;:]|\?\s*\w", text):
        return None
    short = _REQUEST_START.sub("", q)
    if focus.kind == "book":
        if re.fullmatch(
            r"(?:(?:is|are) )?(?:its |the |their )?(?:rack|shelf|call number)s?(?: for (?:it|them))?",
            short,
        ):
            return focus.book
        m = re.fullmatch(r"(?:what about|how about|same for|and) ([a-z0-9 ]{1,50})", q)
        if m:
            topic = m[1]
            if not CAMPUS.search(topic) and (_TECH.fullmatch(topic) or TOPIC.fullmatch(topic)):
                return replace(focus, book=topic).query()
        return None
    if focus.kind == "hours":
        if re.fullmatch(
            r"(?:(?:is it open|when does it close|does it open) )?(?:on |during )?(?:sundays?|working days?|holidays?|vacation)",
            short,
        ):
            return focus.query()
        return None
    # A new code changes the branch only. A comparison keeps the first one.
    m = _DEPT_REPLY.fullmatch(q)
    if m and m[1] in _DEPT_NAMES and (m[1] != "it" or re.search(r"\bIT\b", text)):
        code = _DEPT_NAMES[m[1]]
        if q.startswith("compare "):
            if len(focus.codes) != 1 or code in focus.codes:
                return None
            codes = focus.codes + (code,)
        else:
            codes = (code,)
        return replace(focus, codes=codes, view="" if focus.view == "common" else focus.view).query()
    if focus.kind == "subjects":
        m = re.fullmatch(
            r"(first|second|third|fourth|[1-4](?:st|nd|rd|th)?|i{1,3}|iv) (year|yr|sem|semester)", short
        )
        if m and m[1] in _YEAR_WORD:
            period = _YEAR_WORD[m[1]]
            if m[2] in {"year", "yr"}:
                return replace(focus, year=period, semester="").query()
            if period in {"I", "II"}:
                return replace(focus, semester=period).query()
        if re.fullmatch(
            r"(?:(?:of them |of these )?(?:are |have |include |with )?)?(?:practical )?(?:labs?|laboratories|practicals?)(?: only)?",
            short,
        ):
            return replace(focus, view="labs").query()
        if re.fullmatch(
            r"(?:(?:of them |of these )?(?:are )?)?(?:common|shared|same)(?: subjects?| courses?| ones?)?(?: to both| in both)?",
            short,
        ):
            return replace(focus, view="common").query() if len(focus.codes) == 2 else None
        if re.fullmatch(r"(?:all |both )?(?:subjects|courses|semesters)", short):
            return replace(
                focus, view="", semester="" if "semesters" in short else focus.semester
            ).query()
    if re.fullmatch(
        r"(?:(?:is|are) )?(?:the )?(?:hods?|heads?)(?: of (?:it|them|this department))?", short
    ):
        return Focus("hod", focus.codes).query()
    if re.fullmatch(r"(?:seat intake|intake|seats?(?: (?:are there|does it have))?)", short):
        return Focus("seats", focus.codes).query()
    if re.fullmatch(
        r"(?:faculty(?: members?| strength| count)?|teachers?|staff|(?:assistant |associate )?professors?)(?: are there| does it have| in (?:it|this department))?",
        short,
    ):
        return Focus("faculty", focus.codes, role=x.role_filter(short).lower() or "faculty").query()
    if focus.kind in {"faculty", "seats"} and re.fullmatch(
        r"(?:compare (?:them|both|the two)|which (?:one|department|of them) has (?:more|fewer)|"
        r"what (?:is|s) the difference(?: between (?:them|the two|both))?|how many more)",
        q,
    ):
        codes = focus.codes if len(focus.codes) > 1 else focus.pair
        if len(codes) == 2:
            return replace(focus, codes=codes).query()
    if focus.kind == "faculty":
        subgroup = re.fullmatch(
            r"(?:of them |of these )?(?:are )?((?:assistant |associate )?professors?)", short
        )
        if subgroup:
            return replace(focus, role=x.role_filter(subgroup[1]).lower(), percent=False).query()
        degree = re.fullmatch(
            r"(?:(?:percentage|percent|fraction|share) )?(?:of )?(?:them |these |those |the )?"
            r"(?:faculty(?: members)? |(?:assistant |associate )?professors? )?"
            r"(?:(?:have|hold|with|has|are) )?(?:a )?(?:ph ?ds?|doctorates?|doctoral degrees?)"
            r"(?: holders?| qualified)?",
            short,
        )
        if degree:
            percent = bool(re.search(r"\b(?:percentage|percent|fraction|share)\b", short))
            role = x.role_filter(short).lower() or ("faculty" if "faculty" in short else focus.role)
            return replace(focus, role=role, degree=True, percent=percent).query()
        if focus.degree and re.fullmatch(
            r"(?:percentage|percent|fraction|share)(?: is (?:that|this|it)| of them)?|in percent(?:age)?",
            short,
        ):
            return replace(focus, percent=True).query()
    return None


def _show_percentage_gap(answer, focus):
    """Use the two verified fractions, before rounding, for the comparison."""
    if not focus or not focus.percent or len(focus.codes) != 2:
        return answer
    rates = {}
    for code in focus.codes:
        match = re.search(rf"^{re.escape(code)}: (\d+) of (\d+) \(", answer, re.MULTILINE)
        if not match or not int(match[2]):
            return answer
        rates[code] = int(match[1]) / int(match[2])
    high, low = sorted(rates, key=rates.get, reverse=True)
    gap = 100 * (rates[high] - rates[low])
    label = (
        "Both percentages are equal."
        if not gap
        else f"{high} is {gap:.2f} percentage points higher than {low}."
    )
    return answer.replace("\nSource: Faculty.xlsx", "\n" + label + "\nSource: Faculty.xlsx", 1)


def resolve_group(text, raw, q, group):
    """Return the resolved wording, department codes, and any clarification."""
    branches = tuple(rec._branches(rec._branch_text(q)))
    if _METRIC.search(q) and not branches and not _RESTART.search(raw):
        reference = _REF_GROUP.search(raw)
        if (
            group
            and (reference or _FOLLOW.search(raw))
            and not (
                re.search(r"\b(?:highest|lowest|largest|smallest|most|fewest)\b", raw)
                and not re.search(r"\b(?:them|these|those|one|two|their)\b", raw)
            )
        ):
            # Resolve just the referring expressions. Keep qualifiers and numbers.
            phrase = _REF_GROUP.sub("department", raw)
            phrase = re.sub(r"^(?:and|also|how about|what about)\s+", "", phrase)
            phrase = re.sub(r"\b(?:of the two|them|these two|those two)\b", "", phrase)
            text = phrase + " " + " and ".join(group)
            branches = group
        elif not group and re.search(r"\b(?:which one|of them|between them|their|both of them)\b", raw):
            return text, branches, "Please name the departments you want to compare."
    return text, branches, None


def verified_group(branches, result):
    """Only keep named departments supported by the returned records."""
    if (
        len(branches) >= 2
        and "Source: " in result
        and "General AI" not in result
        and ev.UNKNOWN not in result
        and all(re.search(r"\b" + re.escape(code) + r"\b", result) for code in branches)
        and re.search(r"(?:Faculty|Departments)\.xlsx|Syllabus\.docx", result)
    ):
        return branches
    return ()
