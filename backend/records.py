"""Local AITAM structured lookups. Imported by assistant.py."""
from functools import lru_cache
from layout import DOCS, BACKUP
from zipfile import BadZipFile
import re

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from lxml.etree import XMLSyntaxError
import hybrid_excel_search as excel
from simple_calendar import calendar_reply

DOCUMENTS = DOCS
READ_ERRORS = (OSError, PackageNotFoundError, XMLSyntaxError, BadZipFile, ValueError, KeyError)
YEARS = {
    "I": ("first", "1st", "1", "i"),
    "II": ("second", "2nd", "2", "ii"),
    "III": ("third", "3rd", "3", "iii"),
    "IV": ("fourth", "4th", "4", "iv"),
}
SECTION = re.compile(
    r"^([A-Z]+(?: and [A-Z]+)?)\s+(IV|III|II|I) Year\s*[-–—]\s*(II|I) Semester\b", re.I
)
LAB = re.compile(r"\b(?:labs?|laborator(?:y|ies)|practicals?)\b", re.I)


def clean_input(question):
    """Remove a pasted list number and collapse exact repeated questions."""
    text = re.sub(r"^\s*\d{1,2}[.)]\s+(?=[A-Za-z])", "", question).strip()
    parts = [s.strip() for s in text.split("?") if s.strip()]
    if len(parts) > 1 and len({s.casefold() for s in parts}) == 1:
        return parts[0] + "?"
    return text


@lru_cache(maxsize=8)
def _read_paragraphs(path, modified_ns, size):
    # Only text is kept in the cache. The file can still be edited in Word.
    return tuple((p.style.name if p.style else "", " ".join(p.text.split()))
                 for p in Document(str(path)).paragraphs if p.text.strip())


def paragraphs(filename, folder=None):
    path = (folder if folder is not None else DOCUMENTS) / filename
    meta = path.stat()
    return _read_paragraphs(path, meta.st_mtime_ns, meta.st_size)


def section(rows, title, level=1, *, include_subheadings=True):
    """Read a Word heading up to the next heading of equal or higher level."""
    active = False
    result = []
    for style, text in rows:
        if style.startswith("Heading "):
            if active and (not include_subheadings or
                           style in {f"Heading {n}" for n in range(1, level + 1)}):
                break
            if style == f"Heading {level}" and re.search(title, excel.norm(text)):
                active = True
        elif active and style in {"Normal", "Step", "Note"}:
            result.append((style, text))
    return result


def numbered(rows):
    return "\n".join(f"  {i}. {row}" for i, row in enumerate(rows, 1))


def semester_map(folder=None):
    sections = {}
    branches=[]
    active={}
    for style,text in paragraphs("Syllabus.docx",folder):
        if style.startswith("Heading"):
            active={}
            if style=="Heading 1":
                branches=re.findall(r"\b(?:CSE|CSM|CSD|CSC|IT|ECE|EEE|MECH|CIVIL)\b",text)
                if not branches:
                    code=excel.department_code(text)
                    branches=[code] if code else []
            continue
        if style!="Course" or not branches:continue
        period=re.match(r"^(IV|III|II|I) Year\s*[-–—]\s*(II|I) Semester\b",text,re.I)
        if period:
            year,term=period.groups()
            active={}
            for b in branches:
                items=[]
                sections.setdefault((b,year.upper(),term.upper()),[]).append((b+" "+text,items))
                active[b]=items
        elif active:
            tag=re.match(r"^For ([A-Z]+)\s+",text)
            if tag:
                if tag[1] in active:active[tag[1]].append(text[tag.end():])
            else:
                for items in active.values():items.append(text)
    return sections


def academic_period(q, label, codes):
    before = [code for code in codes if any(
        re.search(rf"\b{word} (?:{label})\b", q) for word in YEARS[code])]
    if before:
        return before
    return [code for code in codes if any(
        re.search(rf"\b(?:{label}) {word}\b", q) for word in YEARS[code])]


def course_label(line):
    # A combined lab stays attached to its course. Remove printed credits and codes.
    line = re.sub(r"\s*\(\d{2}[A-Z]{2,5}\d{3}\s*(?:[-–—][^()]*)?\)", "", line)
    line = re.sub(r"\b\d{2}[A-Z]{2,5}\d{3}\b\s*", "", line)
    line = re.sub(r"\s*\(\d+(?:\.\d+)? Credits?\)", "", line, flags=re.I)
    return line.strip()


