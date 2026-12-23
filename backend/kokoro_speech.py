"""Local English speech and word timing. No remote services or audio files."""
from pathlib import Path
import json
import re
import unicodedata

import numpy as np
import onnxruntime as ort

DATA = Path(__file__).resolve().parents[1] / 'models' / 'kokoro_aitam'
VOICES = {'George': ('bm_george', 'gb'), 'Heart': ('af_heart', 'us')}
# Speech only. Keep the original text and its character offsets for live captions.
COLLEGE_NAME = "Aditya Institute of Technology and Management"
_FULL = r"Aditya\s+Institute\s+of\s+Technology\s+(?:and|&)\s+Management"
_SHORT = r"\bA\.?I\.?T\.?A\.?M\b"
_REDUNDANT = re.compile(
    rf"{_SHORT}\s*(?:(?:stands\s+for|means|is\s+short\s+for|is\s+the\s+short\s+form\s+of)\s+|[(:=,–—-]\s*)?(?={_FULL}\b)"
    rf"|{_FULL}(?:,?\s+Tekkali)?\s*\(\s*(?P<suffix>{_SHORT})\.?\s*\)", re.I
)


def college_words(answer, words):
    """Omit a redundant abbreviation only when the full name appears beside it."""
    skip = [m.span('suffix') if m.group('suffix') else m.span() for m in _REDUNDANT.finditer(answer)]
    offset = index = 0
    for raw, spoken in words(answer):
        end = offset + len(raw)
        while index < len(skip) and skip[index][1] <= offset:
            index += 1
        if spoken and index < len(skip):
            left, right = skip[index]
            # A web display piece can include whitespace or a silent source before the word.
            at = offset + len(raw.rstrip()) - len(spoken.lstrip("([«“"))
            if left <= at < right or (left < end and right > offset and re.fullmatch(r"\W*A\.?I\.?T\.?A\.?M\W*", spoken, re.I)):
                spoken = ''
        offset = end
        yield raw, spoken


ONES = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split()
TENS = 'zero ten twenty thirty forty fifty sixty seventy eighty ninety'.split()


def number(s):
    if len(s) > 12 or (len(s) > 1 and s[0] == '0'):
        return ' '.join(ONES[int(i)] for i in s)
    n = int(s)
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + (' ' + ONES[n % 10] if n % 10 else '')
    for scale, word in [(10**9,'billion'),(10**6,'million'),(1000,'thousand'),(100,'hundred')]:
        if n >= scale:
            q, r = divmod(n, scale)
            return number(str(q)) + ' ' + word + (' ' + number(str(r)) if r else '')


