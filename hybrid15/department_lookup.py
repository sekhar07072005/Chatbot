"""Recognize branch names and translate supported requests to workbook lookups."""

import re

import local_model as ai
from assistant import x
from keywords import LIVE, _match_words


# Department lookup. Match long names before shorter aliases, including specialisations.
def _department_aliases():
    names = {alias: code for code, aliases in x.DEPARTMENTS.items() for alias in aliases}
    names["computer science"] = "CSE"
    for suffix, code in list(names.items()):
        if code in {"CSM", "CSD", "CSC"} and not suffix.startswith("cse "):
            for prefix in ("cse", "computer science", "computer science and engineering"):
                names[prefix + " " + suffix] = code
    names.update({"c s e": "CSE", "e c e": "ECE", "c s m": "CSM"})
    return names


_DEPT_NAMES = _department_aliases()
_DEPT_PATTERN = _match_words(sorted(_DEPT_NAMES, key=len, reverse=True))
_LEADER = re.compile(
    r"\b(?:hods?|h o d|heads?|leads?|leaders?|leadership|in charge|responsible|"
    r"manag(?:e|es|ing)|oversees?|runs?|directs?|supervises?|looks? after|chairs?|"
    r"chairperson|at the helm|presides?|administers?)\b"
)
_TEACHERS = re.compile(r"\b(?:faculty|instructors?|teachers?|teaching|teach|educators?|lecturers?)\b")
_CAPACITY = re.compile(
    r"\b(?:seats?|intake|capacity|admit|admitted|admissions?|accommodate|accept|places|slots)\b"
)
_NUMBER = re.compile(
    r"\b(?:many|number|total|size|big|large|count|strength|headcount|capacity|intake)\b"
)
# Do not discard qualifiers when translating a request into a spreadsheet lookup.
_OTHER_SCOPE = re.compile(
    r"\b(?:former|current|currently|previous|last|past|first|next|newest|future|acting|"
    r"assistant|associate|deputy|vice|coordinator|placement\w*|class\w*|labs?|laborator\w*|"
    r"subjects?|courses?|exams?|clubs?|research|training|events?|projects?|scholarships?|"
    r"office|room|floor|where|when|why|role|function|duties|responsibilities|does the head do|"
    r"location|address|email|phone|contact|mobile|salary|pay|income|age|experience|"
    r"club|school|section|semester|year|batch|alumni|workshop|hostel|management quota|"
    r"permanent|temporary|professors?|phd|ph d|doctorate\w*|qualified|female|male|experience|"
    r"fees?|library|hostels?|buses|vacan\w*|available|left|remaining|filled|quota\w*|"
    r"enrol\w*|studying|lateral|reserved|percent\w*|ratio|without|except|excluding|not|"
    r"private|personal|data|documents?|search|eligib\w*|average|minimum|maximum|"
    r"highest|lowest|most|fewest|more|fewer|compare|difference|combined|all|each|every)\b|\d"
)
_FILLER_WORDS = """who s is are the a an our at in by of on for to from and or with there this
    what can could would you tell me give show please name names person someone information
    anyone which how does do has have about aitam college department departments departmental
    branch branches program programme academic engineering oversees over after charge responsible
    head heads manages manage managing leads lead leaders leader leadership runs run directs direct
    supervises supervise looks look chairs chair chairperson hod hods h d helm presides preside
    administer administers many total number size big large strength count headcount instructors
    instructor teacher teachers teaching teach educators educator faculty lecturers lecturer people
    staff members team seats seat intake capacity admit admissions admission students accommodate
    accept places slots approved sanctioned annual regular b tech"""
_FILLER = set(_FILLER_WORDS.split())


def department_request(text):
    """Find a supported measure and explicit branch. No names or counts come from a model."""
    q = x.norm(text)
    if not q or len(q) > 240 or LIVE.search(q):
        return None
    matches = list(_DEPT_PATTERN.finditer(q))
    if not matches:
        return None
    if any(m[0] == "it" for m in matches) and not (
        re.search(r"\bIT\b", text) or re.search(r"\bit department\b|\bdepartment of it\b", q)
    ):
        return None
    branches = list(dict.fromkeys(_DEPT_NAMES[m[0]] for m in matches))
    rest = " ".join(_DEPT_PATTERN.sub(" ", q).split())
    if not rest or _OTHER_SCOPE.search(rest) or LIVE.search(rest):
        return None
    # Keep subject definitions and general programming questions out of staff lookups.
    lead = bool(_LEADER.search(rest))
    faculty = bool(_TEACHERS.search(rest) and _NUMBER.search(rest))
    intake = bool(_CAPACITY.search(rest) and _NUMBER.search(rest))
    if sum((lead, faculty, intake)) > 1:
        return None
    if lead and re.search(
        r"\b(?:do|does|faculty|staff|students?|teaching|admission\w*|intake|seats?|how)\b", rest
    ):
        return None
    if intake and re.search(
        r"\b(?:students? (?:are there|are in|were|joined|admitted)|admitted)\b", rest
    ):
        return None
    known = set(rest.split()) <= _FILLER
    if lead and known:
        kind = "hod"
    elif faculty and known and "students" not in rest.split():
        kind = "faculty"
    elif intake and known:
        kind = "seats"
    else:
        # Use semantic similarity only for unresolved, bounded phrasing. Remove branch
        # names from the embedding so their subject matter cannot dominate the score.
        person = bool(re.search(r"\b(?:who|whom|person|leadership)\b", rest))
        count = bool(
            _NUMBER.search(rest) or re.search(r"\b(?:numerous|tally|how much|workforce)\b", rest)
        )
        if not (person or count) or len(branches) != 1:
            return None
        if not (
            lead
            or faculty
            or intake
            or re.search(
                r"\b(?:helm|steers?|captain|boss|control|supervision|governs?|administering|"
                r"educators?|personnel|workforce|mentors?|pedagogical|cohort|admittance|slots)\b",
                rest,
            )
        ):
            return None
        if re.search(r"\b(?:and|or|other|special|only|including|besides|outside)\b", rest):
            return None
        # A partial update still leaves exact lookups available.
        classifier = getattr(ai, "department_intent", None)
        candidate = classifier(_DEPT_PATTERN.sub("academic department", q)) if classifier else None
        matches_person = person and candidate == "hod" and not (faculty or intake)
        matches_count = (
            count
            and candidate in {"faculty", "seats"}
            and not lead
            and not ((faculty and candidate == "seats") or (intake and candidate == "faculty"))
        )
        if matches_person or matches_count:
            kind = candidate
        else:
            return f"For {branches[0]}, do you mean the department head, faculty count or approved seat intake?"
    label = {"hod": "hod of ", "faculty": "faculty count ", "seats": "seat intake "}[kind]
    return label + " and ".join(branches)
