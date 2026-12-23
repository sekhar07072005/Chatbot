"""College record readers and optional topic suggestions for missing answers."""

import re

import directory
import local_model as ai
import shelves
from assistant import ev, rec, x
from layout import BACKUP


def _library_terms(text, q):
    # Map equivalent book-location and opening-hours wording to existing readers.
    # Do not turn stock checks or special-date enquiries into a generic schedule.
    if re.search(
        r"\b(?:today|now|tomorrow|available|stock|currently|loan|copies|"
        r"vacancies|earlier|changed|special|20\d\d|deadline|fine|penalty|"
        r"late fee|exam\w*|not|except|borrowed|reserved)\b",
        q,
    ):
        return text
    if re.search(r"\blibrary\b", q):
        if re.search(r"\b(?:shuts?|shutting|closes|opens|closing time|opening time)\b", q):
            return re.sub(
                r"\b(?:shuts?|shutting|closes|opens|closing time|opening time)\b",
                "hours",
                text,
                flags=re.IGNORECASE,
            )
        if re.search(r"\bhow (?:early|late)\b", q) and re.search(
            r"\b(?:stay|enter|visit|leave|go|study)\b", q
        ):
            return text + " hours"
    if re.search(r"\b(?:books?|textbooks?)\b", q):
        text = re.sub(r"\btextbooks?\b", "books", text, flags=re.IGNORECASE)
        text = re.sub(
            r"\bwhere (?:can|could|do) (?:i|we) (?:get|borrow|locate)\b",
            "where can I find",
            text,
            flags=re.IGNORECASE,
        )
        text = re.sub(
            r"^(?:on )?(?:which|what) (?:shelf|rack) (?:has|holds|contains|stocks)\s+",
            "where can I find ",
            text,
            flags=re.IGNORECASE,
        )
    return text


def roster(q):
    if not re.search(r"\bbus(?:es)?\b", q):
        return
    rows = [
        r for sheet, r in x.records("Transport") if x.value(r, "Bus number") and sheet == "Transport"
    ]
    from shelves import NUMBERS

    for idx, word in enumerate(NUMBERS, 1):
        q = re.sub(r"(?<=bus )" + word + r"\b|(?<=bus number )" + word + r"\b", str(idx), q)
    key = next(
        (
            field
            for pat, field in [
                (r"\bdriver\b", "driver"),
                (r"\b(?:staff|in ?charge)\b", "staff in charge"),
                (r"\b(?:phone|contact)\b", "route contact"),
            ]
            if re.search(pat, q)
        ),
        None,
    )
    if not key:
        if re.fullmatch(
            r"(?:how many|total|number of)(?: aitam)? buses(?: are there| does aitam have)?(?: (?:at|in|of) (?:aitam|our college|the college))?",
            q,
        ):
            numbers = {row["bus number"] for row in rows}
            return (
                f"{len(numbers)} distinct bus numbers listed.\nSource: Transport.xlsx"
                if rows
                else ev.UNKNOWN
            )
        return
    m = re.search(r"\bbus (?:number |no )?(\d+)\b|\b(\d+) (?:number )?bus\b", q)
    if not m:
        return ev.UNKNOWN
    n = m[1] or m[2]
    group = [x.value(r, key) for r in rows if r["bus number"] == n]
    if not group or not all(group) or len(set(group)) > 1:
        return ev.UNKNOWN
    return f"Bus {n} | {key.title()} | {group[0]}\nSource: Transport.xlsx"


def profile(q):
    is_bsh = "bsh" in q and "hod" in q
    email = "principal" in q and re.search(r"\b(?:e ?mail|contact)\b", q)
    services = "library" in q and re.search(r"\b(?:purpose|services)\b", q)
    if not (email or services or is_bsh):
        return
    source = directory.PROFILE
    lines = rec.paragraphs(source.name, source.parent)
    for i, (_, line) in enumerate(lines, 1):
        value = None
        if email and line.startswith("AITAM Principal."):
            m = re.search(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]+\b", line)
            if m:
                value = "Principal's office email: " + m[0]
        elif services and line.startswith("Which services does the central library provide?"):
            value = line.partition("?")[2].strip()
        elif is_bsh and line.startswith("AITAM HOD, Basic Sciences and Humanities"):
            group, _, name = line.partition(". ")
            if any(
                x.contains(q, x.norm(b)) for b in re.split(r", | and ", group.partition(" for ")[2]) if b
            ):
                value = group + " — " + name.partition(" (")[0]
        if value:
            return ev.source(source.name, f"entry {i}", value)


def snapshot(text):
    # Only explicit requests read the secondary Word files.
    wanted = ev.terms(text)
    if not wanted:
        return ev.UNKNOWN
    for f in sorted(BACKUP.glob("*.docx")):
        for vocab, body, focus, line, place in ev.pages(f, f.stat().st_mtime_ns, f.stat().st_size):
            if wanted <= vocab and wanted & (body | focus) and not re.search(r"\d{10}", line):
                return "Backup copy. Check its date before relying on it.\n" + ev.source(
                    "lookup_sources/" + f.name, place, line
                )
    return ev.UNKNOWN


def direct_lookup(text, q):
    """Read explicit searches, the college profile or the library catalogue."""
    if re.match(r"^(?:search documents for|semantic search|search records for) ", q):
        return ai.find_passage(
            re.sub(r"^(?:search documents for|semantic search|search records for) ", "", q)
        )
    if q.startswith("search backup for "):
        return snapshot(q[18:])
    if re.fullmatch(
        r"(?:(?:tell me about|what is|introduce|describe|give me an overview of) )?(?:aitam|aitam college)",
        q,
    ):
        return ev.primary("College_Profile.docx", r"^AITAM stands for", 1) or ev.UNKNOWN
    if re.search(r"\b(?:racks?|shelf|shelves)\b", q) and re.search(
        r"\b(?:same|titles|what books|which books|what subjects|what is listed|what is on)\b", q
    ):
        found = shelves.catalog_answer(q)
        if found:
            return found + "\nSource: Library_Racks.xlsx"
    if re.search(r"\b(?:library|books?|copies)\b", q) and re.search(
        r"\b(?:checked out|in stock|currently|available today|available now)\b", q
    ):
        return shelves.NO_LIVE
    return None


def college_answer(text, style, q, fallback):
    """Check campus records. Use the backend reader before suggesting a broader topic."""
    if re.fullmatch(
        r"(?:what is |tell me )?(?:the )?(?:aitam |college |aitam college )?(?:counselling |counseling |college )code(?: of aitam)?",
        q,
    ):
        return ev.primary("Admissions.docx", r"(?i)counsel+ing code", 1) or ev.UNKNOWN
    answer = roster(q) or profile(q) or fallback(text, style)
    return answer


def related_answer(text, q, answer):
    """Keep the document citation if the local model suggests a useful synonym."""
    if answer == ev.UNKNOWN and re.search(
        r"\b(?:head|leader|aid|absences|shortage|amenities|grants|hours|lodging|funding)\b", q
    ):
        try:
            kind = ai.closest(text)
        except ai.FAIL:
            kind = None
        extra = {
            "attendance": "attendance",
            "hostel": "hostel",
            "scholarship": "scholarships",
            "library": "library",
        }
        if kind in extra and extra[kind] not in q:
            more = ev.search(extra[kind] + " " + text)
            if more != ev.UNKNOWN:
                return more
    return answer
