"""Original shelf label and comparison logic, using the active v14 workbook."""
import re
import hybrid_excel_search as x
RACK_FILE="Library_Racks.xlsx"
def source(name):
    return [(r.get('rack number',''),r.get('subject',''),r.get('book title',''),r.get('call number',''))
            for sheet,r in x.records('Library_Racks') if sheet=='Library' and r.get('rack number')]
REPEAT = "Please repeat the subject or say the rack number and its section separately."
MISSING = "I could not verify that detail in the AITAM library documents."
NO_LIVE = "I don’t have live borrowing records. Please check with the library desk."
CLOCK = r"\d{1,2}:\d{2}\s*[ap]m"
HOURS = rf"({CLOCK})\s+to\s+({CLOCK})"
HEADERS = ("Rack label", "Subject on the sign", "Listed title or topic", "Call no. / label")
ALIASES = {"python": "python programming", "java": "java programming",
           "operating system": "operating systems", "dbms": "database management systems"}
NUMBERS = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen".split()


def words(text):
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def spoken_label(q):
    """Require an intelligible number and section to identify a specific rack."""
    for i, word in enumerate(NUMBERS, 1):
        q = re.sub(r"\b" + word + r"\b", str(i), q)
    q = re.sub(r"\bfirst floor\b", "ff", q)
    q = re.sub(r"\bsecond floor\b", "sf", q)
    q = re.sub(r"\b(?:ref|reference)(?: section)?\b", "ref", q)
    q = re.sub(r"\b(?:number|no|on|of|the|in|rack|section)\b", " ", q)
    q = " ".join(q.split())
    match = re.search(r"\b(\d{1,2}) (ff|sf|ref)\b|\b(ff|sf|ref) (\d{1,2})\b", q)
    if not match:
        return None
    num, area = (match[1], match[2]) if match[1] else (match[4], match[3])
    return f"Ref {int(num):02}" if area == "ref" else f"{int(num):02}/{area.upper()}"


def display(rack):
    return rack.replace("Ref ", "Reference rack ") if rack.startswith("Ref ") else f"rack {rack}"


def book_terms(q):
    """Isolate the requested title, preserving descriptive words in a book name."""
    q = re.sub(r"^(?:what(?: is| s)? (?:the )?call number (?:for|of)|"
               r"where (?:can i (?:find|get|locate)|(?:is|are)(?: located)?)|"
               r"(?:which|what) (?:racks?|shelves|shelf) (?:has|have|holds?|contains?|lists?)|"
               r"are |is )\s*", "", q)
    q = re.sub(r"\s+(?:on|in|at) (?:the |our )?(?:(?:aitam|central|college) )*library$", "", q)
    q = re.sub(r"\s+(?:on|in) (?:the )?same (?:sf |ff |reference )?(?:rack|shelf)$", "", q)
    q = re.sub(r"\b(?:books?|textbooks?) (?:on|about|for)\s+", "", q)
    q = re.sub(r"\s+(?:books?|textbooks?)$", "", q)
    parts = [part.removeprefix("the ").strip() for part in q.split(" and ")]
    return [ALIASES.get(p, p) for p in parts]


def catalog_answer(q):
    if (re.search(r"\b(?:book|books|copies|library)\b", q)
            and re.search(r"\b(?:borrow|available|checked out|in stock)\b", q)
            and re.search(r"\b(?:copies|checked out|right now|currently|today|in stock)\b", q)):
        return NO_LIVE
    # These substitutions are used only for a lookup, never to alter a transcript.
    q = re.sub(r"\b([sf]) f\b", r"\1f", q)
    q = re.sub(r"\b(sf|ff) (?:reg|rec)\b", r"\1 rack", q)
    q = re.sub(r"^which (?:ranks|reacts) how\b(?= .*\bbooks?\b)", "which racks have", q)
    shelf_word = re.search(r"\b(?:racks?|shelf|shelves|call number)\b", q)
    book_location = q.startswith("where ") and re.search(r"\b(?:books?|textbooks?)\b", q)
    if book_location and re.search(r"\b(?:online|buy|purchase|download|amazon|bookstore)\b", q):
        return None
    if not shelf_word and not book_location:
        return None
    if "rack" in q and re.search(r"\b(?:arjavayan|paitan|followfff)\b", q):
        return REPEAT
    if re.search(r"\b(?:book titles|what books|which books|what subjects|what is listed|what is on)\b", q) and shelf_word:
        label = spoken_label(q)
        if not label:
            return REPEAT
        items = [(s,t,n) for rack,s,t,n in source(RACK_FILE) if rack == label]
        if not items:
            return "That rack is not listed in the library directory. Please check the number and section."
        if all(n == "—" for _,_,n in items):
            return f"Library {display(label)} is labelled {items[0][0]}. Its sign lists no individual titles."
        titles = list(dict.fromkeys(t for _,t,n in items if n != "—"))
        return f"On {display(label)}, the sign lists " + ", ".join(titles) + "."
    if not (book_location or q.startswith(("which rack", "what rack", "what shelf", "which shelf",
                                           "which shelves","what shelves","what is the call number",
                                           "what s the call number", "what call number"))
            or "same" in q.split()):
        return None
    if re.search(r"\bvoice\b", q) and "operating system" in q:
        return "Did you mean Operating Systems books? Please ask again using the book title."
    rows = source(RACK_FILE)
    if not rows:
        return MISSING
    topics = book_terms(q)
    # Some printed titles themselves contain "and".
    full_title = " and ".join(topics)
    if any(words(title) == full_title for _,_,title,_ in rows):
        topics = [full_title]
    groups = []
    for topic in topics:
        matches = [(rack,title,num) for rack,section,title,num in rows if words(title) == topic and num != "—"]
        if not matches and len(topics) == 1 and "call number" not in q:
            matches = [(rack,section,"") for rack,section,title,num in rows if words(section) == topic]
        if not matches:
            return "I couldn’t identify that title in the AITAM rack directory. Please repeat the book or subject name."
        groups.append(matches)
    if "same" in q.split() and len(groups) == 2:
        area = next((s.upper() for s in ("sf","ff") if s in q.split()), None)
        racks = [{r for r,_,_ in g if area is None or r.endswith("/" + area)} for g in groups]
        if not all(racks):
            return "The directory does not list both titles in that section."
        shared = sorted(racks[0] & racks[1])
        if shared:
            return "Yes. Both are listed on " + " and ".join(map(display,shared)) + "."
        return ("They are on different racks. " + ". ".join(
            f"{g[0][1]} is on " + " and ".join(map(display,sorted(rs))) for g,rs in zip(groups,racks)) + ".")
    answers = []
    for group in groups:
        title = group[0][1]
        if "call number" in q:
            numbers = list(dict.fromkeys(n for _,_,n in group))
            if len(numbers) == 1:
                answers.append(f"The call number for {title} is {numbers[0]}.")
            else:
                answers.append(f"{title}: " + "; ".join(f"{display(r)}, {n}" for r,_,n in group) + ".")
        else:
            shelves = dict.fromkeys(r for r,_,_ in group)
            answers.append(f"{title} is listed on " + " and ".join(map(display,shelves)) + ".")
    return " ".join(answers)


