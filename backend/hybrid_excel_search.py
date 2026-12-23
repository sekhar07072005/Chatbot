"""Offline direct lookups for the AITAM hybrid workbooks.
Read source workbooks without modifying them."""
from layout import EXCEL
from functools import lru_cache
from itertools import chain, islice
import re
from openpyxl import load_workbook

DOCUMENTS = EXCEL
BOOKS = ("Faculty", "Departments", "Library_Racks", "Transport",
         "Blocks", "Calendar", "Management")

def norm(value):
    return " ".join(re.findall(r"[a-z0-9]+", str(value).lower().replace("&", " and ")))

def contains(text, term):
    return bool(term) and f" {term} " in f" {text} "

# Recognize common headings even when a worksheet starts with a title.
DEPT_KEYS = ("Department", "Department Name", "Branch", "Branch Name",
             "Department Code", "Branch Code", "Code", "Dept", "Dept Name",
             "Department / Branch", "Branch / Department", "Program", "Programme")
HOD_KEYS = ("HOD Name", "HOD", "Head of Department (HOD)", "Head of Department",
            "Head of the Department", "Head of the Department (HOD)",
            "Name of HOD", "Name of the HOD", "Department Head", "HoD / In-charge",
            "Head of Dept", "HOD / Head", "Head of Department Name", "HOD / Department Head",
            "HOD Full Name", "Head Name", "Name of Head", "Current HOD", "Head of Department / HOD")
NAME_KEYS = ("Name", "Faculty Name", "Name of Faculty", "Staff Name", "Full Name",
             "Name of the Faculty", "Name of Staff", "Officer Name")
ROLE_KEYS = ("Designation", "Designation / Role", "Role / Designation",
             "Role", "Position", "Post", "Office / Designation")

def header_score(row):
    keys = {norm(v) for v in row if v is not None}
    recognized = {norm(v) for v in (*DEPT_KEYS, *HOD_KEYS, *NAME_KEYS, *ROLE_KEYS,
        "Qualification", "Date of Joining", "Email", "Official Email",
        "Bus No.", "Bus Number", "Route", "Route / Corridor", "Book Title",
        "Rack Number", "Call Number", "Block", "Floor", "Room Number", "Place",
        "Date", "Event", "Festival", "Information", "Source status",
        "Seat Intake", "Sanctioned Intake", *BOOK_TITLE_KEYS, *RACK_KEYS, *CALL_KEYS, *PLACE_KEYS, *BLOCK_KEYS, *FLOOR_KEYS, *ROOM_KEYS, *SUBJECT_KEYS)}
    return len(keys & recognized)

def sheet_data(sheet):
    rows = iter(sheet.values)
    preview = list(islice(rows, 20))
    if not preview:
        return (), iter(())
    # Keep the first recognizable heading row, not a later data row.
    idx = next((i for i, r in enumerate(preview) if header_score(r) >= 2),
               next((i for i, r in enumerate(preview) if any(v is not None for v in r)), 0))
    return preview[idx], chain(preview[idx+1:], rows)

@lru_cache(maxsize=32)
def load_rows(path, modified, size):
    wb = load_workbook(path, read_only=True, data_only=True)
    records = []
    try:
        for sheet in wb:
            if norm(sheet.title) in ("source notes", "review", "links"):
                continue
            headers, rows = sheet_data(sheet)
            for row in rows:
                data = {norm(k): str(v).strip() for k, v in zip(headers, row)
                        if k is not None and v is not None and str(v).strip()}
                if data:
                    records.append((sheet.title, data))
    finally:
        wb.close()
    return records

def records(book):
    path = DOCUMENTS / (book + ".xlsx")
    stat = path.stat()
    return load_rows(path, stat.st_mtime_ns, stat.st_size)

def value(row, *keys):
    return next((row[norm(k)] for k in keys if norm(k) in row), "")

def result(book, matches):
    items = list(dict.fromkeys(matches))
    if not items:
        return None
    return " | ".join(items) + f" (Source: {book}.xlsx)"