def subject_key(label):
    # Compare names conservatively. A slash-separated choice can appear in either order.
    label = re.sub(r"\s*\([A-Z][A-Z0-9& -]*\)", "", label)
    return tuple(sorted(excel.norm(part) for part in label.split(" / ")))


def compare_courses(by_term, branches, common_only):
    """Pair identical titles in the same term before matching across terms."""
    first, second = branches
    remaining = {}
    slots = {}
    output = []

    def block(title, names):
        if names:
            output.append(title + f" ({len(names)})\n" + "\n".join("  - " + n for n in names))

    for term, groups in by_term.items():
        for branch, items in groups.items():
            named = remaining[branch, term] = {}
            choices = slots[branch, term] = []
            for item in items:
                label = course_label(item)
                if re.fullmatch(r"(?:(?:professional|core|open|program|programme|departmental) )*"
                                r"elective(?: [ivx0-9]+)?", excel.norm(label)):
                    choices.append(label)
                else:
                    named[subject_key(label)] = label
        left, right = remaining[first, term], remaining[second, term]
        shared = [key for key in left if key in right]
        for key in shared:
            right.pop(key)
        block(f"Semester {term} | Shared entries", [left.pop(key) for key in shared])

    moved = []
    for t in by_term:
        for u in by_term:
            if t == u:
                continue
            left, right = remaining[first, t], remaining[second, u]
            for key in list(left):
                if key in right:
                    right.pop(key)
                    moved.append(f"{left.pop(key)} ({first} semester {t}, {second} semester {u})")
    block("Shared titles taught in different semesters", moved)
    if not output:
        output.append("No matching named course entries found.")
    if not common_only:
        for term in by_term:
            for branch in branches:
                block(f"Semester {term} | Other {branch} entries", list(remaining[branch, term].values()))
        for term in by_term:
            a, b = slots[first, term], slots[second, term]
            if a and a == b:
                block(f"Semester {term} | Elective slots in both branches (course choices may differ)", a)
            else:
                for branch in branches:
                    block(f"Semester {term} | {branch} elective slots", slots[branch, term])
    return "\n\n".join(output)


