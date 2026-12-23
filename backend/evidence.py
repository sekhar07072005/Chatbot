"""Read current Word paragraphs and tables. Nothing here generates prose from a model."""
from collections import Counter
from functools import lru_cache
import math
import re
from docx import Document
from layout import DOCS
import records as rec
import hybrid_excel_search as excel

UNKNOWN = "I couldn't verify that from the saved college documents."
MISSING = "The requested record is missing or unreadable. Please check the documents folder."
STOP=set("""a an the is are was were be and or for of by to from at on in with its it
have has had do does did will would should any all about give me show tell explain please
want need know can you i us our my your their who what how which where why when much many
list listed regarding provide available provides mentioned according mention detail details
aitam college institute information give describe includes include there some more also only
current currently that called between into per get like this as contains offer offers offered""".split())
ALIASES={}
for group in (
    'found founded founding established establishment started inception',
    'affiliation affiliated affiliates', 'accreditation accredited', 'rank ranking rankings',
    'scholarship scholarships', 'seat seats seating', 'programme programmes program programs',
    'hostel hostels dormitory dormitories','placement placements placed', 'internship internships',
    'company companies recruiters recruiter','tuition fee fees charges cost costs price tuitionfee',
    'bus buses', 'transport transportation', 'exam examinations examination exams',
    'facility facilities amenities','student students','course courses','club clubs',
    'sports sport','activity activities','event events','library libraries',
    'title titles','volume volumes','timings time hours timing','acres area size large',
    'lab labs laboratory laboratories', 'borrow borrowing', 'class classes', 'office offices',
    'admission admissions', 'pass passing', 'package packages salary ctc',
    'qualification qualifications eligible eligibility','reimbursement reimbursements',
    'medical health healthcare', 'year years','conduct behaviour behavior',
    'accommodation rooms room','support assistance assist','percent percentage',
    'selection selections','return returning','opening open opens close closes closing',
    'openings vacancies','credits credit','teach taught teaching','undergraduate ug','postgraduate pg'):
    forms=group.split()
    ALIASES.update({s:forms[0] for s in forms})

def terms(text):
    q=excel.norm(text)
    q=re.sub(r'\b([bm]) tech\b',r'\1tech',q)
    q=re.sub(r'\b([ae])r (\d+)\b',r'\1r\2',q)
    return {ALIASES.get(w,w) for w in q.split() if w not in STOP and len(w)>1}

def source(file,label,text):
    return text.strip()+f"\nSource: {file} ({label})"

@lru_cache(maxsize=18)
def read_pages(path,mtime,size):
    d=Document(str(path))
    title=path.stem.replace('_',' ')
    headings={}
    question=''
    rows=[]
    context=[]
    def add(body,place,question,style="Table"):
        body=' '.join(body.split())
        if not body:return
        headings_text=' '.join(headings.values())
        tokens=terms(body)
        focused=terms(question)
        all_terms=terms(title+' '+headings_text)|tokens|focused
        rows.append((all_terms,tokens,focused,body,place))
        context.append((style,headings_text,question))
    for i,p in enumerate(d.paragraphs,1):
        style=p.style.name if p.style else ''
        line=p.text.strip()
        if not line:continue
        if style=='Title':title=line;continue
        if style.startswith('Heading'):
            level=int(style.split()[-1]) if style.split()[-1].isdigit() else 1
            headings={k:v for k,v in headings.items() if k<level}
            headings[level]=line
            question=''
            continue
        if style=='Question':question=line;continue
        if style in ('Sources','Source note'):question='';continue
        if style=='Course' and re.search(r'Year\s*[-–—].*Semester',line):
            question=line
            continue
        add(line,'paragraph '+str(i),question,style)
    headings={}
    for n,table in enumerate(d.tables,1):
        rows_iter=iter(table.rows)
        header=next(rows_iter,None)
        if header is None:continue
        labels=[' '.join(c.text.split()) for c in header.cells]
        for j,row in enumerate(rows_iter,2):
            values=[' '.join(c.text.split()) for c in row.cells]
            if not any(values):continue
            body=' | '.join(f'{h}: {v}' if h else v for h,v in zip(labels,values) if v)
            add(body,f'table {n}, row {j}',values[0])
    return rows,context

def pages(path,mtime,size):
    # Keep the original row format for the backup and directory readers.
    return read_pages(path,mtime,size)[0]

def search(text, indexed=None):
    from passage_ranker import rank
    return rank(text, indexed)

def primary(file,selector,limit=1):
    rows=rec.paragraphs(file, DOCS)
    matches=[(i,t) for i,(sty,t) in enumerate(rows,1) if sty in ('Normal','Note','List Bullet') and re.search(selector,t,re.I)]
    if not matches:return None
    return source(file,'text entries '+', '.join(str(i) for i,_ in matches[:limit]),'\n'.join(t for i,t in matches[:limit]))