# Match the department as a whole; plain CSE must not select CSE-AIML/DS.
DEPARTMENTS = {
    "CSM": ("csm", "aiml", "ai ml", "ai and ml", "ai machine learning",
            "ai and machine learning", "artificial intelligence and machine learning",
            "artificial intelligence machine learning"),
    "CSD": ("csd", "data science", "cse ds"),
    "CSC": ("csc", "cyber security", "cybersecurity", "cse cs"),
    "CSE": ("cse", "computer science and engineering", "computer science engineering"),
    "IT": ("information technology", "it"),
    "ECE": ("ece", "electronics and communication engineering",
            "electronics and communication"),
    "EEE": ("eee", "electrical and electronics engineering", "electrical and electronics"),
    "MECH": ("mech", "mechanical", "mechanical engineering"),
    "CIVIL": ("civil", "civil engineering"),
    "MBA": ("mba", "bba", "management studies"),
    "MCA": ("mca", "bca", "computer applications"),
    "BSH": ("bsh", "bs h", "basic sciences and humanities", "basic sciences humanities"),
}

def department_code(text):
    text = norm(text).replace("c s e", "cse")
    text = re.sub(r"\b(?:hod|head of the department|head of department)\b", " ", text)
    # Prioritize specialized branches, then full names/codes.
    for code, aliases in DEPARTMENTS.items():
        if any(contains(text, alias) for alias in aliases):
            return code
    return ""

def hod_lookup(q):
    # Remove question filler, especially "it" in "what is it".
    target = department_code(q)
    if not target:
        return None
    answers = []
    for book in ("Departments", "Faculty", "Management"):
        try:
            rows = records(book)
        except (OSError, ValueError):
            continue
        for sheet, row in rows:
            dept = value(row, *DEPT_KEYS)
            code = department_code(dept)
            if not code:
                code = department_code(value(row, "Department Code", "Branch Code", "Code"))
            if not code:
                code = department_code(sheet)
            if code != target:
                continue
            name = value(row, *HOD_KEYS)
            # A recognized HOD designation + person name is also a valid record.
            role = norm(value(row, *ROLE_KEYS))
            if not name or norm(name) in ("yes", "no", "hod", "head of department"):
                if contains(role, "hod") or "head of department" in role or "head of the department" in role:
                    name = value(row, *NAME_KEYS)
                else:
                    name = ""
            if name:
                answers.append((book, name))
        if answers:
            # Keep different recorded names visible; merge duplicates where the
            # only difference is a parenthesized qualification at the end.
            found = {}
            for _, name in answers:
                key = norm(re.sub(r"\s*\([^)]*\)\s*$", "", name))
                found.setdefault(key, name)
                if len(name) < len(found[key]):
                    found[key] = name
            return result(book, [target + ": " + n for n in found.values()])
    return None

def show_headers(book):
    path = DOCUMENTS / (book + ".xlsx")
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet in wb:
            if norm(sheet.title) in ("source notes", "review", "links"):
                continue
            headers, _ = sheet_data(sheet)
            print(sheet.title + ": " + " | ".join(str(v) for v in headers if v is not None))
    finally:
        wb.close()


BOOK_TITLE_KEYS = ("Book Title", "Title", "Title of Book", "Book Name", "Name of Book",
                   "Title of the Book", "Book / Subject", "Book Title / Subject", "Title of Books",
                   "Book Titles", "Title of the Books", "Book", "Book / Topic")
RACK_KEYS = ("Rack Number", "Rack No", "Rack", "Rack ID", "Rack Location", "Shelf Number",
             "Rack / Shelf", "Rack No / Shelf", "Rack No.", "Rack No / Location", "Shelf / Rack",
             "Rack No and Shelf", "Rack / Shelf Number", "Rack Reference")
CALL_KEYS = ("Call Number", "Call No", "Call No.", "Classification Number", "Class No", "Call No / Class No")
PLACE_KEYS = ("Place", "Place Name", "Location Name", "Facility", "Facility Name", "Office",
              "Office Name", "Room Name", "Lab Name", "Laboratory", "Department", "Area",
              "Section", "Name", "Department / Office", "Office / Facility", "Office / Department",
              "Room / Facility", "Room / Office", "Facility / Department", "Department / Facility",
              "Office / Section", "Facility / Room", "Room / Place", "Building / Facility")
