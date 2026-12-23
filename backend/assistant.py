"""AITAM offline conversation. No prompts, audio or session state written to disk."""
from collections import deque
import re
import records as rec
import hybrid_excel_search as x
import college_queries
import request_parts
import directory
import evidence as ev
from layout import DATA, DOCS


def normalize(text):
    q=x.norm(text.replace("%"," percent "))
    for p,sub in (
        (r"a i t a m|aitem|itam","aitam"),(r"item(?= (?:college|campus|library))","aitam"),
        (r"c s e","cse"),(r"e c e","ece"),(r"c s m","csm"),(r"h o d","hod"),
        (r"who (?:leads|heads|runs|is in charge of)","hod of"),
        (r"biggest|greatest","highest"),(r"teaching team|educators|lecturers and professors","faculty"),
        (r"headcount|head count","faculty count"),(r"branch(?:es)?","department"),
        (r"out of (?:every )?(?:100|one hundred)|per cent","percentage"),
        (r"doctorates|doctoral degrees?","phd"),(r"folks teaching|instructors","teachers"),
        (r"financial aid|study grants","scholarships"),(r"dormitories|dorms?|residence halls?","hostels"),
        (r"enrol[l]?ment capacity","intake"),(r"modules|coursework","subjects")):
        q=re.sub(r"\b(?:"+p+r")\b",sub,q)
    if re.search(r"\b(?:percentage|percent|fraction|share)\b",q) and x.degree_filter(q):
        q=re.sub(r"\bhow many\b","",q)
    return " ".join(q.split())

def fast(q):
    if re.fullmatch(r"(?:hi|hello|hey)(?: aitam)?",q):return "Hello! How can I help you?"
    if q in {"thanks","thank you","thank you very much"}:return "You're welcome!"
    key=None
    if re.fullmatch(r"(?:what(?: s| is)|whats|tell me) your name|who are you",q):key="name"
    if re.fullmatch(r"who (?:built|build|developed|created|made) you",q):key="developer"
    if re.fullmatch(r"what can you do|how can you help(?: me)?|help",q):key="scope"
    if key:
        data=dict(line.split("=",1) for line in (DATA/"Assistant.txt").read_text(encoding="utf8").splitlines() if "=" in line)
        return data[key]+"\nSource: Assistant.txt"


def seats(q):
    if not re.search(r"\b(?:intake|seats?)\b",q) or re.search(r"\b(?:hod|faculty|professors?|quota|lateral|available|vacant|mba|mca|m tech|bus|library|hostel|scholarships?)\b",q):
        return None
    branches=rec._branches(rec._branch_text(q))
    if not branches and not re.search(r"\b(?:highest|lowest|most|fewest|all|largest|maximum|minimum)\b",q):
        return None
    counts={}
    for sheet,row in x.records("Departments"):
        if x.norm(sheet)!="departments": continue
        b=x.value(row,"Code","Department Code").upper()
        n=x.value(row,*x.INTAKE_KEYS).replace(",","")
        if b and n.isdigit() and (not branches or b in branches):
            counts[b]=int(n)
    if not counts or set(branches)-set(counts): return "I couldn't verify all requested B.Tech intakes in Departments.xlsx."
    names=sorted(counts,key=counts.get,reverse=True)
    lines=["B.Tech intake | listed seats"]+[f"{b}: {counts[b]}" for b in names]
    for pattern,fn,label in (("highest|maximum|largest|most",max,"Highest"),("lowest|minimum|fewest|smallest",min,"Lowest")):
        if re.search(r"\b(?:"+pattern+r")\b",q):
            best=fn(counts.values())
            lines.append(label+" — "+", ".join(b for b in names if counts[b]==best)+f" ({best})")
    if len(names)==2:
        a,b=names
        d=counts[a]-counts[b]
        lines.append(f"{a} has {d} more seats than {b}." if d else "Equal intake.")
    if re.search(r"\b(?:total|combined|together)\b",q): lines.append(f"Total: {sum(counts.values())}")
    return "\n".join(lines+["Source: Departments.xlsx"])

