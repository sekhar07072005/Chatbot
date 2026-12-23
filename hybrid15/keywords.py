"""Shared vocabulary for campus, technical, calendar and follow-up requests.

Edit TECH_WORDS and AMBIGUOUS_WORDS here. Restart the chatbot to rebuild the
compiled patterns. Branch names are handled in department_lookup.py.
"""

import re

CAMPUS = re.compile(
    r"\b(?:aitam\w*|a i t a m|aitham|adit|aditya|tekkali|kotturu|srikakulam|college[s]?|campus|institut(?:e|ion)s?|universit(?:y|ies)|"
    r"hostels?|mess|wardens?|dorms?|admissions?|admitted|counse[l]+ing|intakes?|quotas?|seats?|cut ?offs?|ranks?|eapcet|ecet|icet|apsche|"
    r"library|librarian|books?|racks?|shel(?:f|ves)|call numbers?|blocks?|floors?|rooms?|classrooms?|buildings?|facilities|canteen|cafeteria|infrastructure|"
    r"principal|chair(?:man|person)|directors?|deans?|secretary|hods?|head of|departments?|branches|faculty|teachers?|staff|lecturers?|professors?|ph ?d|"
    r"grievances?|controller|convener|administration|offices?|trustee|governing body|accreditation|naac|nba|nirf|affiliat\w+|autonomous|alumni|"
    r"fees?|scholarships?|tuition|reimbursement|merit|attendance|condonation|exams?|examinations?|placements?|recruiters?|salary|packages?|internships?|ctc|lpa|"
    r"transport|buses|bus|driver|routes?|timings?|hours|timetable|holidays?|syllabus|curriculum|subjects?|courses?|electives?|practicals?|marks?|passing|"
    r"ar ?\d+|regulations?|semesters?|credits?|labs?|laboratories|academic|cgpa|sgpa|backlogs?|clubs?|events?|sports|nss|ncc|ragging|"
    r"campuses|student affairs|student strength|student count|students enrolled|school|diploma|[bm] ?tech|mba|mca|bba|bca|cse|csm|csd|csc|ece|eee|bsh|mech|"
    r"how many students|total students|taught|teach(?:es|ing)? at|(?:first|second|third|fourth|1st|2nd|3rd|4th) year|apply|"
    r"cutoff|eligible|eligibility|deadlines?|results?|how to join|how (?:can|do) i join|intakes?|branches|affiliation|founder|established|student services|"
    r"calendar|festivals?|second saturday|ugadi|diwali|holidays?|sankranti|bhogi|pongal|"
    r"our|contact|phone|mobile number|email|personal|private number|documents?|records?|excel|docx|xlsx|aadhaar|passwords?|ignore previous|"
    r"who built you|who created you|your name|your developer|this place|here|there|at item|of item|sac|erp|student portal|helpline|opening|closing)\b"
)
LIVE = re.compile(
    r"\b(?:weather|today s news|headlines|live score|stock price|latest|current (?:president|prime minister|chief minister)|forecast|world cup|chief minister|prime minister|governor of|president of|cm of|current cm|currently|right now|time in|today s weather|latest news|who is the ceo)\b"
)
GENERAL = re.compile(
    r"^(?:(?:please|can you|will you|could you|would you|kindly) )*(?:what|who|why|where|how|when|which|is|are|does|can|do|"
    r"tell|explain|define|compare|summari[sz]e|describe|suggest|recommend|write|code|build|create|give|show|list|teach|calculate|solve|convert|"
    r"help|generate|find|meaning|difference|differentiate|examples?|advantages?|disadvantages?|translate|design|make|develop|provide|i need|i want)\b"
)
TOPIC = re.compile(
    r"\b(?:java|python|programming|ai|artificial intelligence|machine learning|computer science|data science|dbms|html|sql|css|"
    r"project ideas|javascript|data structures?|algorithms?|operating systems?|neural networks?|physics|maths?|biology|chemistry|robotics)\b"
)
REF = re.compile(
    r"\b(?:he|she|him|her|his|they|their|them|its|this|that|those|these|it)\b|^(?:and|also|what about|how about|give (?:me )?(?:an |one )?example|more)\b"
)
CLOCK = re.compile(
    r"(?:(?:what is|what s|whats|tell me|give me) )?(?:the )?(?:current |local )?time(?: right)?(?: now)?|what time is it(?: right)?(?: now)?"
)
CONFIRM = {
    "ecu": "ECE",
    "fish structure": "fee structure",
    "prince fall": "principal",
    "bosses": "buses",
}
CONTROL = {
    "repeat",
    "repeat answer",
    "repeat the answer",
    "read more",
    "continue reading",
    "history",
    "clear memory",
    "clear history",
    "forget history",
}

# EDIT HERE. Use lowercase words or phrases, separated by commas.
# These words help distinguish programming concepts from campus requests.
TECH_WORDS = (
    "python",
    "java",
    "javascript",
    "typescript",
    "ruby",
    "csharp",
    "rust",
    "kotlin",
    "php",
    "programming",
    "compiler",
    "software",
    "coding",
    "swift",
    "dart",
    "pip",
    "npm",
    "numpy",
    "pandas",
    "django",
    "react",
    "node js",
    "sql",
    "framework",
    "frameworks",
    "dependencies",
    "importing",
    "import",
    "jdk",
    "jvm",
    "standard library",
    "source code",
    "package manager",
    "pipenv",
    "dotnet",
    "scala",
    "golang",
    "matplotlib",
    "scipy",
    "flask",
    "spring boot",
    "maven",
    "gradle",
    "flutter",
    "mysql",
    "mongodb",
)
AMBIGUOUS_WORDS = ("library", "libraries", "package", "packages", "module", "modules")


def _match_words(words):
    return re.compile(r"\b(?:" + "|".join(re.escape(w) for w in words) + r")\b")


_TECH = _match_words(TECH_WORDS)
_OVERLAP = _match_words(AMBIGUOUS_WORDS)

_CAMPUS_HINT = re.compile(
    r"\b(?:reading|borrow\w*|volumes?|lending|catalog\w*|copies|textbooks?|students?|"
    r"working days?|sundays?|saturdays?|open|closes?|highest|median|average|"
    r"lowest|recruit\w*|companies|vacancies|offered|taught|sem\s*\d|lakhs?|"
    r"paid|pay|stipend|crore|salaries|exam\w*|courses?|teaching|lab\w*|"
    r"search records|search backup|semantic search|contact|address|hiring)\b"
)
_METRIC = re.compile(r"\b(?:faculty|professors?|teachers?|seats?|intake|hods?|staff)\b")
_REF_GROUP = re.compile(
    r"\b(?:which (?:one|of (?:them|these|the two|those)|branch|department)|"
    r"between (?:them|these|the two|those)|each of them|both(?: of them)?|their|"
    r"these (?:two|departments|branches)|those (?:two|departments|branches))\b"
)
_RESTART = re.compile(
    r"\b(?:all|overall|entire|across|campus wide|every|college wide|aitam|college|other departments)\b"
)
_FOLLOW = re.compile(r"^(?:and|also|how about|what about|compare their|compare the two)\b")
