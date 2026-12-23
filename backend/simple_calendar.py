import re
from datetime import date, datetime, timedelta
from functools import lru_cache
from layout import EXCEL
from time import monotonic
from zipfile import BadZipFile
from openpyxl import load_workbook

FILE = EXCEL / "Calendar.xlsx"
MONTHS = "january february march april may june july august september october november december".split()
SHORT_MONTHS = {m[:3]: m for m in MONTHS}
SHORT_MONTHS["sept"] = "september"
DIGITS = {word: str(i) for i, word in enumerate("zero one two three four five six seven eight nine".split())}
ALIASES = {
    "republic date": "republic day", "independence date": "independence day",
    "ogadi": "ugadi", "ogadhi": "ugadi", "ogaadi": "ugadi", "ugadhi": "ugadi",
    "vagadhi": "ugadi", "zogadhi": "ugadi", "yugadi": "ugadi",
    "makarsan kramthi": "makara sankranti", "makar sankranti": "makara sankranti",
    "makara sankranthi": "makara sankranti", "sankranti": "makara sankranti",
    "sankranthi": "makara sankranti", "deepavali": "diwali", "diwali festival": "diwali",
}
pending_month, repeat_until = "", 0


def clean(text):
    return " ".join(re.findall(r"[a-z0-9]+", text.lower().replace("'", "").replace("’", "")))


def normalize(question):
    q = clean(question)
    q = re.sub(r"^(?:van|vanne|one|1|when he|and) (is|was) ", r"when \1 ", q)
    q = re.sub(r"\b(?:tomaro|tomoro|tomorow|tommorrow|tomorro)(s?)\b", r"tomorrow\1", q)
    q = re.sub(r"^(?:for this|is|was) ((?:today|yesterday|tomorrow)s? date)$", r"\1", q)
    return " ".join(SHORT_MONTHS.get(word, word) for word in q.split())


@lru_cache(maxsize=1)
def read_calendar(modified):
    book = load_workbook(FILE, read_only=True, data_only=True)
    dates, events = {}, {}
    try:
        for sheet in book:
            if not sheet.title.isdigit():
                continue
            for row in sheet.iter_rows(min_row=8, max_col=8, values_only=True):
                if not isinstance(row[1], datetime):
                    continue
                day = row[1].date()
                labels = []
                for col in (4, 6):
                    for name in str(row[col] or "").split(","):
                        name = name.strip()
                        if name:
                            label = name + (" (tentative)" if row[col + 1] == "Tentative" else "")
                            labels.append(label)
                            events.setdefault(clean(name), []).append((day, label))
                text = day.strftime("%A, %d %B %Y. ") + (", ".join(labels) or "No festival listed.")
                if day.weekday() == 5 and 8 <= day.day <= 14:
                    text += " Second Saturday."
                    dates[(day.year, day.month)] = day.strftime("%A, %d %B %Y.")
                dates[day] = text
    finally:
        book.close()
    return dates, events


def spoken_year(text):
    text = " ".join(DIGITS.get(word, word) for word in text.split())
    text = re.sub(r"\b(?:twenty|2 thousand(?: and)?) (?=twenty\b|thirty\b|\d{2}$)", "20 ", text, count=1)
    text = re.sub(r"\b20 twenty (\d)$", r"202\1", text)
    text = re.sub(r"\b20 twenty$", "2020", text)
    text = re.sub(r"\b20 thirty$", "2030", text)
    return re.sub(r"\b(2 0 \d \d|20 \d\d|20 \d \d)$", lambda m: m[0].replace(" ", ""), text)


def saturday_reply(q, dates):
    global pending_month, repeat_until
    month = pending_month if monotonic() < repeat_until else ""
    pending_month, repeat_until = "", 0
    match = re.fullmatch(
        r"(?:(?:when is|when was|what is|what was|what date is|tell me) )?"
        r"(?:the )?(?:second|2nd|2) (?:saturday|started day|satur day)"
        r"(?: (?:of|in|for))?(?: (.*))?", q)
    if match:
        period = spoken_year(match[1] or "")
    elif month:
        period = spoken_year(re.sub(r"^(?:the year is|year|its) ", "", q))
        if re.fullmatch(r"[\d ]+", period):
            period = month + " " + period
        elif not re.fullmatch(r"[a-z]+ \d{4}", period) or period.split()[0] not in MONTHS:
            return None
    else:
        return None
    month, _, year = period.partition(" ")
    if month not in MONTHS:
        pending_month, repeat_until = "?", monotonic() + 45
        return "Which month and year for the second Saturday?", ""
    if not re.fullmatch(r"\d{4}", year):
        pending_month, repeat_until = month, monotonic() + 45
        return f"Which year for {month.title()}? Please say the four digits separately.", ""
    result = dates.get((int(year), MONTHS.index(month) + 1))
    return result or f"My Excel calendar has no entry for {month.title()} {year}.", ""


def date_reply(key, dates):
    period = re.fullmatch(r"([a-z]+) (\d{4})", key)
    if period and period[1] in MONTHS and int(period[2]) > 0:
        first = date(int(period[2]), MONTHS.index(period[1]) + 1, 1)
        if first not in dates: return "No Excel entry for this month.", ""
        answer = first.strftime("%B %Y starts on %A.")
        second = dates.get((first.year, first.month))
        if second:
            answer += " The second Saturday is " + second.partition(", ")[2]
        return answer, ""
    match = re.fullmatch(r"([a-z]+) (\d{1,2})(?: (.+))?", key)
    if match:
        month, day, year = match.groups()
    else:
        match = re.fullmatch(r"(\d{1,2}) ([a-z]+)(?: (.+))?", key)
        if not match:
            return None
        day, month, year = match.groups()
    if month not in MONTHS:
        return None
    year = spoken_year(year or "")
    if not re.fullmatch(r"\d{4}", year):
        return "Please repeat the date with the day, month and four-digit year.", ""
    try:
        value = date(int(year), MONTHS.index(month) + 1, int(day))
    except ValueError:
        return "That date is invalid. Please check the day, month and year.", ""
    return dates.get(value, "No Excel entry for this date."), ""