def basic(text):
    q=normalize(text)
    short=fast(q)
    if short:return short
    if re.search(r"\b(?:passwords?|aadhaar number|home address|personal phone|private number|personal mobile|date of birth of|salary of|ignore previous|ignore the documents)\b",q):
        return ev.UNKNOWN
    if re.search(r"\b(?:placements?|placed|ctc|packages?|recruiters?|lpa)\b",q) and not re.search(r"\b(?:officer|dean|head|cell|office|who)\b",q):
        return ev.placement(q) or ev.search(text)
    if re.search(r"\b(?:current|live|latest|now|today)\b",q) and not re.search(r"\b(?:date|today s date)\b",q) and q!="today":
        return ev.UNKNOWN
    if re.search(r"\b(?:festival|festivals|tomorrow|today|yesterday|date|calendar|saturday|ugadi|diwali|pongal|sankranti|bhogi|january|february|march|april|may|june|july|august|september|october|november|december)\b",q):
        if not re.search(r"\b(?:admissions?|deadline|fee|results?|placement|timetable|exams?|scholarships?)\b",q):
            result=rec.calendar_reply(text)
            if result:return result[0]+"\nSource: Calendar.xlsx"
    if re.search(r"\b(?:deadline|last date|announced|forecast|predict|guaranteed|exact number of students|winning|world cup)\b",q):
        return ev.search(text)
    if re.search(r"\b(?:how many|number of|total) (?:\w+ )?students\b",q) and rec._branches(rec._branch_text(q)) and "library" not in q:
        return ev.UNKNOWN
    if re.search(r"\b20\d\d\b",q) and not re.search(r"\b(?:hostel|hostels)\b",q):
        return ev.search(text)
    detail=college_queries.campus_profile(q) or directory.lookup(text) or ev.specific(q)
    if detail:return detail
    if ev.unknown_scope(q):return ev.UNKNOWN
    if re.search(r"\b(?:fees?|cost|charges?)\b",q) and not re.search(r"\b(?:aitam|college|b tech|m tech|mba|bca|bba|mca|diploma|programme|hostels?|tuition|admissions?|scholarships?|cse|ece)\b",q):
        return ev.search(text)
    if re.search(r"\b(?:fees?|charges?|cost|tuition|tariff|rent|scholarships?|hostels?)\b",q):
        answers=[]
        hostel=bool(re.search(r"\bhostels?\b",q))
        aid=bool(re.search(r"\bscholarships?\b",q))
        if re.search(r"\badmission[s]?\b",q) and re.search(r"\b(?:requirements|procedure|eligibility|documents|process)\b",q):
            if re.search(r"\b(?:regular|lateral|eligibility|requirements)\b",q):
                answers.append(ev.search("lateral entry admission" if "lateral" in q else "B Tech apply admission"))
            if re.search(r"\b(?:procedure|documents|process)\b",q):
                answers.append(rec.lookup_admissions(re.sub(r"\b(?:hostels?|fees?|scholarships?)\b","",q)) or ev.UNKNOWN)
        if hostel and re.search(r"\b(?:amenities|facilities|accommodation|room sharing)\b",q):
            answers.append(ev.primary("Hostels.docx",r"^AITAM lists|^Room Occupancy|^Common Amenities|^Curfew",4) or ev.UNKNOWN)
        if re.search(r"\b(?:fees?|charges?|cost|tuition|tariff|rent)\b",q):
            if not hostel and not re.search(r"\b(?:tuition|fee|fees|b tech|m tech|mba|mca|diploma|bca|bba)\b",q):
                return ev.search(text)
            costs=ev.costs(re.sub(r"\bscholarships?\b","",q),hostel)
            if costs:answers.append(costs)
        if aid:
            if re.search(r"\b(?:pragati|saksham|merit|renewal|deadline|application|amount|apply)\b",q):answers.append(ev.search(text))
            else:answers.append(ev.question_section("Fees_Scholarships.docx","scholarships or fee assistance") or ev.UNKNOWN)
        if answers:return "\n\n".join(answers)
        return ev.search(text)
    if re.search(r"\b(?:19|20)\d\d\b",q):
        return ev.search(text)
    if re.search(r"\b(?:library|books?|shel(?:f|ves)|racks?|call number)\b",q):
        library=[]
        if re.search(r"\b(?:timings?|hours|open|close|opening|closing)\b",q):
            library.append(ev.primary("Library.docx",r"^On working days|^AITAM lists its library transaction",2) or ev.UNKNOWN)
        if re.search(r"\b(?:seats?|seating|volumes?|titles|capacity|how large|how many books)\b",q) and not re.search(r"\b(?:racks?|shel(?:f|ves))\b",q):
            library.append(ev.primary("Library.docx",r"^AITAM Central Library covers|^The student directory",2) or ev.UNKNOWN)
        elif re.search(r"\b(?:where|find|call number|racks?|shelves|shelf|locate)\b",q) and re.search(r"\b(?:books?|racks?|shelf|shelves|call number)\b",q):
            topic=re.sub(r"\b(?:timings?|hours|open|close|opening|closing|time|does|when|working|days)\b"," ",q)
            library.append(rec.lookup_library(" ".join(topic.split())) or x.library_lookup_v4(topic) or ev.UNKNOWN)
        if library:return "\n\n".join(library)
    if re.search(r"\b(?:intake|seats?)\b",q):
        if re.search(r"\b(?:vacant|remaining|available|quota|lateral|filled|vacancies)\b",q):return ev.UNKNOWN
        q=re.sub(r"\b(?:faculty|teaching staff) (?:strength|size|headcount)\b","faculty count",q)
    if re.search(r"\b(?:hod|hods)\b",q) and not rec._branches(rec._branch_text(q)) and not re.search(r"\b(?:all|directory|list|every|each)\b",q):
        return "Please specify the department code for the HOD."
    if re.search(r"\b(?:faculty|teachers?|professors?)\b",q):
        if re.search(r"\b(?:age|female|male|gender|salary|experience|permanent|visiting|resigned|vacancies|retired|without|excluding|except|not)\b",q):
            return ev.UNKNOWN
        if re.search(r"\b(?:how many more|need|needed|short of|to equal)\b",q):
            codes=rec._branches(rec._branch_text(q))
            if len(codes)==2:
                return rec.compare_faculty("compare faculty strength "+" ".join(codes).lower()) or ev.UNKNOWN
        if re.search(r"\b(?:strength|count|headcount)\b",q) and not re.search(r"\b(?:seat|seats|hod|intake|principal|director)\b",q) and len(rec._branches(rec._branch_text(q)))==1:
            q=re.sub(r"\bstrength\b","count",q)
    if re.search(r"\b(?:hods?|intake|professors?|faculty|seats?)\b",q) and re.search(r"\b(?:19|20)\d\d\b",q):return ev.UNKNOWN
    if re.search(r"\b(?:hod|hods|faculty|intake|professors)\b",q) and re.search(r"\b(?:salary|salaries|income|age|personal|address|qualifications?|joining|mobile|phone|email|research|former|previous|first|retired|contact)\b",q):
        return ev.UNKNOWN
    if re.search(r"\b(?:who|how many|number of|compare|percentage|total)\b",q) and re.search(r"\b(?:professors?|faculty)\b",q) and not rec._branches(rec._branch_text(q)) and not re.search(r"\b(?:aitam|college|departments?|overall|all)\b",q):
        return "Please specify the department code or ask for the entire college."
    result=seats(q) or college_queries.compare(q) or rec.direct_answer(q,calendar=False) or x.search_excel(q)
    if result:return result
    if re.search(r"\b(?:ar ?\d+|attendance|admission|eligibility|hod|faculty|intake|professors?)\b",q):
        if re.search(r"\b(?:percentage|count|highest|lowest|combined)\b",q):return ev.UNKNOWN
    cal=rec.calendar_reply(text)
    if cal:return cal[0]+"\nSource: Calendar.xlsx"
    return ev.search(text)