def table(file,n):
    d=Document(str(DOCS/file))
    if n<1 or n>len(d.tables):return []
    return [[' '.join(c.text.split()) for c in row.cells] for row in d.tables[n-1].rows]

def placement(q):
    file='Placements.docx'
    years=re.findall(r'\b20\d\d\b',q)
    branches=rec._branches(rec._branch_text(q))
    metric=re.search(r'\b(highest|median|average|minimum|lowest|total)\b',q)
    if re.search(r'\b(?:percentage|rate|percent)\b',q):
        note=primary(file,r'placement percentage requires')
        return UNKNOWN+('\n'+note if note else '')
    if branches and re.search(r'\b(?:package|ctc|salary|salaries|lpa)\b',q):return UNKNOWN
    if not (metric or years or branches):return None
    if not branches and not metric and years==['2026'] and not re.search(r'package|salary|ctc|offers|companies',q):
        return primary(file,r'2026 figure') or UNKNOWN
    if not branches and not metric and not re.search(r'\b(?:offers|selections|placed|placements?)\b',q):return None
    if re.search(r'\b(?:companies|company|recruiters?|eligibility|training|prepare|preparation|office|contact|policy)\b',q):return None
    n=2 if branches else 1
    grid=table(file,n)
    if not grid:return UNKNOWN
    headers=grid[0]
    if any(not any(y in h for h in headers) for y in years):return UNKNOWN
    if branches:
        selected=[]
        for b in branches:
            found=[r for r in grid[1:] if re.search(r'\b'+b+r'\b',r[0],re.I)]
            if len(found)!=1:return UNKNOWN
            selected+=found
        label="Reported selections by programme"
    else:
        key=metric[1] if metric else "total"
        if key=='lowest':key='minimum'
        selected=[r for r in grid[1:] if key in excel.norm(r[0]).split()]
        label="Reported offers and packages"
    if not selected:return UNKNOWN
    text=[label]
    for row in selected:
        text.append(row[0]+" — "+" | ".join(h+": "+v for h,v in zip(headers[1:],row[1:]) if not years or any(y in h for y in years)))
    result=source(file,f'table {n}',"\n".join(text))
    if branches or not metric or metric[1]=='total':
        note=primary(file,r'^A student may receive')
        if note:result+='\n'+note
    if not branches and (not years or '2023' in years or '2025' in years) and (not metric or metric[1] in ('highest','total')):
        note=primary(file,r'^Another summary')
        if note:result+='\n'+note
    return result

def costs(q,hostel):
    file='Hostels.docx' if hostel else 'Fees_Scholarships.docx'
    if re.search(r'\b(?:refund|waiver|waive|scholarship|late|penalty|registration|exam|bus|transport|payment|deadline|deposit|gym|books?|library)\b',q):return None
    years=re.findall(r'\b20\d{2}\b',q)
    if years and (not hostel or years!=['2026'] or '2026 27' not in q):return UNKNOWN
    rows=table(file,1)
    if not rows:return UNKNOWN
    result=[]
    if hostel:
        period=next((t for sty,t in rec.paragraphs(file,DOCS) if sty.startswith('Heading') and re.search(r'hostel charges',t,re.I)),None)
        if period:result.append(period)
        for row in rows[1:]:
            result.append(row[0]+' — '+' | '.join(h+': '+t for h,t in zip(rows[0][1:],row[1:]) if t))
        note=primary(file,r'fee table uses|annual rates to',2)
    else:
        names=[k for k in ('b tech','m tech','mba','mca','bba','bca','diploma') if excel.contains(q,k)]
        if not names and rec._branches(q):return 'Please specify the programme and admission category for tuition.'
        for row in rows[1:]:
            name=excel.norm(row[0])
            if names and not any(excel.contains(name,k) for k in names):continue
            if ('lateral' in q)!=('lateral' in name) or ('working' in q)!=('working' in name):continue
            result.append(row[0]+' — '+' | '.join(h+': '+t for h,t in zip(rows[0][1:],row[1:]) if t))
        note=primary(file,r'^A dash means|^The profile gives B.Tech Category A|^The separate quota table',3)
    if not result:return UNKNOWN
    return source(file,'table 1','\n'.join(result))+('\n'+note if note else '')

def question_section(file,pattern):
    result=[]
    start=None
    for i,(style,t) in enumerate(rec.paragraphs(file,DOCS),1):
        if style=="Question" or style.startswith("Heading"):
            if start:break
            if re.search(pattern,t,re.I):start=i
        elif start and style in ("Normal","List Bullet","Note"):result.append(t)
    if not result:return None
    return source(file,'section starting at text entry '+str(start),'\n'.join(result))