# Identify Roman numerals from their academic labels.
# Read the whole line first because the caption player sends one word at a time.
_ROMAN = r"(?<!\w)(?:[IVXivx]{1,8}|[Ⅰ-Ⅻⅰ-ⅻ])(?!\w)"
_RVALUE = {tens + ones: i * 10 + j
           for i, tens in enumerate(("", "X", "XX", "XXX"))
           for j, ones in enumerate(("", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX"))
           if i or j}
_ORDINAL = "zero first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split()
_LABEL = r"(?:semesters?|sems?\.?|years?|yrs?\.?|units?|modules?|parts?|chapters?|sections?|phases?|levels?|terms?|papers?|volumes?|class(?:es)?|electives?|labs?|experiments?|stages?|groups?|categories|category|speciali[sz]ations?|direct form)"
_AFTER = re.compile(rf"\b{_LABEL}[ \t]*[:.\-–—]?[ \t]*[(*\[]*$", re.I)
_BEFORE = re.compile(r"^[)\]*]*[ \t-]+(?:semester|sem|year|yr|term)\b", re.I)
_JOIN = re.compile(r"^[ \t]*(?:,|and|or|&|to|through|[-–—/])[ \t]*[(*\[]*$", re.I)
_CODE = re.compile(r"(?<![\w-])(IV|III|II|I)[-–](II|I)(?![\w-])")
_VERB = re.compile(r"^\s+(?:am|was|have|had|do|did|need|want|think|know|like|studied|took|completed|passed|failed|joined|attended|learned|got|found|enrolled|recommend)\b", re.I)


def roman_readings(text):
    """Map original character spans to speech. Never edit the displayed answer."""
    labels = {}
    previous = None
    for match in re.finditer(_ROMAN, text):
        a, b = match.span()
        symbol = unicodedata.normalize("NFKC", match[0]).upper()
        value = _RVALUE.get(symbol)
        if not value:
            continue
        before, after = text[max(0, a-75):a], text[b:b+60]
        if symbol == "I" and (_VERB.match(after) or after.startswith(("'", "’"))
                              or re.search(r"\b(?:this|last|that|every|each|next) (?:semester|term|year|class)\s+$", before, re.I)):
            continue
        # "Semester one (I)" and "Semester 1 (I)" already have a spoken number.
        if re.search(rf"\b{_LABEL}\s+(?:{number(str(value))}|{value})\s*\($", before, re.I) and after.startswith(")"):
            labels[a, b] = ""
        elif re.search(rf"\b{_LABEL}\s*$", before, re.I):
            labels[a, b] = number(str(value))
        elif _BEFORE.match(after) and value < len(_ORDINAL):
            labels[a, b] = _ORDINAL[value]
        elif (_AFTER.search(before)
              or re.search(r"\b(?:PE|OE|PCE|OEC|PEC|DMM|SOM)-$", before)
              or (previous is not None and _JOIN.fullmatch(text[previous:a]))
              or re.search(r"\b(?:development|mathematics|physics|chemistry|english|programming|engineering|design|project|materials|machine members|field work)\s*[-–—]\s*$", before, re.I)
              or (re.search(r"(?:½|half|1/2)\s+of\s+$", before, re.I) and "unit" in before.lower())):
            labels[a, b] = number(str(value))
        else:
            continue
        previous = b
    for match in _CODE.finditer(text):
        year, sem = (number(str(_RVALUE[s])) for s in match.groups())
        before = text[max(0, match.start()-45):match.start()]
        is_range = bool(_AFTER.search(before)) and not re.search(r"\byear\s*\(\s*$", before, re.I)
        # A range such as "Semesters I-II" uses a single caption token.
        labels.pop(match.span(1), None)
        labels.pop(match.span(2), None)
        labels[match.span()] = f"{year} to {sem}" if is_range else f"year {year} semester {sem}"
    return labels


def academic_words(answer, words):
    """Keep every raw caption and silent citation intact, including UTF-16 timing offsets."""
    labels = roman_readings(answer)
    offset = 0
    for raw, spoken in college_words(answer, words):
        if spoken and labels:
            start = raw.rfind(spoken)
            if start >= 0:
                base = offset + start
                def render(m):
                    return labels.get((base+m.start(), base+m.end()), m[0])
                spoken = re.sub(rf"(?:{_CODE.pattern})|(?:{_ROMAN})", render, spoken)
        offset += len(raw)
        yield raw, spoken


def expand(s):
    # The direct synthesis API can receive a whole phrase instead of word pieces.
    if re.search(r"[IVXivxⅠ-Ⅻⅰ-ⅻ]", s) and (len(s.split()) > 1 or "-" in s or "–" in s or "(" in s or ":" in s):
        for (a,b), reading in sorted(roman_readings(s).items(), reverse=True):
            s = s[:a] + reading + s[b:]
    s = unicodedata.normalize('NFKD', s.replace('’',"'"))
    s = ''.join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r'(?<=\d),(?=\d)', '', s)
    s = re.sub(r'\b(\d{1,2}):(\d\d)\b', lambda m: str(int(m[1])) + (' '+m[2] if m[2]!='00' else ''), s)
    s = re.sub(r'\b(\d+)\.(\d+)',lambda m: m[1]+' point '+' '.join(m[2]),s)
    s = re.sub(r'(?i)\bPh\.?D\b\.?','P H D',s)
    s = re.sub(r'(?i)\b([bm])\.?tech\b',lambda m:m[1].upper()+' tech',s)
    s = re.sub(r'(?i)\b(Dr|Prof|Mr|Mrs|Ms)\.',lambda m:dict(dr='doctor',prof='professor',mr='mister',mrs='missus',ms='miz')[m[1].lower()],s)
    s = re.sub(r'\b([APap])\.?[Mm]\b\.?',lambda m:m[0] if m[0]=='am' else m[1].upper()+' M',s)
    s = re.sub(r'\b([A-Z])\.',r'\1 ',s)
    s = re.sub(r'[0-9]+',lambda m:' '+number(m[0])+' ',s)
    return s.replace('%',' percent ').replace('&',' and ').replace('+',' plus ').replace('=',' equals ').replace('/',' ').replace('—',',').replace('–',',').replace('@',' at ')


# A small transliteration fallback for names absent from both dictionaries.
SOUNDS = dict(zip('abcdefghijklmnopqrstuvwxyz',
    'ə b k d ɛ f ɡ h ɪ ʤ k l m n ɒ p k ɹ s t ʊ v w ks j z'.split()))
SOUNDS.update(aa='ɑː',ee='iː',oo='uː',ai='I',ou='W',sh='ʃ',ch='ʧ',th='t',dh='d',
              ph='f',kh='k',gh='ɡ',ng='ŋ',bh='b',ck='k',au='ɔː',sr='sɹ',ri='ɹi')
SOUNDS.update(tion='ʃən',sion='ʒən',ing='ɪŋ',esh='eɪʃ',eshwar='eɪʃwəɹ')


def fallback(word):
    word = word.lower().replace("'",'')
    sounds = []
    while word:
        for size in (6,4,3,2,1):
            if len(word) >= size and word[:size] in SOUNDS:
                p = SOUNDS[word[:size]]
                if not sounds or sounds[-1] != p:
                    sounds.append(p)
                word = word[size:]
                break
        else:
            word = word[1:]
    return re.sub(r'[əɛɪɒʊɑiuɔAIW]',lambda m:'ˈ'+m[0],''.join(sounds),count=1)


class Speaker:
    def __init__(self, name, rate=22050):
        self.rate = rate
        self.vocab = json.loads((DATA/'vocab.json').read_text('utf8'))
        with np.load(DATA/'voices.npz',allow_pickle=False) as f:
            self.styles = {k:f[k] for k,_ in VOICES.values()}
        self.dictionaries = {}
        self.select(name)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        options.inter_op_num_threads = 1
        options.log_severity_level = 3
        self.model = ort.InferenceSession(str(DATA/'speech.onnx'),options,providers=['CPUExecutionProvider'])

    def select(self, name):
        key, lang = VOICES[name]
        if lang not in self.dictionaries:
            words = {}
            for part in ('silver','gold'):
                words.update(json.loads((DATA/f'{lang}_{part}.json').read_text('utf8')))
            self.dictionaries[lang] = words
        self.lex = self.dictionaries[lang]
        self.name, self.key = name, key

    def word(self, w):
        low = w.lower()
        names = {'srinivasa':'sɹiːnɪvˈɑːsə','rao':'ɹˈW','tekkali':'tˈɛkəli',
                 'ramesh':'ɹəmˈAʃ','yegireddi':'jɛɡɪɹˈɛdi'}
        if low in names:
            return names[low]
        if low in ('aitam', "aitam's"):
            return self.phones(COLLEGE_NAME) + ("s" if low.endswith("'s") else "")
        if w in ('CIVIL','MECH','GATE','NEET','CAT','MAT'):
            w = low
        if w.isupper() and (len(w) < 7 or low not in self.lex):
            return ' '.join(self.lex[c] for c in w if c.isalpha())
        if w == 'a':
            return 'ə'
        if w == 'the' or w == 'The':
            return 'ðə'
        if w == 'to':
            return 'tə'
        p = self.lex.get(w) or self.lex.get(low) or self.lex.get(w.title())
        if isinstance(p,dict):
            p = p.get('DEFAULT') or next((v for v in p.values() if isinstance(v,str)),None)
        if not p:
            # Restore base forms for regular inflections missing in the lexicon.
            for suffix, replacements in [("'s",['']),('ies',['y']),('s',['']),('es',['']),
                                         ('ing',['','e']),('ed',['','e'])]:
                if not low.endswith(suffix):
                    continue
                stem = low[:-len(suffix)]
                for ending in replacements:
                    base = stem + ending
                    if not base or not self.lex.get(base):
                        continue
                    root = self.word(base)
                    if suffix == 'ing':
                        return root+'ɪŋ'
                    if suffix == 'ed':
                        return root+('ɪd' if root.endswith(('t','d')) else
                                     't' if root.endswith(tuple('pkfsʃʧθ')) else 'd')
                    return root+('ɪz' if root.endswith(tuple('szʃʒʧʤ')) else
                                 's' if root.endswith(tuple('ptkfθ')) else 'z')
        return p or fallback(low)

    def phones(self, spoken):
        spoken = re.sub(_SHORT, "AITAM", spoken, flags=re.I)
        pieces = []
        for part in re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)*|[.,?!:;]",expand(spoken)):
            if part[0].isalpha():
                pieces.append(self.word(part))
            elif pieces:
                pieces[-1] += part
        p = ' '.join(pieces)
        if self.name == 'George':
            p = p.replace('Q','əʊ')
        return ''.join(c for c in p if c in self.vocab).strip()

    def batches(self, answer, words):
        # Preserve display text exactly, even for silent sources and very long tokens.
        batch, size = [], 0
        for raw, spoken in academic_words(answer, words):
            if spoken in ('am','am.','am,') and batch and re.search(r'\d:\d\d$',batch[-1][0]):
                spoken = 'A M'+spoken[2:]
            ph = self.phones(spoken) if spoken else ''
            if not ph:
                if batch:
                    prev, sounds = batch[-1]
                    batch[-1] = (prev+raw,sounds)
                else:
                    batch.append((raw,''))
                continue
            if size and ('\n' in raw or (size>45 and batch[-1][1].endswith(('.','?','!'))) or
                         size+len(ph)+1>210 or (size>115 and batch[-1][1].endswith((',',':',';')))):
                yield batch
                batch, size = [], 0
            while len(ph)>300:
                cut = ph.rfind(' ',1,300)
                if cut < 1:
                    cut = 300
                yield batch+[(raw,ph[:cut])]
                raw, ph, batch, size = '', ph[cut:].lstrip(), [], 0
            batch.append((raw,ph))
            size += len(ph)+1
        if batch:
            yield batch

    def prepare(self, batch):
        text, positions = '', []
        for raw, ph in batch:
            if ph and text:
                text += ' '
            positions.append((len(text),raw))
            text += ph
        if not text:
            return b'',[(0,s) for _,s in positions]
        if text[-1] not in '.?!,;:':
            text += '.'
        ids = [self.vocab[c] for c in text]
        feed = dict(tokens=np.array([[0]+ids+[0]],dtype=np.int64),
                    style=self.styles[self.key][len(ids)],speed=np.array([.955],np.float32))
        audio, lengths = self.model.run(None,feed)
        x = audio.reshape(-1)
        lengths = lengths.reshape(-1)
        if len(lengths)!=len(ids)+2 or not np.isfinite(x).all():
            raise ValueError('Invalid Kokoro output')
        samples = np.cumsum(lengths)*len(x)/float(lengths.sum())
        active = np.flatnonzero(abs(x)>.003)
        if not active.size:
            raise ValueError('Silent synthesis')
        start = max(0,int(active[0])-1250)
        x = x[start:int(active[-1])+2550].copy()
        n = min(len(x)//2,250)
        if n:
            x[:n] *= np.linspace(0,1,n)
            x[-n:] *= np.linspace(1,0,n)
        # Consistent speech levels with a smooth limiter on peaks.
        x *= min(5.,.146/max(.00001,float(np.sqrt(np.mean(x*x)))))
        x = .93*np.tanh(x/.93)
        if self.rate != 24000:
            x = np.interp(np.arange(0,len(x),24000/self.rate),np.arange(len(x)),x)
        pcm = (x*32767).astype('<i2').tobytes()
        cues = [(min((len(x)-1)/self.rate,max(0.,(samples[i]-start)/24000)),s)
                for i,s in positions]
        return pcm,cues