def lookup_subjects(q):
    if not (re.search(r"\b(subjects?|courses?|syllabus|curriculum)\b", q) or LAB.search(q)):
        return None
    # These requests need a different source or more detail than a subject list.
    if re.search(r"\b(?:ar ?\d+|units?|prerequisites?|objectives?|location|where|equipment|"
                 r"professors?|faculty|explain|timetable|instructors?|fees|attendance|hostels?|"
                 r"eligibility|rules?|marks?|rooms?|syllabus topics|important|best|hardest|easiest|"
                 r"books?|hod|lab manuals?|racks?|projects? only|experiments?|placements?)\b", q):
        return None
    q = re.sub(r"\bcomputer science (?:and )?engineering\b", "cse", q)
    q = re.sub(r"\belectronics (?:and )?communication(?: engineering)?\b", "ece", q)
    q = re.sub(r"\bc s e\b", "cse", q)
    q = re.sub(r"\be c e\b", "ece", q)
    q = re.sub(r"\b(?:is it|does it|it has|it is)\b", " ", q)
    branches = list(dict.fromkeys(m.upper() for m in re.findall(
        r"\b(?:cse|csm|csd|csc|it|ece|eee|mech|civil|mba|mca|bsh)\b", q)))
    years = academic_period(q, "year|yr", YEARS)
    if len(years) != 1 or not branches:
        return None
    if re.search(r"\b(?:not|without|except|excluding|exclude|total credits|theory only|electives? only)\b", q):
        return None
    year = years[0]
    # Removing the year first avoids mistaking a year number for a semester.
    year_value = "|".join(YEARS[year])
    term_text = re.sub(rf"\b(?:{year_value}) (?:year|yr)\b", " ", q)
    term_text = re.sub(rf"\b(?:year|yr) (?:{year_value})\b", " ", term_text)
    terms = academic_period(term_text, "semester|sem", ("I", "II"))
    if not terms:
        if re.search(r"\b(?:sem|semester)\b", term_text):
            return None
        terms = ["I", "II"]
    labs = bool(LAB.search(q))
    common_only = bool(re.search(r"\b(?:common|shared|same|overlap)\b", q)) and not re.search(
        r"\b(?:compare|different|unique|differences?|other)\b", q)
    # Use one document for every branch in the comparison. Never merge editions.
    for folder in (DOCUMENTS,):
        try:
            sections = semester_map(folder)
        except READ_ERRORS:
            continue
        required = [(b, year, term) for b in branches for term in terms]
        if all(len(sections.get(key, ())) == 1 and sections[key][0][1] for key in required):
            break
    else:
        names = " and ".join(branches)
        return f"I could not verify a complete {names} year {year} list in Syllabus.docx."
    output = []
    by_term = {}
    for term in terms:
        groups = {}
        for branch in branches:
            heading, items = sections[branch, year, term][0]
            groups[branch] = [s for s in items if LAB.search(s)] if labs else items
        if len(branches) >= 2:
            by_term[term] = groups
        elif labs:
            body = numbered([course_label(s) for s in groups[branch]])
            output.append(f"{branch} {year}-{term} | Lab entries ({len(groups[branch])})\n"
                          + (body or "No labs are explicitly listed for this semester."))
        else:
            output.append(heading + "\n" + numbered(items))
    if len(branches) >= 2:
        label = " and ".join(branches) + f" | Year {year}"
        if len(terms) == 1:
            label += f", semester {terms[0]}"
        output.append(label + (" | Lab entries" if labs else ""))
        if len(branches) == 2:
            output.append(compare_courses(by_term, branches, common_only))
        else:
            by_branch = {b: {} for b in branches}
            for term, groups in by_term.items():
                for branch, items in groups.items():
                    for item in items:
                        name = course_label(item)
                        if re.search(r"\belective\b", name, re.I):
                            continue
                        by_branch[branch][subject_key(name)] = (name,term)
            overlap = set.intersection(*(set(m) for m in by_branch.values()))
            matches = []
            for key, (name, term) in by_branch[branches[0]].items():
                if key in overlap:
                    when = ", ".join(b+" "+by_branch[b][key][1] for b in branches)
                    matches.append(name+" ("+when+")")
            output.append("Common to all branches\n"+(numbered(matches) or "No matching named entries."))
            if not common_only:
                for branch, items in by_branch.items():
                    rest = [f"{term}: {name}" for key,(name,term) in items.items() if key not in overlap]
                    if rest: output.append(branch+" | Other entries\n"+numbered(rest))
        output.append("Matches are based on titles. Elective slots are excluded from shared course counts.")
    source = "lookup_sources/Syllabus.docx" if folder == BACKUP else "Syllabus.docx"
    return "\n\n".join(output) + f"\nSource: {source} (combined AR23/AR25 guide)."


def lookup_head_and_location(q):
    q = re.sub(r"\bh o d\b", "hod", q)
    q = re.sub(r"\bc s e\b", "cse", q)
    q = re.sub(r"\b(?:head of (?:the )?department|department head)\b", "hod", q)
    if not (re.search(r"\bhod\b", q) and re.search(r"\b(where|location|located|block|building)\b", q)):
        return None
    if not re.search(r"\b(and|its|department|branch|who|name)\b", q):
        return None
    # A department's building is not automatically the HOD's office.
    q = re.sub(r"\b(?:where is it|where it is|where it)\b", "where", q)
    q = re.sub(r"\bcomputer science (?:and )?engineering\b", "cse", q)
    codes = {word.upper() for word in q.split() if word.upper() in excel.DEPARTMENTS}
    if len(codes) != 1:
        return None
    code = codes.pop()
    allowed = {
        "aitam", "also", "and", "at", "block", "branch", "building", "can",
        "department", "find", "give", "hod", "i", "in", "is", "its", "located",
        "location", "me", "name", "of", "please", "tell", "the", "what", "where",
        "which", "who",
    }
    if set(q.split()) - allowed - {code.lower()}:
        return None
    head = excel.hod_lookup(code)
    try:
        location = excel.department_location(code)
    except (OSError, BadZipFile, ValueError):
        location = None
    first = f"HOD of {head}" if head else f"I couldn't confirm the {code} HOD from Excel."
    second = (f"Department location: {location}" if location else
              f"I couldn't confirm the {code} department location from the Excel records.")
    return first + "\n" + second