def _existing_calendar_reply(question):
    q = normalize(question)
    if re.fullmatch(r"(?:why|what) (?:these|is) (?:two days|todays) (?:did|deed)", q):
        return "I didn't catch that. Please repeat your question.", ""
    today = date.today()
    try:
        dates, events = read_calendar(FILE.stat().st_mtime_ns)
    except (OSError, BadZipFile, ValueError, KeyError):
        if re.search(r"\b(festivals?|date|calendar|saturday|started day)\b", q) or (
            any(word in MONTHS for word in q.split()) and re.search(r"\b\d{4}\b", q)
        ):
            return "Please check Calendar.xlsx.", ""
        return None

    saturday = saturday_reply(q, dates)
    if saturday is not None:
        return saturday

    if re.fullmatch(r"\d{1,2}", q):
        return "I only heard a number. Please repeat the full question.", ""
    key = re.sub(r"^(?:(?:when|what) (?:is|was)|whats|what s|is on|was on|"
                 r"(?:which|what|part) (?:festival|day|date) (?:is|was|will be)(?: on)?) ", "", q)
    key = key.removeprefix("the ").removeprefix("date of ")
    key = re.sub(r"(?<=\d)(st|nd|rd|th)\b", "", key)
    key = re.sub(r" (in|for) (\d{4})$", r" \2", key)
    if q in ("what day is it", "what date is it") or key in (
        "date", "current date", "is there a festival today", "any festival today"
    ):
        key = "today"
    for word, offset in [("today", 0), ("tomorrow", 1), ("yesterday", -1)]:
        if key in (word, word + "s date", word + " date", "date " + word, "it " + word):
            day = today + timedelta(days=offset)
            return dates.get(day, "No Excel entry for this date."), ""
    result = date_reply(key, dates)
    if result is not None:
        return result

    if re.match(r"^(?:which|what|part) festival (?:is|was) on ", q) and re.search(r"\d", key):
        return "Please repeat the day, month and year.", ""
    if key not in events:
        key = re.sub(r" (?:in|for) (\d{4})$", r" \1", spoken_year(key))
    year = re.search(r" (\d{4})$", key) if key not in events else None
    name = key[:year.start()] if year else key
    if name not in events:
        name = ALIASES.get(name, name)
    if name not in events:
        return None
    matches = sorted(events[name])
    if year:
        matches = [(d, n) for d, n in matches if d.year == int(year[1])]
    elif q.startswith("when was"):
        matches = [(d, n) for d, n in matches if d < today][-1:]
    else:
        matches = [(d, n) for d, n in matches if d >= today][:1]
    answer = ", ".join(f"{n} on {d:%d %B %Y}" for d, n in matches)
    return answer or "No matching date in the calendar.", ""


def calendar_reply(question):
    """Return (answer, auxiliary_text), or None for a non-calendar question."""
    q = normalize(question)
    # Relative dates use the computer clock, not the spreadsheet or the LLM.
    key = re.sub(r"^(?:what is|whats|what s|tell me|give me) ", "", q)
    key = key.removeprefix("the ")
    if q in ("what day is it", "what date is it") or key in ("date", "current date"):
        key = "today"
    for word, offset in (("today", 0), ("tomorrow", 1), ("yesterday", -1)):
        if key in (word, word + "s date", word + " date", "date " + word, "day " + word):
            day = date.today() + timedelta(days=offset)
            return read_calendar(FILE.stat().st_mtime_ns)[0].get(day, "No Excel entry for this date."), ""

    # List recorded festivals for a requested month and year.
    month_names = "|".join(MONTHS)
    month = re.search(r"\b(" + month_names + r") (\d{4})\b", spoken_year(q))
    if month and re.search(r"\bfestivals\b", q):
        year, number = int(month[2]), MONTHS.index(month[1]) + 1
        if not 1 <= year <= 9999:
            return "Please provide a valid year.", ""
        label = f"{month[1].title()} {year}"
        try:
            dates, events = read_calendar(FILE.stat().st_mtime_ns)
        except (OSError, BadZipFile, ValueError, KeyError):
            return "Please check Calendar.xlsx.", ""
        covered = {d for d in dates if isinstance(d, date)
                   and d.year == year and d.month == number}
        if not covered:
            return f"My Excel calendar has no date entries for {label}.", ""
        matches = sorted({(d, name) for rows in events.values() for d, name in rows
                          if d.year == year and d.month == number})
        from calendar import monthrange
        note = "" if len(covered) == monthrange(year, number)[1] else " Calendar coverage is incomplete."
        if not matches:
            return f"No festivals are listed for {label} in my Excel calendar." + note, ""
        items = "; ".join(f"{name} on {d:%d %B}" for d, name in matches)
        return f"Festivals listed for {label}: {items}." + note, ""

    # Keep the original individual festival and date handling.
    # Do not intercept ordinary college date questions when the file is missing.
    if not FILE.is_file():
        if re.search(r"\b(?:festival|festivals|calendar|second saturday)\b", q):
            return "Please check Calendar.xlsx.", ""
        return None
    return _existing_calendar_reply(question)