BLOCK_KEYS = ("Block", "Block Name", "Building", "Building Name", "Building / Block",
              "Block / Building", "Block Number", "Block No", "Block Location")
FLOOR_KEYS = ("Floor", "Floor Number", "Floor No", "Level")
ROOM_KEYS = ("Room Number", "Room No", "Room", "Room / Lab No", "Room ID")
SUBJECT_KEYS = ("Subject", "Category", "Subject / Category", "Topic", "Book Category")
def person_key(s):
    return norm(re.sub(r"^(?:(?:dr|mr|mrs|ms|sri|smt|prof)\.?\s*)+", "", s, flags=re.I))

def faculty_count(q):
    target = department_code(re.sub(r"\b(?:how many|number of|count of|total|faculty members|faculty|staff|teachers|teaching|in|are|there|department|of)\b", " ", q))
    found = set()
    unassigned = 0
    for sheet, row in records("Faculty"):
        name = value(row, *NAME_KEYS, "Name & Qualification", "Faculty")
        if not name:
            continue
        dept = value(row, *DEPT_KEYS)
        code = department_code(dept) if dept else department_code(sheet)
        if not code:
            unassigned += 1
        if target and code != target:
            continue
        if not target and re.search(r"\b(?:in|of|for|from)\b", q) and not re.search(r"\b(?:college|aitam|all|the faculty|faculty members|teaching staff)\b", q):
            return None
        if person_key(name):
            found.add(person_key(name))
    if not found:
        return None
    label = target + ": " if target else ""
    note = f"; {unassigned} named rows lack a recognized department, so the department count may be incomplete" if target and unassigned else ""
    return result("Faculty", [f"{label}{len(found)} distinct listed faculty names{note}"])

def library_lookup(q):
    # Require a requested book/topic; do not pick an unrelated title.
    topic = re.sub(r"\b(?:where|which|what|are|is|the|a|an|of|for|can|i|find|locate|available|located|books?|library|rack|racks|shelf|shelves|number|call|location|in|on|please|tell|me|kept|get)\b", " ", q)
    topic = " ".join(topic.split())
    if not topic:
        return None
    hits=[]
    for sheet,row in records("Library_Racks"):
        title=value(row,*BOOK_TITLE_KEYS)
        subject=value(row,*SUBJECT_KEYS)
        rack=value(row,*RACK_KEYS)
        call=value(row,*CALL_KEYS)
        if not rack and not call:
            continue
        combined=norm(title+" "+subject)
        if not all(contains(combined,t) for t in topic.split()):
            continue
        if "call number" in q:
            if not call: continue
            ans=(title or subject)+": Call number "+call
        else:
            if not rack: continue
            ans=(title or subject)+": Rack "+rack
            if call: ans+="; Call number "+call
        hits.append(ans)
    return result("Library_Racks",hits)

def block_lookup(q):
    topic=re.sub(r"\b(?:where|which|what|is|are|the|a|an|can|i|find|locate|located|location|please|tell|me|floor|block|building|room|number|in|of|on)\b"," ",q)
    topic=" ".join(topic.split())
    if not topic: return None
    hits=[]
    for sheet,row in records("Blocks"):
        place=value(row,*PLACE_KEYS)
        block=value(row,*BLOCK_KEYS)
        floor=value(row,*FLOOR_KEYS)
        room=value(row,*ROOM_KEYS)
        location=value(row,"Location","Campus Location","Exact Location")
        if not place and location and (block or floor or room):
            place=location
            location=""
        if not place or not any((block,floor,room,location)):
            continue
        words=norm(place)
        # Accept admission/admissions as equivalent.
        words=re.sub(r"\badmissions\b","admission",words)
        key=re.sub(r"\badmissions\b","admission",topic)
        if not all(contains(words,t) for t in key.split()):
            continue
        details=[block, "Floor: "+floor if floor else "", "Room: "+room if room else "",location]
        hits.append(place+": "+", ".join(dict.fromkeys(x for x in details if x)))
    return result("Blocks",hits)