def lookup_library(q):
    # A call number can identify a catalogue request even without "library".
    if not re.search(r"\b(?:books?|textbooks?|racks?|shel(?:f|ves)|call (?:numbers?|no))\b", q):
        return None
    if not re.search(r"\b(?:where|locate|find|location|racks?|shel(?:f|ves)|call (?:numbers?|no))\b", q):
        return None
    if re.search(r"\b(?:price|buy|order|online|recommend|borrow|return|issue|download|"
                 r"count|how many|opening|timings?|hours|due|renew|fine|author|isbn)\b", q):
        return None
    # Strip intent words, preserving the user's subject. Match the entire topic.
    topic = re.sub(r"\b(?:call (?:numbers?|no)|shel(?:f|ves)|rack(?:s)?|textbooks?|books?|"
                   r"where|what|which|is|are|the|a|an|this|these|those|their|its|it|them|"
                   r"and|also|in|at|on|to|from|with|of|for|can|could|would|do|i|we|you|"
                   r"tell|me|give|us|show|please|want|need|find|locate|location|located|"
                   r"available|kept|get|details|numbers?|aitam|central|college|library)\b", " ", q)
    topic = " ".join(topic.split())
    if not topic:
        return None
    topic = re.sub(r"\bpyton\b", "python", topic)
    topic = re.sub(r"\bprograming\b", "programming", topic)
    topic = re.sub(r"\bdbms\b", "database management systems", topic)
    exact, partial = {}, {}
    terms = set(topic.split())
    for _, row in excel.records("Library_Racks"):
        title = excel.value(row, *excel.BOOK_TITLE_KEYS)
        subject = excel.value(row, *excel.SUBJECT_KEYS)
        if not terms.issubset(excel.norm(title + " " + subject).split()):
            continue
        rack = excel.value(row, *excel.RACK_KEYS)
        call = excel.value(row, *excel.CALL_KEYS)
        if rack or call:
            hits = exact if excel.norm(title) == topic else partial
            hits.setdefault((title or subject, call), {})[rack] = None
    matches = exact or partial
    if not matches:
        return "I couldn't find a matching rack or call number in Library_Racks.xlsx."
    if len(matches) > 12:
        return f"Library_Racks.xlsx has {len(matches)} matching records. Please give a more specific title."
    output = []
    for (name, call), racks in matches.items():
        places = ", ".join(r for r in racks if r) or "not recorded"
        output.append(f"{name} | Rack: {places} | Call number: {call or 'not recorded'}")
    return "\n".join(output) + "\nSource: Library_Racks.xlsx"


def lookup_admissions(q):
    if not re.search(r"\b(?:admissions?|admit|counselling|counseling|reporting|joining)\b", q):
        return None
    # Specialized routes and individual deadlines are outside the general checklist.
    if re.search(r"\b(?:management|nri|category b|cat b|spot|lateral|cutoff|ranks?|fee|fees|"
                 r"scholarships?|eligibility|hostels?|contact|location|phone|office hours)\b", q):
        return None
    wants_docs = re.search(r"\b(?:documents?|certificates?|checklist|papers?|proofs?|bring|carry)\b", q)
    wants_steps = re.search(r"\b(?:procedure|process|steps?|apply|applying|how to join|how do i join)\b", q)
    if not (wants_docs or wants_steps):
        return None
    for folder in (DOCUMENTS,):
        try:
            rows = paragraphs("Admissions.docx", folder)
        except READ_ERRORS:
            continue
        process = section(rows,r"counsell?ing.*reporting",include_subheadings=False)
        steps=[re.sub(r"^\d+\.\s*","",t) for _,t in process if re.match(r"^\d+\.",t)]
        found=False
        notes=[]
        docs=[]
        for style,t in rows:
            if style.startswith("Heading"):
                if found:break
                found=bool(re.search("bring.*admission|document.*checklist|required documents",t,re.I))
            elif found and style=="List Bullet":docs.append(t)
            elif found and style=="Normal" and not re.match("AITAM Student Admissions",t):notes.append(t)
        if (not wants_steps or steps) and (not wants_docs or docs):
            break
    else:
        return "I could not verify the requested section in Admissions.docx."
    output = []
    if wants_steps:
        output.append("Counselling and reporting\n" + numbered(steps))
    if wants_docs:
        output.append("Reporting documents\n" + (notes[0] + "\n" if notes else "") + numbered(docs))
        output.extend(notes[1:])
    source = "lookup_sources/Admissions.docx" if folder == BACKUP else "Admissions.docx"
    return "\n\n".join(output) + f"\nSource: {source}"


