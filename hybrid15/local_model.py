"""Offline inference only. Direct loopback HTTP, no proxy, redirect, pull or web client."""
import re, json, math, time, http.client
from functools import lru_cache
from layout import DB
import reply_flow

MODEL = "llama3.2:3b"
EMBED = "nomic-embed-text"
# Intent descriptions, not training questions or stored answers.
TOPICS = {
    "hod": "department leadership, head of department, department chair, academic branch in charge",
    "faculty": "faculty roster, teaching personnel, headcount of instructors, faculty strength and qualifications",
    "seats": "sanctioned student intake, undergraduate seats, enrolment capacity for a branch",
    "admission": "admissions process, counselling, applying to the institute, certificates for reporting",
    "library": "college library opening times, book shelves, call numbers and library catalogue",
    "hostel": "student hostel, dormitory accommodation, residential facilities, mess fees and amenities",
    "syllabus": "academic course curriculum, semester syllabus, subject list, laboratory practicals",
    "scholarship": "college scholarships, tuition assistance, reimbursement, financial aid and merit concessions",
    "attendance": "minimum attendance requirement, attendance shortage, exam eligibility and condonation",
    "general": "general knowledge, teaching a concept, programming help, mathematics, definition, explanation"
}

def api(path, payload=None, timeout=60):
    conn=http.client.HTTPConnection("127.0.0.1",11434,timeout=timeout)
    try:
        body=None if payload is None else json.dumps(payload).encode()
        conn.request("GET" if payload is None else "POST", "/api/"+path, body, {"Content-Type":"application/json"})
        r=conn.getresponse()
        data=r.read(2_000_001)
        if len(data)>2_000_000: raise ValueError("Oversized local reply")
        if r.status!=200:
            raise OSError("Ollama HTTP "+str(r.status))
        return json.loads(data)
    finally:
        conn.close()

FAIL=(OSError,ValueError,KeyError,IndexError,TypeError,http.client.HTTPException)

def unit(v):
    length=math.sqrt(sum(x*x for x in v))
    if not length:
        raise ValueError("Empty vector")
    return tuple(x/length for x in v)

@lru_cache(maxsize=1)
def anchors():
    vectors=api("embed",{"model":EMBED,"input":list(TOPICS.values()),"keep_alive":"10m"},25)["embeddings"]
    if len(vectors)!=len(TOPICS):
        raise ValueError("Incomplete intent index")
    return {name:unit(v) for name,v in zip(TOPICS,vectors)}

@lru_cache(maxsize=10)
def vector(text):
    try:
        return api("embed",{"model":EMBED,"input":text,"keep_alive":"10m"},30)["embeddings"][0]
    except FAIL:
        return api("embeddings",{"model":EMBED,"prompt":text},30)["embedding"]

def closest(text):
    index=anchors()
    x=unit(vector(text))
    scores=sorted(((sum(a*b for a,b in zip(x,y)),name) for name,y in index.items()
                   if len(x)==len(y)),reverse=True)
    if len(scores)<2:
        return None
    high,name=scores[0]
    if high<0.60 or high-scores[1][0]<0.045:
        return None
    return name

import os, sys, shutil, subprocess
from pathlib import Path

def installed():
    try:
        return {m['name'] for m in api("tags",timeout=1)['models']}
    except FAIL:
        return None