def management_lookup(q):
    role=next(role for role in ("principal","director","chairman") if contains(q,role))
    exact=[]
    other=[]
    for _,row in records("Management"):
        title=value(row,*ROLE_KEYS,"Wing / Office","Office / Designation")
        name=value(row,*NAME_KEYS,"Name & Qualification","Officer Name","Person Name")
        if not name or not contains(norm(title),role): continue
        pair=(title,name)
        if norm(title) in (role,role+" aitam","aitam "+role):
            exact.append(pair)
        elif role=="principal" and "ex officio" in norm(title):
            other.append(pair)
        elif role=="chairman" and "chairman" == norm(title).split()[0]:
            other.append(pair)
    # For a plain leadership question, do not mix in specialist directors.
    selected=exact or other
    seen={}
    for title,name in selected:
        key=norm(name)
        # A repeated person may have qualifications appended after a comma.
        base=norm(name.split(",")[0])
        if base not in seen or len(name)<len(seen[base]):
            seen[base]=name
    return result("Management",[role.title()+": "+n for n in seen.values()])


# Version 4: targeted natural-language patterns, filtering, count operations,
# and conservative multi-part answers. Unhandled intents return None.
QUAL_KEYS = ("Qualification", "Qualifications", "Educational Qualification",
             "Highest Qualification", "Academic Qualification", "Degree")
INTAKE_KEYS = ("Seat Intake", "Sanctioned Intake", "B.Tech seats", "Intake",
               "B.Tech Intake", "Regular Intake", "Regular Seats", "Approved Intake")
LOCATION_KEYS = ("Location", "Department Location", "Campus Location",
                 "Block", "Building", "Block / Building", "Building / Block")
COUNT_RE = r"\b(?:how many|number of|count of|count|total)\b"
LOCATION_RE = r"\b(?:where|location|located|building|block|floor|room)\b"
FACULTY_RE = r"\b(?:faculty|professors?|teachers?|teaching staff|lecturers?)\b"

def row_department(sheet, row):
    explicit = value(row, "Department Code", "Branch Code", "Code")
    if explicit and norm(explicit) in {norm(c) for c in DEPARTMENTS}:
        return department_code(explicit)
    dept = value(row, *DEPT_KEYS)
    return department_code(dept) or department_code(sheet)

def question_department(q):
    # Avoid the English pronoun "it" unless it looks like a department.
    clean = re.sub(r"\b(?:where is it|where it|is it|it is|find it|does it)\b", " ", q)
    return department_code(clean)

def degree_filter(q):
    if re.search(r"\b(?:ph d|phd|doctorate|doctoral)\b", q):
        return "Ph.D."
    if re.search(r"\b(?:m tech|mtech|master of technology)\b", q):
        return "M.Tech"
    if re.search(r"\b(?:b tech|btech|bachelor of technology)\b", q):
        return "B.Tech"
    return ""

def degree_matches(qualification, degree):
    qual = norm(qualification)
    if degree == "Ph.D.":
        # Do not treat an ongoing doctorate as a completed degree.
        if re.search(r"\b(?:pursuing|ongoing|registered|submitted|enrolled|scholar)\b", qual):
            return False
        return bool(re.search(r"\b(?:ph d|phd|doctorate|doctoral degree)\b", qual))
    if degree == "M.Tech":
        return bool(re.search(r"\b(?:m tech|mtech|master of technology)\b", qual))
    if degree == "B.Tech":
        return bool(re.search(r"\b(?:b tech|btech|bachelor of technology)\b", qual))
    return True

def role_filter(q):
    if re.search(r"\b(?:assistant|asst) prof(?:essor)?s?\b", q):
        return "Assistant Professor"
    if re.search(r"\b(?:associate|assoc) prof(?:essor)?s?\b", q):
        return "Associate Professor"
    if re.search(r"\bprofessors?\b", q):
        return "Professor"
    if re.search(r"\blecturers?\b", q):
        return "Lecturer"
    return ""