def lookup_attendance(q):
    if not re.search(r"\b(?:attendance|condonation|condone|condoned)\b", q):
        return None
    if re.search(r"\b(?:hostels?|faculty|staff|calculate|calculator|classes to attend|"
                 r"ar ?(?!23\b)\d+|m ?tech|mba|mca|diploma|lateral)\b", q):
        return None
    if not re.search(r"\b(?:ar ?23|aggregate|b ?tech|aitam|condon\w*|shortage|below|minimum|"
                     r"exams?|eligible|eligibility|semester|percentage|require\w*|less than)\b", q):
        return None
    rules = section(paragraphs("Academic_Regulations.docx"), r"\battendance\b.*condon")
    if not rules or not any("AR23" in text for _, text in rules):
        return "I couldn't verify the AR23 attendance section in Academic_Regulations.docx."
    return "\n".join("- " + text for _, text in rules) + "\nSource: Academic_Regulations.docx"


def lookup_hostels(q):
    if not (re.search(r"\bhostels?\b", q) and re.search(r"\bboys?\b", q)
            and re.search(r"\bgirls?\b", q) and
            re.search(r"\b(?:compare|differences?|facilities|amenities|differ|vs|versus)\b", q)):
        return None
    if re.search(r"\b(?:cost|fees?|rates?|charges?|warden|contacts?|capacity|beds)\b", q):
        return None
    rows = paragraphs("Hostels.docx")
    rooms = section(rows, r"room sharing|amenities", 2)
    access = section(rows, r"entry.*library|library access", 2)
    if rooms and access:
        return ("Shared hostel facilities\n" + "\n".join(text for _, text in rooms) +
                "\n\nLibrary access\n" + "\n".join(text for _, text in access) +
                "\nSource: Hostels.docx")
    return None


def _record_section(filename, title, level=1, *, nested=True):
    entries = section(paragraphs(filename), title, level, include_subheadings=nested)
    if entries:
        return "\n".join(text for _, text in entries) + f"\nSource: {filename}"
    return None


def _branch_text(q):
    q = re.sub(r"\b(?:is it|it is|where it|its)\b", " ", q)
    for code, aliases in excel.DEPARTMENTS.items():
        for alias in sorted(aliases, key=len, reverse=True):
            if " " in alias:
                q = re.sub(r"\b" + re.escape(alias) + r"\b", code.lower(), q)
    return q


def _branches(q):
    return list(dict.fromkeys(w.upper() for w in q.split() if w.upper() in excel.DEPARTMENTS))


def department_directory(q):
    if not (re.search(r"\b(?:hods?|heads?)\b", q)
            and re.search(r"\b(?:all|each|every|department wise|directory|list)\b", q)):
        return None
    if _branches(_branch_text(q)) or re.search(r"\b(?:email|mobile|phone|contact|salary|address)\b", q):
        return None
    directory = {}
    for sheet, row in excel.records("Departments"):
        if excel.norm(sheet) != "departments":
            continue
        code = excel.value(row, "Code", "Department Code", "Branch Code")
        label = excel.value(row, "Department", "Department Name", "Branch")
        if not code and not label:
            continue
        key = f"{code} ({label})" if code and label else code or label
        heads = directory.setdefault(key, {})
        name = excel.value(row, *excel.HOD_KEYS)
        if name:
            heads[excel.person_key(name)] = name
    if not directory:
        return "I couldn't find the department directory in Departments.xlsx."
    lines = [f"{len(directory)} department entries and their listed HODs"]
    for key, heads in directory.items():
        lines.append(key + " — " + (", ".join(heads.values()) or "HOD not listed"))
    return "\n".join(lines + ["Source: Departments.xlsx"])


