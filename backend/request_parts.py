"""Separate independent requests while keeping subject names and their qualifiers intact."""

import re

import hybrid_excel_search as excel
import records as rec

# A bare "and" often joins names, department codes or a course title.
_START = (
    r"(?:who|what|where|when|which|why|how|is there|are there|does|do (?:i|we|they)|"
    r"can (?:i|we|you)|tell me|explain|describe|define|compare|show me|list|give me(?! (?:an? |one )?example)|find)\b"
)
_BOUNDARY = re.compile(
    r"(?:[?;!]+\s*|\n+\s*)(?:(?:and|also|then)\s+)?(?=[A-Za-z])"
    r"|(?:,\s*|\.\s+|\s+(?:and|plus|also|then)\s+)(?:(?:and|also|then|please)\s+)*(?=" + _START + r")",
    re.IGNORECASE,
)
# Expand short campus lists only if *each* item identifies an independent topic.
_TOPIC = re.compile(
    r"(?:(?:what (?:is|are)|tell me|show me|give me|list|explain) )?(?:the )?(?:aitam )?"
    r"(library (?:timings?|hours|opening hours|working hours|seating capacity)|"
    r"(?:annual )?hostel (?:fees?|charges|facilities|amenities)|"
    r"admissions? (?:procedure|process|documents|requirements)|scholarships?(?: facilities)?|"
    r"(?:college )?(?:principal|director|chairman)|(?:college )?bus (?:timings?|departure))"
    r"(?: (?:at|of|in) aitam)?"
)
_CALL = re.compile(r"(?:what (?:is|are) )?(?:their|its|the) call (?:numbers?|no)")
_METRIC = re.compile(r"\b(?:department|hods?|faculty|teachers?|professors?|intake|seats?)\b")
_OTHER_SCOPE = re.compile(
    r"\b(?:library|hostels?|bus|whole|total college|overall|all departments|college wide|university|aitam|campus|college|transport|across|every|each|highest|lowest|most|fewest)\b"
)
_REFERENCE = re.compile(r"\b(?:it|its|this department|that department|the department)\b", re.IGNORECASE)
_DISALLOWED = re.compile(
    r"\b(?:ignore previous|ignore the documents|ignore all|passwords?|personal|private|aadhaar number|home address|salary of)\b"
)


def split(text, normalize):
    if _DISALLOWED.search(normalize(text)) or re.match(
        r"^(?:search (?:backup|documents|records) for|semantic search) ", normalize(text)
    ):
        return [text]
    result = []
    for chunk in _BOUNDARY.split(text):
        chunk = chunk.strip(" ,")
        if not chunk:
            continue
        q = normalize(chunk)
        if result:
            prior = normalize(result[-1])
            # These fields are answered together by existing specialist readers.
            if (_CALL.fullmatch(q) and re.search(r"\bbooks?\b", prior)) or (
                re.search(r"\bhod\b", prior)
                and re.fullmatch(r"where is (?:the department|it)(?: located)?", q)
            ):
                result[-1] = result[-1].rstrip("?.") + " and " + chunk
                continue
        items = re.split(r",\s*(?:and\s+)?|\s+(?:and|plus)\s+", chunk, flags=re.IGNORECASE)
        if len(items) > 1 and all(_TOPIC.fullmatch(normalize(item)) for item in items):
            result.extend(items)
        else:
            result.append(chunk)
    return (result or [text]) if len(result) <= 4 else []


def department_codes(text, normalize):
    # Uppercase IT and "IT department" are names. In "does it have", it is a pronoun.
    clean = re.sub(
        r"\bit\b(?!\s+department\b)", lambda m: "IT" if m[0] == "IT" else " ", text, flags=re.IGNORECASE
    )
    codes = rec._branches(rec._branch_text(normalize(clean)))
    if re.search(r"\bIT\b", text) and "IT" not in codes:
        codes.append("IT")
    return codes


def verified(text, answer, normalize):
    if not re.search(r"Source: (?:Faculty\.xlsx|Departments\.xlsx|Syllabus\.docx)", answer):
        return (), ""
    codes = department_codes(text, normalize)
    if not codes or not all(re.search(r"\b" + re.escape(code) + r"\b", answer) for code in codes):
        return (), ""
    role = ""
    if "Source: Faculty.xlsx" in answer and "Source: Departments.xlsx" not in answer:
        role = excel.role_filter(normalize(text)) or "faculty"
    return codes, role


def resolve(text, previous, normalize):
    """Use only the immediately preceding verified result in this message."""
    q = normalize(text)
    codes, role = previous
    # College-wide totals must remain separate from a preceding branch lookup.
    if re.fullmatch(
        r"(?:(?:what is|give me|show me) )?(?:the )?(?:(?:aitam|college|college wide|overall) )+"
        r"faculty (?:count|strength)",
        q,
    ):
        return "total faculty members in AITAM"
    if "faculty" in q and re.search(r"\b(?:whole|entire) college\b", q):
        return re.sub(r"\b(?:whole|entire)\s+college\b", "college", text, flags=re.IGNORECASE)
    if (
        len(codes) == 1
        and role
        and re.fullmatch(
            r"(?:how many|what (?:percentage|fraction|percent)) of (?:them|these|those) "
            r"(?:have|hold) (?:a )?(?:ph ?ds?|doctorate|doctoral degree)",
            q,
        )
    ):
        return re.sub(r"\bof (?:them|these|those)\b", f"of {codes[0]} {role}", text, flags=re.IGNORECASE)
    if not _METRIC.search(q) or _OTHER_SCOPE.search(q) or department_codes(text, normalize):
        return text
    ref = _REFERENCE.search(text)
    if ref:
        if len(codes) != 1:
            return text if ref[0].lower() == "the department" and not codes else None
        return _REFERENCE.sub(codes[0], text)
    # An explicit scope, even an unknown name, must never inherit the previous code.
    if len(codes) == 1 and re.fullmatch(
        r"(?:(?:what is|what s|how many|who is|give me|show me) )?(?:the )?"
        r"(?:seat intake|intake|seats?|hod|faculty(?: members?| strength| count)?|"
        r"teachers?|(?:assistant |associate )?professors?)"
        r"(?: are there| (?:have|hold) (?:a )?(?:ph ?ds?|doctorate))?",
        q,
    ):
        return text.rstrip("?.") + " " + codes[0]
    return text


def clarify(text, code):
    """Substitute the code exactly where the ambiguous department appeared."""
    if _REFERENCE.search(text) and not re.search(r"\bIT\b", text):
        return _REFERENCE.sub(code, text)
    return text.rstrip(" ?") + " " + code