def role_matches(designation, role):
    s = norm(designation)
    if role == "Assistant Professor":
        return bool(re.search(r"\b(?:assistant|asst) prof(?:essor)?s?\b", s))
    if role == "Associate Professor":
        return bool(re.search(r"\b(?:associate|assoc) prof(?:essor)?s?\b", s))
    if role == "Professor":
        return bool(re.search(r"\bprof(?:essor)?\b", s)) and not (
            role_matches(designation, "Assistant Professor") or role_matches(designation, "Associate Professor"))
    return contains(s, norm(role)) if role else True

def filtered_faculty(q):
    target = question_department(q)
    degree, role = degree_filter(q), role_filter(q)
    count = bool(re.search(COUNT_RE, q))
    # Do not silently ignore other requested constraints.
    if re.search(r"\b(?:salary|experience|age|gender|joining|research|email|phone|publication|permanent|temporary|visiting|senior|junior|without|not|except|either|or|more than|less than|at least|at most|highest|lowest|compare)\b", q):
        return None
    if not target and re.search(r"\b(?:in|from|of)\s+(?:the\s+)?[a-z]+\s+department\b", q):
        return None
    if not target and re.search(r"\b(?:in|from|of)\s+[a-z]+$", q) and not re.search(r"\b(?:aitam|college|institution|qualification|faculty|professors|teachers|ph d|m tech|b tech)$", q):
        return None
    # Only count/list if that is the requested operation.
    if not (count or re.search(r"\b(?:list|show|give|who are|names)\b", q)):
        return None
    people = {}
    missing = set()
    unmatched_departments = set()
    for sheet, row in records("Faculty"):
        name = value(row, *NAME_KEYS, "Name & Qualification", "Faculty")
        if not name:
            continue
        code = row_department(sheet, row)
        k = person_key(name)
        if not k:
            continue
        if target and not code:
            unmatched_departments.add(k)
        if target and code != target:
            continue
        desig = value(row, *ROLE_KEYS)
        qual = value(row, *QUAL_KEYS)
        if (role and not desig) or (degree and not qual):
            missing.add(k)
            continue
        if role and not role_matches(desig, role):
            continue
        if degree and not degree_matches(qual, degree):
            continue
        details = [name, desig, qual]
        people.setdefault(k, " — ".join(x for x in details if x))
    missing -= set(people)
    unmatched_departments -= set(people)
    if not people:
        # No match is not evidence of a zero count, especially in incomplete files.
        return None
    label = " ".join(x for x in (target, role, "with "+degree if degree else "") if x)
    if count:
        text = f"{label + ': ' if label else ''}{len(people)} distinct listed faculty names"
    else:
        text = f"{label + ': ' if label else ''}{len(people)} matching listed faculty names: " + "; ".join(people.values())
    notes = []
    if missing:
        notes.append(f"{len(missing)} named records lack a required designation or qualification")
    if unmatched_departments:
        notes.append(f"{len(unmatched_departments)} named records have an unrecognized department")
    if notes:
        text += ". Count/list may be incomplete: " + "; ".join(notes)
    return result("Faculty", [text])

def person_lookup(q):
    matches = []
    for _, row in records("Faculty"):
        name = value(row, *NAME_KEYS, "Faculty")
        key = person_key(name)
        if not key or not contains(q, key):
            continue
        fields = []
        if "qualification" in q or "qualified" in q or "degree" in q:
            qualification = value(row, *QUAL_KEYS)
            if qualification:
                fields.append("Qualification: " + qualification)
        if "designation" in q:
            designation = value(row, *ROLE_KEYS)
            if designation:
                fields.append("Designation: " + designation)
        if fields:
            matches.append(name + ": " + "; ".join(fields))
    return result("Faculty", matches)

