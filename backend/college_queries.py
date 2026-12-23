"""Data-backed campus and course comparisons for the AITAM v13 folder layout."""
import re
import records as rec
import hybrid_excel_search as excel


def campus_profile(q):
    # Avoid interpreting a room, office or department address as the college address.
    site = r"(?:aitam(?: college)?|the college|our college|the campus|aditya institute of technology and management)"
    kind = r"(?:postal address|address|location|full name|full form|campus location|pin code|pincode)"
    if not re.fullmatch(
        rf"(?:(?:please )?(?:tell me |give me |show me )?)"
        rf"(?:where (?:is |s )?{site}(?: located| situated)?|"
        rf"(?:what (?:is |s )?)?(?:the )?{kind} (?:of|for) {site}|"
        rf"(?:what (?:is |s )?)?{site}(?: s)? {kind}|what does {site} stand for)",q):
        return None
    entries=rec.paragraphs("College_Profile.docx",rec.DOCUMENTS)
    for i,(style,label) in enumerate(entries):
        if style=="Question" and re.search(r"\b(?:located|situated|postal address)\b",excel.norm(label)):
            for next_style, text in entries[i+1:]:
                if next_style=="Question" or next_style.startswith("Heading"):break
                if next_style=="Normal" and text:
                    return text+"\nSource: College_Profile.docx"
    return None


def title(raw):
    label=rec.course_label(raw).strip(" /—–-")
    label=re.sub(r"\s*\(\d+(?:\.\d+)? Credits?[^()]*\)", "",label,flags=re.I)
    # Do not count slots or generic project requirements as named subjects.
    if re.search(r"\belectives?\b|\binternship\b|major (?:ai )?project",label,re.I):
        return None
    return label


def schedule(sections,branch,years):
    titles={}
    for year in years:
        for sem in ("I","II"):
            key=(branch,year,sem)
            rows=sections.get(key,[])
            if len(rows)!=1 or not rows[0][1]:return None
            for raw in rows[0][1]:
                label=title(raw)
                if not label:continue
                # Match the main title when both entries include a named practical.
                # Keep skills, alternatives, and grouped entries intact.
                main,sep,lab=label.partition(" + ")
                if sep and "," not in lab and rec.LAB.search(lab) and not rec.LAB.search(main):
                    k=rec.subject_key(main)+("with practical",)
                else:
                    k=rec.subject_key(label)
                titles.setdefault(k,{}).setdefault((year,sem),label)
    return titles


def compare(q):
    moved=bool(re.search(r"\b(?:different|other|separate) (?:semesters?|terms?)\b|\bsemester (?:changes?|differences?)\b",q))
    overview=bool(re.search(r"\b(?:curricula|curriculum|syllab(?:i|us)|subjects?|courses?)\b",q)
                  and re.search(r"\b(?:differ(?:s|ences?)?|compare|comparison|versus|vs|distinct|unique)\b",q))
    if not (moved or overview):return None
    branches=rec._branches(rec._branch_text(q))
    if len(branches)!=2:return None
    years=rec.academic_period(q,"year|yr",rec.YEARS)
    if years and not moved:return None
    if not moved and re.search(r"\b(?:semesters?|terms?|common|shared|same)\b",q):
        return None
    if re.search(r"\b(?:ar ?\d+|credits?|marks?|fees?|attendance|electives?|labs?|laboratories|practicals?|placements?|units?|prerequisites?|faculty|only theory)\b",q):
        return None
    years=years or list(rec.YEARS)
    left,right=branches
    for folder in (rec.DOCUMENTS,):
        try:sections=rec.semester_map(folder)
        except rec.READ_ERRORS:continue
        a,b=(schedule(sections,code,years) for code in branches)
        if a and b:break
    else:
        return f"I couldn't verify both {left} and {right} schedules in Syllabus.docx. Please specify a year."
    source=("lookup_sources/" if folder==rec.BACKUP else "")+"Syllabus.docx"
    out=[]
    if moved:
        out.append(f"Shared titles scheduled at different times in {left} and {right}")
        for key in a:
            if key not in b:continue
            a_only=[t for t in a[key] if t not in b[key]]
            b_only=[t for t in b[key] if t not in a[key]]
            if not a_only or not b_only:continue
            def when(times):return ", ".join(y+"-"+s for y,s in times)
            out.append(f"- {a[key][a_only[0]]} ({left} {when(a_only)}, {right} {when(b_only)})")
        if len(out)==1:out.append("No matching titles in different semesters were found.")
        out.append("Periods show year–semester. Matching uses course titles, ignoring lab name variations and elective slots.")
    else:
        names={excel.value(row,'Code','Department Code').upper():excel.value(row,'Department','Department Name')
               for sheet,row in excel.records("Departments") if excel.norm(sheet)=="departments"}
        out.append(" vs ".join(f"{code} — {names.get(code) or code}" for code in branches))
        out.append("Examples of different course titles in the syllabus. Similar courses can have different names.")
        for year in years:
            lines=[]
            for branch,own,other in [(left,a,b),(right,b,a)]:
                distinct=[label for k,slots in own.items() if k not in other
                          for (y,s),label in slots.items() if y==year]
                if distinct:lines.append(branch+": "+"; ".join(distinct[:3]))
            if lines:out.append("Year "+year+"\n"+"\n".join(lines))
        if len(out)==2:out.append("No distinct named entries found.")
        out.append("Department names: Departments.xlsx")
    out.append("Source: "+source+" (combined AR23/AR25 guide)")
    return "\n".join(out)


def separate_numbered(text):
    # Separate pasted list labels, including a Markdown-escaped period. Leave decimal values intact.
    text=re.sub(r"(?m)^\s*\d{1,3}\\?[.)]\s+(?=[A-Za-z])",lambda m:"" if m.start()==0 else "; ",text.strip())
    text=re.sub(r"(?<=[?!.;])\s+\d{1,3}\\?[.)]\s+(?=[A-Za-z])","; ",text)
    return re.sub(r"[?!.;]\s*;\s*", "; ",text).strip(" ;")