def ensure_local():
    if sys.platform!='win32' or installed() is not None:
        return
    exe=Path(os.environ.get("LOCALAPPDATA",""))/"Programs"/"Ollama"/"ollama.exe"
    if not exe.is_absolute() or not exe.is_file():
        return
    try:
        subprocess.Popen([str(exe),"serve"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW,
            env=dict(os.environ,OLLAMA_HOST="127.0.0.1:11434",OLLAMA_NO_CLOUD="1"))
        for _ in range(10):
            time.sleep(.35)
            if installed() is not None: break
    except OSError:
        pass

def status():
    models=installed()
    if models is None:return "Open Ollama locally to enable general answers. College lookups still work."
    if MODEL not in models:return "Missing local "+MODEL+". Check ollama list. College lookups still work."
    return "Ready | "+MODEL+" | "+EMBED+(" ready" if any(m.split(':')[0]==EMBED for m in models) else " unavailable")

def general(text,style,previous,timeout):
    words={'short':35,'auto':110,'detailed':200}[style]
    system=('Answer general learning questions in simple English, within '+str(words)+' words. '
            'Use plain text. Never invent sources, college details or current news. '
            'Do not answer questions about any specific institution. State uncertainty when needed.')
    messages=[dict(role='system',content=system)]
    if previous:
        messages.extend([dict(role='user',content=previous[0][:1200]),
                         dict(role='assistant',content=previous[1][:1800])])
    messages.append(dict(role='user',content=text))
    args=dict(model=MODEL,stream=False,messages=messages,keep_alive='5m',
              options=dict(temperature=0.15,num_predict=words*3+80,num_ctx=4096))
    try:
        return reply_flow.generate(api, args, timeout)
    except FAIL+(AttributeError,):
        if reply_flow.cancelled():
            raise reply_flow.Cancelled()
        info=status()
        if info.startswith("Ready"):info="Local Llama could not finish. Try a shorter question or restart Ollama."
        return None,info

# The v13 index suggests locations only. Never display an unchecked index excerpt.
@lru_cache(maxsize=1)
def collection():
    import tempfile,chromadb
    from chromadb.config import Settings
    global snapshot,client
    snapshot=tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    dest=Path(snapshot.name)/'index'
    shutil.copytree(DB,dest)
    client=chromadb.PersistentClient(path=str(dest),settings=Settings(anonymized_telemetry=False))
    return client.get_collection("aitam_college_information",embedding_function=None)

def find_passage(text):
    """Use Chroma for candidate selection and current Word files for the answer."""
    import evidence as ev
    try:
        data = collection().query(query_embeddings=[vector(text)], n_results=6,
                                  include=['documents', 'metadatas'])
    except Exception:
        return "Semantic search unavailable. Check ChromaDB, the index and local nomic-embed-text. Ordinary document lookups still work."
    indexed = {}
    if not data or not data.get('metadatas') or not data.get('documents'):
        return ev.UNKNOWN
    hits = zip(data['metadatas'][0] or [], data['documents'][0] or [])
    for position, (meta, chunk) in enumerate(hits):
        filename = meta.get('file') if isinstance(meta, dict) else None
        if isinstance(filename, str) and isinstance(chunk, str):
            indexed.setdefault(filename, []).append((position, ' '.join(chunk.split())))
    return ev.search(text, indexed=indexed)

# Semantic routing for department records. These descriptions contain no college facts.
# Use competing categories so an unrelated request can win and be rejected.
DEPARTMENT_INTENTS = {
    "hod": (
        "name of the leader responsible for the academic department, its head or chair",
        "person who oversees the branch, directs it and is in charge of the department",
    ),
    "faculty": (
        "total number of instructors in the department, size of its teaching team",
        "department faculty headcount and strength of academic teaching staff",
    ),
    "seats": (
        "approved annual student intake and sanctioned seats for the degree programme",
        "branch admission capacity, number of new students the programme can accept",
    ),
    "other": (
        "student enrolment, remaining vacancies, quotas, fees or admissions counselling",
        "deputy, course teacher, laboratory supervisor, placement coordinator or contact details",
        "syllabus, subject, definition, location, general explanation or programming help",
    ),
}
INTENT_MIN_COSINE = 0.62
INTENT_MIN_GAP = 0.045


def _intent_vectors(texts):
    # Batch the short labels in one local request. Do not download models.
    response = api("embed", {"model": EMBED, "input": ["classification: " + t for t in texts],
                             "keep_alive": "10m"}, timeout=6)
    values = response["embeddings"]
    if len(values) != len(texts):
        raise ValueError("Incomplete embedding response")
    result = []
    for vector_data in values:
        if not isinstance(vector_data, list) or not vector_data or not all(
                isinstance(n, (float, int)) and math.isfinite(n) for n in vector_data):
            raise ValueError("Invalid embedding response")
        result.append(unit(vector_data))
    return result


@lru_cache(maxsize=1)
def _department_index():
    labels = [(kind, title) for kind, titles in DEPARTMENT_INTENTS.items() for title in titles]
    values = _intent_vectors([title for _, title in labels])
    return tuple((kind, vector) for (kind, _), vector in zip(labels, values))


def department_intent(text):
    """Return a candidate intent only. The caller checks scope and reads the workbook."""
    try:
        index = _department_index()
        query, = _intent_vectors([text])
        scores = {}
        for kind, vector_data in index:
            if len(query) != len(vector_data):
                return None
            cosine = sum(a*b for a, b in zip(query, vector_data))
            scores[kind] = max(cosine, scores.get(kind, -1.0))
        ranked = sorted(scores, key=scores.get, reverse=True)
        if len(ranked) < 2:
            return None
        best, second = ranked[:2]
        if (best == "other" or scores[best] < INTENT_MIN_COSINE
                or scores[best] - scores[second] < INTENT_MIN_GAP):
            return None
        return best
    except FAIL + (OverflowError, AttributeError):
        return None