def library_lookup_v4(q):
    topic = re.sub(r"\b(?:where|which|what|are|is|the|a|an|of|for|can|i|find|locate|available|located|books?|library|racks?|shelf|shelves|number|numbers|call|location|in|on|please|tell|me|give|show|and|kept|get|related|to)\b", " ", q)
    topic = " ".join(topic.split())
    # Small explicit spelling aliases; no uncontrolled fuzzy matching.
    topic = re.sub(r"\bpyton\b", "python", topic)
    topic = re.sub(r"\bprograming\b", "programming", topic)
    if not topic or re.search(r"\b(?:how many|count|list all|compare|borrow|issue|return)\b", q):
        return None
    wants_call = bool(re.search(r"\bcall numbers?\b", q))
    wants_rack = bool(re.search(r"\bracks?\b|\bshelf\b|\bwhere\b|\blocation\b", q))
    hits = []
    for _, row in records("Library_Racks"):
        title = value(row, *BOOK_TITLE_KEYS)
        subject = value(row, *SUBJECT_KEYS)
        rack, call = value(row, *RACK_KEYS), value(row, *CALL_KEYS)
        if not all(contains(norm(title+" "+subject), t) for t in topic.split()):
            continue
        fields=[]
        if wants_rack or not wants_call:
            if rack:
                fields.append("Rack " + rack)
            elif wants_call and call:
                fields.append("Rack not recorded")
        if wants_call or (not wants_call and rack):
            if call:
                fields.append("Call number " + call)
            elif wants_call and rack and wants_rack:
                fields.append("Call number not recorded")
        if fields:
            hits.append((title or subject) + ": " + "; ".join(fields))
    return result("Library_Racks", hits)

def place_text(s):
    s = norm(s)
    s = re.sub(r"\badmissions\b", "admission", s)
    s = re.sub(r"\badmission (?:office|cell|section|department)\b", "admission", s)
    s = re.sub(r"\blaborator(?:y|ies)\b", "lab", s)
    return s

def block_lookup_v4(q):
    topic = re.sub(r"\b(?:where|which|what|is|are|the|a|an|can|i|find|locate|located|location|please|tell|me|give|show|floor|block|building|room|number|in|of|on|and|it|its|does|belong|to)\b", " ", q)
    topic = place_text(topic)
    if not topic:
        return None
    hits = []
    for _, row in records("Blocks"):
        place = value(row, *PLACE_KEYS)
        block, floor, room = value(row, *BLOCK_KEYS), value(row, *FLOOR_KEYS), value(row, *ROOM_KEYS)
        location = value(row, "Location", "Campus Location", "Exact Location")
        if not place and location and (block or floor or room):
            place, location = location, ""
        if not place or not any((block, floor, room, location)):
            continue
        if not all(contains(place_text(place), t) for t in topic.split()):
            continue
        details = [block, "Floor: "+floor if floor else "", "Room: "+room if room else "", location]
        if "floor" in q and not floor and not re.search(r"\bfloor\b", norm(block+" "+location)):
            details.append("Floor not recorded")
        hits.append(place+": "+", ".join(dict.fromkeys(x for x in details if x)))
    return result("Blocks", hits)

def department_location(target):
    hits=[]
    for _,row in records("Departments"):
        if row_department("", row) != target:
            continue
        loc = value(row, *LOCATION_KEYS)
        if loc:
            hits.append(target + ": " + loc)
    if hits:
        return result("Departments", hits)
    hits=[]
    for _,row in records("Blocks"):
        place = value(row, *PLACE_KEYS)
        # Do not count a laboratory or an unrelated room as the department.
        if not place or question_department(place) != target:
            continue
        clean = norm(place)
        if re.search(r"\b(?:lab|laboratory|room|classroom|hod|faculty|office|library|seminar|research)\b", clean):
            continue
        block, floor = value(row, *BLOCK_KEYS), value(row, *FLOOR_KEYS)
        loc=value(row, "Location", "Campus Location", "Exact Location")
        details=[block, "Floor: "+floor if floor else "",loc]
        if any(details):
            hits.append(place+": "+", ".join(dict.fromkeys(x for x in details if x)))
    return result("Blocks", hits)

def intake_lookup(q):
    target=question_department(q)
    if not target or re.search(r"\b(?:compare|highest|lowest|total of|and|lateral|m tech|mtech|mba|mca|category)\b", q):
        return None
    hits=[]
    for sheet,row in records("Departments"):
        if row_department(sheet,row) != target:
            continue
        if value(row, "Specialization", "Parent Department"):
            continue
        amount=value(row,*INTAKE_KEYS)
        if amount:
            hits.append(f"{target}: {amount} listed seats")
    return result("Departments",hits)