def faculty_summary(q):
    if not re.search(excel.FACULTY_RE, q):
        return None
    if re.search(r"\b(?:hods?|principal|intake|seats?|salary|age|experience|gender|phone|"
                 r"email|contact|research|permanent|visiting|without|not|excluding|except|"
                 r"subjects?|courses?|students?|publications?|joining)\b", q):
        return None
    branches = _branches(_branch_text(q))
    percent = bool(re.search(r"\b(?:percent|percentage|proportion|fraction|share)\b", q))
    total = bool(re.search(r"\b(?:combined|together|total|sum)\b", q))
    high = bool(re.search(r"\b(?:most|highest|largest|maximum|greatest)\b", q))
    low = bool(re.search(r"\b(?:fewest|least|lowest|smallest|minimum)\b", q))
    rank = high or low
    if not (rank or percent or total):
        return None
    if not branches and not re.search(r"\b(?:aitam|college|campus|departments?|branches|overall)\b", q):
        return None
    role = excel.role_filter(q)
    degree = excel.degree_filter(q)
    if percent and not degree:
        return "Please specify the qualification to count for the percentage."
    if not branches and re.search(r"\b(?:engineering|technical|non technical)\b", q):
        return "Please specify the department codes to include."
    # Only the roster is counted. Appointment history and profile notes may repeat names.
    roster, qualified, incomplete = {}, {}, {}
    for sheet, row in excel.records("Faculty"):
        if excel.norm(sheet) != "faculty":
            continue
        code = excel.value(row, "Department", "Department Code", "Branch", "Code")
        branch = excel.row_department(sheet, row) or code.upper()
        if not branch or (branches and branch not in branches):
            continue
        name = excel.person_key(excel.value(row, *excel.NAME_KEYS, "Name & Qualification", "Faculty"))
        if not name:
            continue
        title = excel.value(row, *excel.ROLE_KEYS)
        qual = excel.value(row, *excel.QUAL_KEYS)
        if role and title and not excel.role_matches(title, role):
            continue
        people = roster.setdefault(branch, set())
        hits = qualified.setdefault(branch, set())
        missing = incomplete.setdefault(branch, set())
        if role and not title:
            missing.add(name)
            continue
        people.add(name)
        if degree and not qual:
            missing.add(name)
        elif not degree or excel.degree_matches(qual, degree):
            hits.add(name)
    if not roster or any(b not in roster for b in branches):
        return "I couldn't verify the requested departments in the Faculty.xlsx roster."
    if any(incomplete[b] - qualified[b] or not roster[b] for b in roster):
        return "Missing designations or qualifications prevent a reliable calculation from Faculty.xlsx."
    label = (role or "Faculty") + (" with " + degree if degree else "")
    def rate(n, base):
        value = f"{100 * n / base:.2f}".rstrip("0").rstrip(".")
        return f"{n} of {base} ({value}%)"
    def result(b):
        n = len(qualified[b])
        return b + ": " + (rate(n, len(roster[b])) if percent else str(n))
    lines = [label + " | Distinct listed names"]
    if rank:
        scores = {b: len(qualified[b]) / (len(roster[b]) if percent else 1) for b in roster}
        for enabled, fn, title in [(high, max, "Highest"), (low, min, "Lowest")]:
            if enabled:
                best = fn(scores.values())
                lines.append(title + " — " + ", ".join(result(b) for b in scores if scores[b] == best))
        lines.append(f"Compared {len(scores)} departments with listed records.")
    else:
        if branches:
            lines.extend(result(b) for b in branches)
        if not branches or (total and len(branches) > 1):
            unique = set().union(*qualified.values())
            everyone = set().union(*roster.values())
            lines.append("Combined distinct names: " + (rate(len(unique), len(everyone)) if percent else str(len(unique))))
    if role == "Professor":
        lines.append("Assistant and associate professors are excluded.")
    return "\n".join(lines + ["Source: Faculty.xlsx"])


