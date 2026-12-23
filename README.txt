AITAM | Autonomous AI Assistance
Documents only · version 14 · Windows x64

START
Extract the entire ZIP to a short path such as D:\ so that D:\AITAM contains
Start_Web.cmd. Keep this copy separate from any previous project folder.

1. Close your older local web server with Ctrl+C if it still uses port 8000.
2. Double-click Run_Tests.cmd. This checks the records, routing, synthetic
   microphone data and local files. If Python cannot start, see Setup below.
3. Double-click Start_Web.cmd, keep the window open and visit
   http://127.0.0.1:8000/ . Refresh with Ctrl+F5. Look for "Documents only".
   New chat starts a separate conversation. The old site's chat history has
   a different browser storage key and is not removed.
4. For continuous speech, use Start_AITAM.cmd and press Enter. Type T for text.
   In CMD from this folder, you can also run
     Start_AITAM.cmd --check
     Start_AITAM.cmd --text
     Start_AITAM.cmd --test-mic
     Start_AITAM.cmd --voice
     Start_AITAM.cmd --voice --strict
   Use /voice, /text, /check, /history, /clear, /repeat and exit in the console.

SETUP
Launchers look for a local .venv, the preserved runtime\.venv and the
previous installations on D:. Paths are in tools\environment.cmd.
The original virtual environment depends on the original 64-bit Python 3.13
installation. A copied environment may fail on another computer.
Setup.cmd checks for a working environment first and creates a new .venv
using py -3.13 and pip if none is usable. Package installation may require
internet. To create a fresh environment yourself, from this project folder run
    py -3.13 -m venv .venv
    .venv\Scripts\python.exe -m pip install -r requirements.txt
The website, text answers and local speech recognition do not use a hosted
chat service. Ollama and index rebuilding are not required for this version.

WHAT THE APP READS
documents\Excel       Seven named workbooks for lookups, filters and arithmetic.
documents\Word        Eleven Word files including the main syllabus, admissions
                      and rack directory. Shelf searches use Library_Racks.xlsx.
documents\reference   Original detailed profile. Used to fill gaps in named
                      staff roles, after Management.xlsx. Check the source label.
documents\Assistant.txt  Project identity and credit copied from the previous
                      assistant settings, plus a description of current capabilities.

Topic and table lookups provide source names, extracted passages or calculations.
If a direct lookup is unavailable, the app can show a related passage from
the main Word files using word matching, headings and synonyms. Related passages
are clues, not confirmation of every assertion in a question. If the search
does not find enough evidence, it asks for details or says it cannot verify.
It does not use a language model to invent or complete a factual answer.
For better matches, include the branch, year, programme or regulation.

Counts use distinct normalized names. Two people with the same name can merge.
Title comparisons can miss equivalent courses with different names. AR23 and
AR25 are combined in the supplied guide. Check which rules apply to your batch.
Placement selections, job offers and unique students have different meanings.
Contradictions and missing or stale data can still give incomplete results.
Verify critical fees, deadlines and policy decisions with the college.

UPDATING THE DATA
Stop the app, back up the source and update the appropriate Excel or Word file.
Keep worksheet headings, filenames and Word styles. Restart and run the tests.
New Word files in Word are searchable by paragraph and table text. Calculations
and special lookups depend on the existing document structure. Avoid temporary
or outdated duplicate documents in Word. The active chatbot does not query the
old Chroma database or older lookups, so stale indexed text cannot overrule edits.
No reindex step is needed. Check conflicting versions before changing data.

SPEECH AND PRIVACY
In the browser allow microphone access, click Speak and pause or click Stop.
Esc cancels. Audio is sent to the local server as in-memory PCM for Whisper.
No audio files are written by the new app. Browser read-aloud needs a local
English voice. CMD has room calibration, noise reduction and optional strict
triggering. These cannot identify a particular speaker. The mic test plays back
a short sample. Use headphones. Whisper Base is included in models\whisper_base.
The optional tools\download_model.py --download is for online model repair only.
The browser saves chats locally. Use the delete controls on shared PCs. The
backend retains short in-memory session context. Restart to reset it.
Keep the full ZIP private. The original log, Git metadata and personnel records
are preserved. This is a local app and has no multi-user authentication.

FILE MAP
backend               Current website, console, data lookup and speech modules.
frontend              Current local interface.
tests and tools       Checks, optional repair and environment selection.
runtime\.venv         Original Python environment, including the original caches.
database\chroma_db    Original 459-record Chroma snapshot for legacy workflows.
documents\lookup_sources  Six preserved alternative layouts, outside live search.
archive\original      Earlier code, alternative launchers, version history, logs,
                      duplicates, old tests, pre-RAG backup and original frontend.
                      For reference only. Start the project from the root.
Original_files.csv    Original relative paths, retained paths, sizes and CRC32.
                      All 16,376 original files are accounted for.