def bus_lookup(q):
    if re.search(r"\b(?:timing|timings|time|driver|phone|contact|fare|fee|fees|stop|stops|distance|duration|capacity|not|except|compare)\b",q):
        return None
    matches=[]
    for _,row in records("Transport"):
        number = value(row, "Bus No.", "Bus Number", "Bus No", "Bus ID")
        route = value(row, "Route / Corridor", "Route", "Bus Route", "Route Name")
        route_key = norm(re.sub(r"\([^)]*\)", "", route))
        if number and route and (contains(q,"bus "+norm(number)) or
             contains(q,"bus number "+norm(number)) or (route_key and contains(q,route_key))):
            matches.append((number,route))
    if not matches:
        return None
    if re.search(COUNT_RE, q):
        ids={norm(n):n for n,_ in matches}
        return result("Transport",[f"{len(ids)} distinct listed buses matching the requested route. Bus numbers: "+", ".join(ids.values())])
    return result("Transport",["Bus "+n+": "+r for n,r in matches])

def search_excel(question):
    """Return a direct answer for supported queries, or None for fallback."""
    q = norm(question)
    for pattern, replacement in ((r"\bh o d\b","hod"), (r"\bc s e\b","cse"),
                                 (r"\be c e\b","ece"), (r"\be e e\b","eee"),
                                 (r"\bc s m\b","csm"), (r"\bc s d\b","csd")):
        q = re.sub(pattern,replacement,q)
    try:
        # Unsupported personal/private or unrelated details must not trigger a name lookup.
        if re.search(r"\b(?:salary|salaries|income|address|age|phone|mobile|password|email|experience|joining date)\b",q):
            return None
        target=question_department(q)
        hod_intent=bool(re.search(r"\b(?:hods?|head of (?:the )?department|department head|heads? the)\b",q))
        if hod_intent and target and re.search(LOCATION_RE,q):
            # Supported multi-part case; mark missing portion explicitly.
            head=hod_lookup(q)
            location=department_location(target)
            if head and location:
                return head+"; Department location: "+location
            # Let the eventual RAG fallback attempt the full question.
            return None
        if hod_intent:
            # Avoid returning a plain name if the user asks for additional facts.
            if re.search(r"\b(?:qualification|degree|count|how many|all|intake|seats|compare)\b",q):
                return None
            return hod_lookup(q)
        if re.search(FACULTY_RE,q) and (re.search(COUNT_RE,q) or re.search(r"\b(?:list|show|give|who are|names)\b",q)):
            return filtered_faculty(q)
        if re.search(r"\b(?:qualification|qualified|designation|degree)\b",q):
            return person_lookup(q)
        if re.search(r"\b(?:principal|director|chairman)\b",q) or re.search(r"\bhead of (?:our|the) (?:institution|college)\b",q):
            if re.search(r"\b(?:where|when|why|how many|list|all|contact|department|and|compare|responsibilities|duties)\b",q):
                return None
            if re.search(r"\bhead of (?:our|the) (?:institution|college)\b",q):
                q = "who is the principal"
            return management_lookup(q)
        if re.search(r"\b(?:book|books|rack|racks|shelf|call number)\b",q):
            return library_lookup_v4(q)
        if re.search(r"\b(?:bus|buses)\b",q):
            return bus_lookup(q)
        if re.search(r"\b(?:intake|seats)\b",q):
            return intake_lookup(q)
        if re.search(LOCATION_RE,q):
            if target and re.search(r"\bdepartment\b",q) and not re.search(r"\b(?:lab|laboratory|office|cell|room|library)\b",q):
                return department_location(target)
            return block_lookup_v4(q)
    except (OSError, ValueError):
        return None
    return None

def check():
    for book in BOOKS:
        try:
            count = len(records(book))
            print(f"{book}.xlsx: {count} structured rows" +
                  (" (no structured data yet)" if not count else ""))
        except Exception as error:
            print(f"{book}.xlsx: ERROR - {error}")