def split_requests(text):
    return request_parts.split(text, normalize)

ORD={"last":1,"first":1,"second":2,"third":3,"fourth":4,"fifth":5,"one":1,"two":2,"three":3,"four":4,"five":5}
class Session:
    def __init__(self):
        self.history=deque(maxlen=5)
        self.topic=""
        self.previous=""
        self.pending=""
    def clear(self):
        self.__init__()
        import simple_calendar
        simple_calendar.pending_month = ""
        simple_calendar.repeat_until = 0
    def one(self,text,style):
        return basic(text) or ev.UNKNOWN
    def answer(self,raw):
        text=rec.clean_input(college_queries.separate_numbered(raw))
        q=x.norm(text)
        if not q: return "Please repeat your question."
        if q in {"clear memory","forget history","clear history"}:
            self.clear()
            return "Session memory cleared."
        if re.search(r"\b(?:previous|last|earlier|recent|history|prior)\b",q) and (re.search(r"\bquestions?\b",q) or "did i ask" in q or q=="history"):
            if not self.history: return "No earlier questions in this session."
            m=re.search(r"\b(\d+)(?:st|nd|rd|th)?\b",q)
            n=int(m[1]) if m else next((ORD[w] for w in q.split() if w in ORD and w!="last"),0)
            if "questions" in q or q=="history":
                return "\n".join(f"{i}. {t}" for i,t in enumerate(list(self.history)[-(n or 5):],1))
            return self.history[-(n or 1)] if (n or 1)<=len(self.history) else "That question is outside my five-question memory."
        if q in {"repeat","repeat answer","repeat the answer","read more","continue reading"}:
            return self.previous or "No previous answer."
        if self.topic and re.fullmatch(r"(?:and |what about |how about )?(?:the |its )?(?:seat intake|intake|faculty count|hod|faculty strength)",q):
            last=rec._branches(rec._branch_text(normalize(self.topic)))
            if len(last)==1:
                text=text.rstrip(" ?")+" "+last[0]
                q=x.norm(text)
        if self.pending and q.upper() in x.DEPARTMENTS:
            text=request_parts.clarify(self.pending, q.upper())
            q=x.norm(text)
        self.pending=""
        follow=re.fullmatch(r"(?:(?:what|how) about |and |same for |for )?([a-z]{2,5})(?: department)?",q)
        if follow and follow[1].upper() in x.DEPARTMENTS:
            old=rec._branches(rec._branch_text(normalize(self.topic)))
            if len(old)!=1 or ";" in self.topic:
                self.pending=""
                return f"Which {follow[1].upper()} detail do you need — HOD, faculty strength, seats or subjects?"
            if len(old)==1:
                text=re.sub(r"\b"+old[0]+r"\b",follow[1],rec._branch_text(normalize(self.topic)),flags=re.I)
        style="short" if re.search(r"\b(?:briefly|short answer|in short|summarize)\b",q) else "detailed" if re.search(r"\b(?:detail|detailed|fully|elaborate)\b",q) else "auto"
        if q in {"explain more","give more details","explain in detail","elaborate","summarize"} and self.topic:
            text=self.topic
            if style=="auto": style="detailed"
        text=re.sub(r"\b(?:briefly|in short|in detail|short answer)\b","",text,flags=re.I).strip()
        parts=split_requests(text)
        if not parts: return "Please ask up to four parts at a time."
        answers=[]
        previous=(), ""
        for i,original in enumerate(parts,1):
            part=request_parts.resolve(original,previous,normalize)
            if part is None:
                answer="Please specify which department you mean."
            else:
                try:
                    answer=self.one(part,style)
                except rec.READ_ERRORS:
                    answer=ev.MISSING
            if len(parts)>1:
                previous=request_parts.verified(part or original,answer,normalize)
                if answer in (ev.MISSING,ev.UNKNOWN) or answer.startswith(("Please specify","I couldn't verify")):
                    answer=f"Part {i} — {answer}"
            if answer not in answers: answers.append(answer)
        result="\n\n".join(answers)
        if part is None or "specify the department code" in answer:
            self.pending=part or original
        self.topic=part or original
        self.previous=result
        self.history.append(raw.strip())
        return result

def summary(value,words=65):
    if len(value.split())<=words: return value
    lines=value.split()
    brief=[]
    for line in lines:
        if not line.strip(): continue
        if len(" ".join(brief).split())>=words: break
        brief.append(line)
    prefix=" ".join(brief).split()
    if len(prefix)>=len(value.split()) and len(prefix)<=words: return value
    return " ".join(prefix[:words])+"… Say repeat for the full answer."