def course_when(q):
    if not re.search(r'\b(?:semester|term|year|when)\b',q) or not re.search(r'\b(?:when|which|what)\b',q):return None
    branches=rec._branches(rec._branch_text(q))
    if len(branches)!=1 or rec.academic_period(q,'year|yr',rec.YEARS):return None
    branch=branches[0]
    target=terms(q)-{'semester','term','year','teach','subject','subjects','study','studied','course','department',branch.lower(),'btech','covered','subject','learn','take'}
    if not target:return None
    groups=rec.semester_map(DOCS)
    found=[]
    for (code,y,s),values in groups.items():
        if code!=branch or len(values)!=1:continue
        for row in values[0][1]:
            if target<=terms(row):
                found.append(f'{branch} {y}-{s} — '+row)
    if not found:return None
    return source("Syllabus.docx","year–semester, combined AR23/AR25 guide","\n".join(found))

def specific(q):
    if "lateral" in q and "credit" in q:
        return primary("Syllabus.docx",r"lateral.entry.*120 and 121") or UNKNOWN
    if re.search(r'\b(?:pass|passing) (?:mark|marks|criteria|score|percentage)\b',q) and 'attendance' not in q:
        if re.search(r'\bar ?\d+\b',q) and not re.search(r'\bar ?23\b',q):return UNKNOWN
        text=question_section("Academic_Regulations.docx","^pass marks")
        return ("General profile only. I could not verify a regulation-specific minimum.\n"+text) if text else UNKNOWN
    if re.fullmatch(r"(?:what (?:are|is) |tell me |when (?:are|do) )?(?:the )?(?:aitam |college |campus |class |classes |office |college office |aitam college )+(?:opening |working )?(?:open|start|hours|times?|timings?|schedule)",q):
        return primary('College_Profile.docx',r'^AITAM classwork') or UNKNOWN
    if re.search(r'\bcampus\b',q) and re.search(r'\b(?:area|size|acres|large|big)\b',q):
        return question_section('College_Profile.docx',r'how large.*campus') or UNKNOWN
    if re.fullmatch(r"(?:tell me about |what (?:are|is) )?(?:the )?(?:aitam )?campus(?: facilities| like)?",q):
        return question_section('College_Profile.docx',r'campus like') or UNKNOWN
    if re.search(r'\b(?:b tech|btech|engineering)\b',q) and re.search(r'\b(?:branches|departments?|programmes)\b',q) and not re.search(r'\b(?:fee|fees|highest|faculty|lowest|seat|seats|intake|hod|hods)\b',q):
        return primary('College_Profile.docx',r'engineering branches and three|^The college profile lists Computer Science',2) or UNKNOWN
    if re.search(r'\b(?:admissions?|entry)\b',q) and re.search(r'\blateral\b',q) and not re.search(r'\b(?:fees?|deadlines?|date|cutoff)\b',q):
        route=question_section('Admissions.docx',r'^lateral entry') or UNKNOWN
        if re.search(r'\b(?:documents?|certificates?)\b',q):
            route+='\n\nGeneral reporting checklist\n'+(rec.lookup_admissions(q.replace('lateral','').replace('eligibility','')+' admission') or UNKNOWN)
        return route
    return course_when(q)

# Structured totals / names must not silently discard an institution, branch or
# an unknown filter. Unsupported wording falls back to a document search.
MEASURES=set("""along respective directory strength highest number information also technical including extra qualified strength listed does year share all overall proportion versus more possess holding higher employees list bachelor computer science electronics electrical civil mechanical branches scholarship title programme seat compare branch department open teacher teach selection year support qualification exam courseteach teachers teacher teaching staff professor professors assistant associate
professor lecturers lecturer instructors strength count counts headcount size number more fewer
less fewest least lower smaller smaller higher most maximum minimum highest lowest larger largest
smallest ratio percentage percent proportion fraction share qualified qualification difference
differences phd ph d doctorates doctorate doctoral degrees degree completed holding hold holders
btech mtech combined total together sum overall across campus department departments vs versus
compared compare comparison members member people by wise ranking rank top place places available
other branch branches sanctioned permitted first year regular head heads hod hods chair director
chairman principal faculty seat intake capacity seats name full members leadership management
larger smallest fewer need needed additional extra equal match same missing teaching total located
location building block room office home address s find whose person many headcount academic
numbers under admission include including separately each university engineering technology
respectively head u g ug undergraduate alone both provide list names teachers joined to reach
details group sections greater less staff asst prof associate researchers hold csm more listed""".split())

def unknown_scope(q):
    if not re.search(r'\b(?:faculty|teachers?|professors?|intake|seats?|hods?|principal|chairman|director)\b',q):
        return False
    if re.search(r'\b(?:hostel|library|buses|bus|transport|placement cell|admissions? cell|laboratory|classroom)\b',q):return False
    if re.search(r'\b(?:professors?|faculty|intake|hods?|principal|chairman|director)\b',q):
        x=rec._branch_text(q)
        known=MEASURES|{k.lower() for k in excel.DEPARTMENTS}
        return bool(terms(x)-known)
    return False
