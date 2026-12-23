"""Resolve office titles from the current workbook, then the original Word directory."""
from functools import lru_cache
import re
from layout import DATA, EXCEL
import records
import hybrid_excel_search as x

PROFILE = DATA / "reference" / "College_Information_Detailed.docx"
BOOK = EXCEL / "Management.xlsx"
ROLE_ALIASES = {
    "chairman": ("chairperson", "college chairman"),
    "vice chairperson": ("vice chairman", "vice chairwoman", "vice chair"),
    "honorary chairman": ("honorary chairperson", "honorary chairman of the governing body"),
    "dean of academics": ("academic dean", "dean academics", "dean of academic affairs"),
    "dean of student affairs": ("student affairs dean", "dean student affairs"),
    "dean of training and placement": ("placement dean", "dean of placements", "training and placement dean"),
    "placement officer": ("placements officer",),
    "controller of examinations": ("exam controller", "controller of exams", "examination controller", "coe"),
    "chief warden": ("chief hostel warden", "head warden"),
    "grievance convener": ("grievance convenor", "grievance cell convener", "grievance cell convenor"),
    "librarian": ("college librarian", "head librarian"),
}
TITLE = r"(?:Dr|Prof|Mr|Mrs|Ms|Sri|Smt)\.?"
DIRECTORY_LINE = re.compile(r"^AITAM (.+?)\.\s+(" + TITLE + r"\s+.+?)(?=\s+\(|,|$)")
NAME_TITLE = re.compile(r"^(?:dr|doctor|prof|professor|sri|smt|mr|mrs|ms) ")



@lru_cache(maxsize=1)
def offices(book_stamp, profile_stamp):
    rows = {}
    if book_stamp:
        try:
            for sheet,row in x.records('Management'):
                if sheet not in ('Management','Offices'):
                    continue
                title, name = x.value(row, 'Role'), x.value(row,'Name')
                if title and name:
                    rows[x.norm(title)] = (title, name, BOOK.name)
        except records.READ_ERRORS:
            pass
    if profile_stamp:
        try:
            for _, text in records.paragraphs(PROFILE.name, PROFILE.parent):
                match = DIRECTORY_LINE.match(text)
                if not match:
                    continue
                title, name = match.groups()
                if title.lower().startswith(('hod,','grievance committee members')):
                    continue
                rows.setdefault(x.norm(title), (title, name.strip(), PROFILE.name))
        except records.READ_ERRORS:
            pass
    for key, variants in ROLE_ALIASES.items():
        if key in rows:
            for variant in variants:
                rows.setdefault(variant,rows[key])
    return rows


def stamp(p):
    try:
        s=p.stat()
        return (s.st_mtime_ns,s.st_size)
    except OSError:
        return None


def lookup(text):
    q=x.norm(text.replace("’","'").replace("who's","who is").replace("what's","what is"))
    if not q or re.search(r"\b(?:phone|contact number|email|address|salary|personal|mobile|password)\b",q):
        return None
    q=re.sub(r"^(?:(?:hey|hello|hi|please|can you|could you|tell me|give me|show me|name|list|who is|who are|what is|what are|the name of|the names of|the|our|current) )+","",q)
    q=re.sub(r" (?:of|at|in|for) (?:the )?(?:aitam(?: college)?|our college|this college|college|aditya institute of technology and management)$","",q)
    q=re.sub(r"^(?:aitam(?: college)?|college) (?:s )?","",q).removesuffix(" name").removesuffix(" please")
    q=re.sub(r" (?:in|from) the document$","",q)
    if not q or len(q)>200:
        return None
    if re.fullmatch(r"who (?:handles|manages|is in charge of|runs) (?:the )?(?:student )?grievances?",q):
        q="grievance convener"
    for topic,role in [('library','librarian'),('examinations','controller of examinations'),('transport','transport officer')]:
        if re.fullmatch(r"(?:who )?(?:handles|runs|is in charge of|in charge of) (?:the )?"+topic,q):
            q=role
    roles=offices(stamp(BOOK),stamp(PROFILE))
    if re.fullmatch(r"(?:(?:key|most important|important) (?:people|persons|staff|officials)|leaders|leadership)",q):
        keys=['principal','director','chairman','vice chairperson','secretary']
        if not all(k in roles for k in keys): return None
    elif q in roles:
        keys=[q]
    else:
        # Prefer a full title with "and" before splitting a list of roles.
        keys=[s.removeprefix("the ") for s in re.split(r"\s+and\s+",q)]
        if len(keys)>4 or not all(k in roles for k in keys):
            name_key=NAME_TITLE.sub("",q)
            matches=[k for k,(_,name,_) in roles.items()
                     if len(name_key.split())>=2 and NAME_TITLE.sub("",x.norm(name))==name_key]
            if not matches:return None
            keys=matches
    return "\n".join(dict.fromkeys(f"{title}: {name} (Source: {source})"
                                    for title,name,source in (roles[k] for k in keys)))
