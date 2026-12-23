"""Rank current Word passages. A search index may narrow the candidates, never supply the reply."""

import re
from functools import lru_cache
from typing import NamedTuple

import evidence as ev

# Equivalents are local to passage retrieval. Excel filters keep their original vocabulary.
FORMS = {}
for group in (
    "physician doctor doctors physicians",
    "departure depart departs departures",
    "furniture furnishings furnishing furnished",
    "share sharing shared occupancy",
    "meal meals food",
    "book books",
    "loss lost lose losing",
    "grievance grievances complaint complaints",
    "recruit recruits recruiting",
    "machine machines",
    "computer computers",
):
    first, *others = group.split()
    FORMS.update(dict.fromkeys(others, first))

CLOCK = re.compile(r"\b\d{1,2}(?::\d{2}\s*(?:[ap]m)?|\s*[ap]m)\b|24\s*[×x/]\s*7", re.IGNORECASE)
PRIVATE = re.compile(
    r"\b(?:personal (?:phone|email)|home address)\b|(?<!\d)(?:\d[ -]?){9}\d(?!\d)", re.IGNORECASE
)
CAMPUS = re.compile(
    r"\b(?:campus|aitam|college|facilities|admissions?|qualifications|attendance|fees|exam|rules|labs?|laborator(?:y|ies)|department|placements?|scholarships?|syllabus|library|hostels?|transport|clubs?|timetable|year|university|recognition|autonomous|hours|seating|faculties|accreditation|nirf|founded|vision|mission|tuition|counselling|portal|refund|credits?|grade|cgpa|sgpa|affiliated)\b"
)
BRANCHES = {key.lower() for key in ev.excel.DEPARTMENTS}


def words(text):
    text = re.sub(r"\bwi[\s-]+fi\b", "wifi", text, flags=re.IGNORECASE)
    tokens = ev.terms(text) | set(re.findall(r"\b[0-9]\b", text))
    result = {FORMS.get(t, t) for t in tokens}
    if "bus" in result and result.intersection({"leave", "leaves", "leaving"}):
        result.difference_update({"leave", "leaves", "leaving"})
        result.add("departure")
    if CLOCK.search(text):
        result.add("timings")
    if re.search(r"\brecruiters?\b", text, re.IGNORECASE):
        result.add("recruit")
    return result


def request_terms(text):
    wanted = words(text) - {"if", "provided"}
    if len(wanted) > 1 and not wanted & {"off", "outside", "beyond"}:
        wanted.discard("campus")
    if "meal" in wanted:
        wanted.difference_update({"serve", "served", "serves"})
    if {"accommodation", "share"} <= wanted:
        wanted.discard("student")
    if "physician" in wanted:
        wanted.discard("see")
    if "grievance" in wanted and "file" in wanted:
        wanted.remove("file")
        wanted.add("raise")
    return wanted


class Passage(NamedTuple):
    scope: set
    body: set
    focus: set
    section: set
    quote: str
    place: str
    style: str
    context: tuple


@lru_cache(maxsize=18)
def passages(path, mtime, size):
    rows, context = ev.read_pages(path, mtime, size)
    topic = words(path.stem.replace("_", " "))
    result = []
    for (vocab, _, _, quote, place), (style, heading, question) in zip(rows, context):
        body, focus, section = words(quote), words(question), words(heading)
        scope = topic | section | body | focus | {FORMS.get(t, t) for t in vocab}
        result.append(Passage(scope, body, focus, section, quote, place, style, (heading, question)))
    return result


def permitted(quote, wanted, chunks):
    if PRIVATE.search(quote):
        return False
    if "admission" not in wanted and re.search(r"\b(?:passport|aadhaar)\b", quote, re.IGNORECASE):
        return False
    if chunks is None:
        return True
    return (
        len(quote) >= 24
        and not re.search(r"\b(?:phone|aadhaar|personal)\b", quote, re.IGNORECASE)
        and any(quote in chunk for _, chunk in chunks)
    )


def instructions(rows, i, wanted, chunks):
    """Return a consecutive list within one section without crossing a heading or source note."""
    item = rows[i]
    quote, place, style = item.quote, item.place, item.style
    if not style.startswith("List") or not place.startswith("paragraph "):
        return place, quote

    def adjacent(j):
        if not 0 <= j < len(rows):
            return False
        other = rows[j]
        return (
            other.style == style
            and item.context == other.context
            and other.place == f"paragraph {int(place.split()[-1]) + j - i}"
            and permitted(other.quote, wanted, chunks)
        )

    start = end = i
    while adjacent(start - 1):
        start -= 1
    while adjacent(end + 1):
        end += 1
    if start == end or end - start >= 10:
        return place, quote
    first = rows[start].place.split()[-1]
    last = rows[end].place.split()[-1]
    return f"paragraphs {first}–{last}", "\n".join("- " + row.quote for row in rows[start : end + 1])


