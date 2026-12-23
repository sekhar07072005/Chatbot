"""Shared transcript spelling rules. No names of staff or answers are stored here."""

import re

# Letter separators include dots, spaces, hyphens and the pauses Whisper writes as commas.
_SEP = r"[.,\s-]*"
_HOD = re.compile(
    rf"\b(?:h|aitch|haitch){_SEP}(?:v{_SEP})?(?:o|oh){_SEP}(?:dee|d)(s?)\b"
    r"(?:\.(?=\s+(?:of|at|in|for|from|and|or)\b))?",
    re.IGNORECASE,
)
_COLLEGE = re.compile(
    r"\b(?:a[.,\s-]*i[.,\s-]*t{1,2}h?[.,\s-]*a[.,\s-]*m|i[.\s-]*th?[.\s-]*a[.\s-]*m|"
    r"(?:aai|ai|ay|aye|ei|eye|ae|ii)[ -]?t{1,2}h?[aeou]m|haitam|aitem|itham|itam|aytam|eye tam|"
    r"aithamm|aitamm|ittam|aithamcollege|aitamcollege|itemcollege)\b",
    re.IGNORECASE,
)
_MAYBE = re.compile(
    r"\b(?:item|i[.\s-]+t[.\s-]*e[.\s-]*m|ithem|itum|itom|i[ -](?:team|time|term|tom)|"
    r"(?:eye|ai)[ -](?:time|team)|a time|atom|items)\b",
    re.IGNORECASE,
)
_OBJECT_BEFORE = re.compile(
    r"\b(?:an|this|that|each|any|another|my|your|his|her|lost|missing|damaged|borrowed|return|find|library|menu|"
    r"first|last|next|second|third|shopping|food|every|list|cart|new|one|selected|per|which|single|borrow|"
    r"stolen|physical|purchased|returned|remove|add|delete|price of|cost of|name of the|find the|return the)$",
    re.IGNORECASE,
)
_OBJECT_AFTER = re.compile(
    r"^(?:['’]s\s+)?(?:\d+|no|number|price|cost|id|quantity|code|from|for sale|"
    r"(?:in|on|of) (?:a |an |the |my )?(?:list|array|cart|menu|dictionary|inventory|basket|bag|shop|python|java))\b",
    re.IGNORECASE,
)
_INSTITUTION = re.compile(
    r"\b(?:college|campus|tekkali|kotturu|institute|university|placements?|facilities|hostels?|library|departments?|"
    r"principal|principle|prince fall|chairman|director|hods?|faculty|students?|admissions?|located|branches|courses?|"
    r"syllabus|fees?|transport|labs?|buses|bus|exams?|attendance|scholarships?|accreditation|established|founded|"
    r"librarian|dean|autonomous|affiliated|founder|mission|vision|professors?|recruiters?|naac|nirf|b[ .-]?tech|"
    r"cse|csm|csd|csc|ece|eee|canteen|infrastructure|alumni|semesters?|regulations?|ar[ -]?\d{2})\b",
    re.IGNORECASE,
)
_DIRECT = re.compile(
    r"^(?:college|campus|placements?|fees?|principal|director|chairman|hostel|library|admissions?|"
    r"hods?|faculty|departments?|tekkali|syllabus|scholarships?|transport)\b",
    re.IGNORECASE,
)
_INTRO = re.compile(
    r"(?:(?:please|hello|hi|can you|could you|kindly) )*(?:tell me (?:more )?about|where is|what is|"
    r"what about|how is|describe|explain|why (?:choose|join)|history of|(?:what is the )?full form of|"
    r"what do you know about|give me (?:details|information) (?:of|about))?",
    re.IGNORECASE,
)
_BOUNDARY = re.compile(
    r"([?!;\n]+|\.\s+(?=[a-z])|(?:,\s*|\s+(?:and|also|then)\s+)(?=(?:how|what|who|when|"
    r"where|why|which|tell|explain|define|show|list|give|can|is|does)\b))",
    re.IGNORECASE,
)
# Explicitly spelled letters only. Ordinary lowercase 'it' remains a pronoun.
_CODES = ("CSE", "CSM", "CSD", "CSC", "ECE", "EEE", "MBA", "BBA", "MCA", "BCA", "BSH", "IT")
_SPELLED = re.compile(
    r"\b(?:" + "|".join(r"[.,\s-]+".join(code) for code in _CODES) + r")\b"
    r"(?:\.(?=\s+(?:of|at|in|for|from|and|or|first|second|third|fourth|[1-4](?:st|nd|rd|th)|labs?|courses?|subjects?|department|faculty|hod|students|have|with)\b))?",
    re.IGNORECASE,
)


def _clause(text):
    campus = _INSTITUTION.search(text)

    def replace(match):
        left = text[: match.start()].strip()
        right = text[match.end() :].strip()
        if _OBJECT_BEFORE.search(left) or _OBJECT_AFTER.search(right):
            return match[0]
        direct = _DIRECT.match(right)
        if re.search(r"\bthe$", left, re.IGNORECASE) and not direct:
            return match[0]
        if re.fullmatch(
            r"items|atom|a time|(?:i|ai|eye)[ -](?:term|time|team|tom)", match[0], re.IGNORECASE
        ):
            # Real words like 'atom' need a clear campus relationship.
            if not (
                direct
                or re.search(
                    r"\b(?:principal|chairman|director|hod|admissions|placements|fees) (?:of|at|in)$",
                    left,
                    re.IGNORECASE,
                )
            ):
                return match[0]
        if campus or (
            _INTRO.fullmatch(left)
            and re.fullmatch(
                r"(?:location|history|full form|address|please|in detail)?",
                right.rstrip(" .,!"),
                re.IGNORECASE,
            )
        ):
            return "AITAM"
        return match[0]

    text = _MAYBE.sub(replace, text)
    return re.sub(
        r"\b(?:principle|prince fall)(?= (?:of|at) AITAM\b)", "principal", text, flags=re.IGNORECASE
    )


def correct_college_name(text):
    """Apply each correction only within its own part of a question."""
    text = _HOD.sub(lambda m: "HODs" if m[1] else "HOD", text)
    text = _COLLEGE.sub(lambda m: "AITAM college" if m[0].lower().endswith("college") else "AITAM", text)
    text = _SPELLED.sub(lambda m: re.sub("[^a-zA-Z]", "", m[0]).upper(), text)
    text = re.sub(
        r"\b(?:ogadhi|vagadhi|ogadi|ugadhi|vagadi|ogaadi)\b", "Ugadi", text, flags=re.IGNORECASE
    )
    chunks = _BOUNDARY.split(text)
    chunks[::2] = [_clause(part) for part in chunks[::2]]
    return "".join(chunks).strip()