def compare_faculty(q):
    """Compare distinct listed names. Unknown data must not become a zero."""
    if not re.search(excel.FACULTY_RE, q) or not re.search(
            r"\b(compare|comparison|versus|vs|more|most|higher|highest|largest|greater|"
            r"less|fewer|fewest|lower|lowest|smaller|strength|difference)\b", q):
        return None
    if re.search(r"\b(hods?|intake|salary|age|gender|experience|research|publications?|joining|"
                 r"permanent|temporary|visiting|without|not|except|at least|more than \d+|"
                 r"less than \d+|percentage|ratio|email|contact|phone|subjects?|courses?)\b", q):
        return None
    branches = _branches(_branch_text(q))
    if len(branches) < 2:
        return None
    role, degree = excel.role_filter(q), excel.degree_filter(q)
    found = {b: set() for b in branches}
    unknown = {b: set() for b in branches}
    for sheet, row in excel.records("Faculty"):
        branch = excel.row_department(sheet, row)
        if branch not in found:
            continue
        name = excel.person_key(excel.value(row, *excel.NAME_KEYS, "Name & Qualification", "Faculty"))
        if not name:
            continue
        title = excel.value(row, *excel.ROLE_KEYS)
        qual = excel.value(row, *excel.QUAL_KEYS)
        if role and title and not excel.role_matches(title, role):
            continue
        if degree and qual and not excel.degree_matches(qual, degree):
            continue
        if (role and not title) or (degree and not qual):
            unknown[branch].add(name)
        else:
            found[branch].add(name)
    counts = {b: len(found[b]) for b in branches}
    lines = [(role or "Faculty") + (" with " + degree if degree else "") + " | Distinct listed names"]
    for b in branches:
        lines.append(f"{b}: {counts[b]}" if counts[b] else f"{b}: no confirmed matches")
    if not all(counts.values()) or any(unknown[b] - found[b] for b in branches):
        lines.append("The available records are insufficient for a reliable ranking.")
    elif len(branches) == 2:
        high, low = sorted(branches, key=counts.get, reverse=True)
        diff = counts[high] - counts[low]
        if not diff:
            lines.append("Both departments have the same count.")
        elif re.search(r"\b(less|fewer|fewest|lower|lowest|smaller)\b", q):
            lines.append(f"{low} has {diff} fewer than {high}.")
        else:
            lines.append(f"{high} has {diff} more than {low}.")
    else:
        for label, n in [("Highest", max(counts.values())), ("Lowest", min(counts.values()))]:
            lines.append(label + ": " + ", ".join(b for b in branches if counts[b] == n))
    if role == "Professor":
        lines.append("Assistant and associate professors are excluded.")
    return "\n".join(lines + ["Source: Faculty.xlsx"])


def _department_tasks(q):
    """Keep branch lists together, then bind each requested field to its branch."""
    if re.search(r"\b(?:phone|contact|mobile|address|email|age|salary|income|password|"
                 r"experience|joining|without|except|excluding|not|vice principal|former)\b", q):
        return []
    q = re.sub(r"\b(?:head of (?:the )?department|department heads?|h o d)\b", "hod", q)
    q = _branch_text(q)
    branches = _branches(q)
    roles = dict.fromkeys(re.findall(r"\b(?:principal|chairman|director)\b", q))
    tasks = [(role.title(), excel.management_lookup, (role,)) for role in roles]
    if not branches:
        return tasks
    if re.search(r"\bhods?\b", q) and re.search(r"\b(?:location|where|located|block|building|office)\b", q):
        return []  # Preserve the existing HOD and location handler.
    # A conjunction separating two branch names is not a new request.
    chunks = re.split(r"\b(?:and|also|plus)\s+(?=(?:what|who|how|give|show|tell|which|"
                      r"(?:the )?(?:seat|intake|hod|faculty count|number of|principal))\b)", q)
    for part in chunks:
        selected = _branches(part) or branches
        for branch in selected:
            if re.search(r"\bhods?\b", part):
                tasks.append((f"{branch} HOD", excel.hod_lookup, (branch,)))
            if re.search(r"\b(?:intake|seats?)\b", part) and not re.search(r"\b(?:m tech|lateral|quota|vacant)\b", q):
                tasks.append((f"{branch} B.Tech intake", excel.intake_lookup, (branch.lower(),)))
            if re.search(excel.COUNT_RE, part) and re.search(excel.FACULTY_RE, part):
                # Apply role and qualification filters independently to each department.
                tokens = [w for w in part.split() if w.upper() not in excel.DEPARTMENTS]
                query = " ".join([branch.lower()] + tokens)
                tasks.append((f"{branch} faculty count", excel.filtered_faculty, (query,)))
    return list(dict.fromkeys(tasks))