def rank(text, indexed=None):
    q = ev.excel.norm(text)
    wanted = request_terms(text)
    if (
        not wanted
        or wanted <= BRANCHES
        or wanted <= {"btech", "mtech", "student", "year", "college", "india", "campus", "department"}
    ):
        return ev.UNKNOWN
    asks_definition = re.match(
        r"^(?:what is|what are|explain|define|meaning of|difference between)\b", q
    )
    definition = asks_definition and not CAMPUS.search(q)
    tables = not asks_definition or re.search(
        r"\b(?:placement|fee|fees|salary|marks?|grade|cutoff|programme)\b", q
    )
    when = bool(re.search(r"\bwhen\b", q) or "timings" in wanted)
    availability = when and bool(re.search(r"\b(?:available|availability|see|visit)\b", q))
    counting = bool(re.search(r"\b(?:how many|number of|count of)\b", q))
    numeric = {t for t in wanted if t.isdigit()}
    # A heading can identify a topic, but dates and numbers must have direct evidence.
    matches = []
    for file in sorted(ev.DOCS.glob("*.docx")):
        if file.name.startswith("~$") or file.name == "AITAM_Library_Racks.docx":
            continue
        if file.name == "Syllabus.docx" and not wanted & (BRANCHES | {"syllabus"}):
            continue
        chunks = None if indexed is None else indexed.get(file.name, [])
        if chunks == []:
            continue
        try:
            stat = file.stat()
            rows = passages(file, stat.st_mtime_ns, stat.st_size)
        except ev.rec.READ_ERRORS:
            continue
        topic = words(file.stem.replace("_", " "))
        for i, (scope, body, focus, section, quote, place, style, context) in enumerate(rows):
            if not wanted <= scope or not wanted & (body | focus) or not numeric <= body | focus:
                continue
            if style == "Table" and not tables:
                continue
            if (
                definition
                and not wanted <= focus
                and not any(
                    re.search(r"\b" + re.escape(t) + r" (?:is|means|refers to)\b", quote, re.IGNORECASE)
                    for t in wanted
                )
            ):
                continue
            if not permitted(quote, wanted, chunks):
                continue
            score = (
                5 * len(wanted & focus)
                + 3 * len(wanted & body)
                + 2 * len(wanted & topic)
                + 3 * len(wanted & section)
            )
            if wanted == focus:
                score += 10
            if wanted == section:
                score += 6
            if counting:
                has_quantity = re.search(
                    r"\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b", quote, re.IGNORECASE
                )
                if has_quantity:
                    score += 9
                elif not re.search(r"\b(?:how many|number of|count of)\b", context[1], re.IGNORECASE):
                    continue
            if "recruit" in wanted and re.search(r"\brecruiters?\b", quote, re.IGNORECASE):
                score += 7
            if when:
                if (
                    availability
                    and not re.search(
                        r"\b(?:schedule|mornings?|evenings?|\w+days?|daily|weekly|hours|round the clock)\b",
                        quote,
                        re.IGNORECASE,
                    )
                    and not CLOCK.search(quote)
                ):
                    continue
                if CLOCK.search(quote):
                    score += 12
                if re.match(r"when\b", context[1], re.IGNORECASE):
                    score += 6
            if style == "Table" and "portal" not in wanted:
                score -= 4
            if chunks:
                score += 1 - min(pos for pos, chunk in chunks if quote in chunk) / 6
            matches.append((score, file.name, rows, i, chunks))
    if not matches:
        return ev.UNKNOWN
    best, file, rows, i, chunks = max(matches, key=lambda item: item[0])
    if len(wanted) == 1 and len(matches) > 5 and best < 6:
        return "Please specify which detail you need from the college documents."
    place, quote = rows[i].place, rows[i].quote
    if re.search(r"\b(?:how|steps?|procedure|process|instructions)\b", q):
        place, quote = instructions(rows, i, wanted, chunks)
    label = (
        "Related passage from the records"
        if indexed is None
        else "Related document passage. Check the match."
    )
    return label + "\n" + ev.source(file, place, quote)