def lookup_multiple(q):
    """Resolve supported parts independently so one failed source can't erase another."""
    jobs = []
    if (re.search(r"\badmissions?\b", q) and re.search(r"\b(?:where|location|located|block|building)\b", q)
            and re.search(r"\b(?:cell|office|department)\b", q)
            and re.search(r"\b(?:procedure|process|steps|apply|documents?|checklist)\b", q)):
        jobs.extend([
            ("Admissions", lookup_admissions, (q,)),
            ("Admissions location", excel.block_lookup_v4, ("admissions cell",)),
        ])
    elif (re.search(r"\bhostels?\b", q) and re.search(r"\b(?:facilities|amenities|rooms?|accommodation)\b", q)
          and re.search(r"\b(?:fees?|charges?|costs?|rates?|rent|tariff)\b", q)):
        jobs.extend([
            ("Hostel facilities", _record_section, ("Hostels.docx", r"room sharing|amenities", 2)),
            ("Hostel charges", _record_section, ("Hostels.docx", r"hostel (?:charges|fees|costs)")),
        ])
    elif (re.search(r"\blibrary\b", q) and re.search(r"\b(?:timings?|hours|open|close|opening|closing)\b", q)
          and re.search(r"\b(?:books?|racks?|shelves|shelf|call number)\b", q)):
        book = re.sub(r"\b(?:timings?|hours|open|close|opening|closing|time|does|when|working|days)\b", " ", q)
        book = " ".join(book.split())
        jobs.extend([
            ("Library hours", _record_section, ("Library.docx", r"opening hours|library timings")),
            ("Book location", lookup_library, (book,)),
        ])
    elif (re.search(r"\b(?:attendance|condonation)\b", q) and re.search(r"\b(?:pass|passing)\b", q)
          and not re.search(r"\b(?:ar ?(?!23\b)\d+|m ?tech|mba|mca|diploma|lateral)\b", q)):
        jobs.extend([
            ("Attendance", lookup_attendance, (q,)),
            ("General pass criteria (not verified as AR23-specific)", _general_marks, ()),
        ])
    else:
        jobs = _department_tasks(q)
    if len(jobs) < 2:
        return None
    responses = []
    for label, function, args in jobs:
        try:
            value = function(*args)
        except READ_ERRORS as error:
            value = f"Could not read the local data ({type(error).__name__})."
        if not value:
            value = "I couldn't confirm this part from the available records."
        if value.startswith(label + ":"):
            responses.append(value)
        else:
            responses.append(label + "\n" + value)
    return "\n\n".join(responses)


def _general_marks():
    return _record_section("Academic_Regulations.docx", r"pass(?:ing)? marks", nested=False)


def direct_answer(question, calendar=True):
    q = excel.norm(question)
    try:
        directory = department_directory(q)
    except READ_ERRORS:
        return "Could not read Departments.xlsx. Check the documents folder."
    if directory:
        return directory
    try:
        comparison = faculty_summary(q) or compare_faculty(q)
    except READ_ERRORS:
        return "Could not read Faculty.xlsx. Check the documents folder."
    if comparison:
        return comparison
    combined = lookup_multiple(q)
    if combined:
        return combined
    for lookup, source in (
        (lookup_head_and_location, "Departments.xlsx and Blocks.xlsx"),
        (lookup_subjects, "Syllabus.docx"),
        (lookup_library, "Library_Racks.xlsx"),
        (lookup_attendance, "Academic_Regulations.docx"),
        (lookup_admissions, "Admissions.docx"),
        (lookup_hostels, "Hostels.docx"),
    ):
        try:
            answer = lookup(q)
        except READ_ERRORS as error:
            return f"Could not read {source} ({type(error).__name__}). Check the documents folder."
        if answer:
            return answer
    if not calendar: return None
    result = calendar_reply(question)
    return result[0] if result else None


