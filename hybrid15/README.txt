AITAM Hybrid v15  |  Windows add-on for AITAM Documents v14

Extract the ZIP directly into D:\AITAM. The new Start_Hybrid.cmd belongs
beside Start_AITAM.cmd. Keep the hybrid15 folder intact. If asked to replace
a file on first installation, stop and check the destination. This package
uses the existing documents, backend, tools and Python environment.

From Windows Command Prompt

  cd /d "D:\AITAM"
  Start_Hybrid.cmd --strict

For normal mic sensitivity use --voice instead of --strict. Remain quiet for
two seconds during calibration. Say "text mode" to type, or "exit" to quit.
Use --output N to select an output listed by --test-speaker.
Add --announce for a greeting, a message before general AI generation and a
spoken farewell. Use --text --read-aloud to type and hear responses.
Audio stays in memory. The speaker uses Windows PowerShell and System.Speech.

  Start_Hybrid.cmd --text
  Start_Hybrid.cmd --check
  Start_Hybrid.cmd --tests
  Start_Hybrid.cmd --test-mic
  Start_Hybrid.cmd --test-speaker
  Start_Hybrid.cmd --web

For the website, first stop any previous AITAM server with Ctrl+C.
Keep the new server open. Visit http://127.0.0.1:8000/ and press Ctrl+F5.
Look for Hybrid. The website uses its own microphone and local browser voices.
--strict, --read-aloud, --announce and --output affect CMD only.

Local Ollama serves llama3.2:3b for general answers on 127.0.0.1 port 11434.
Startup tries the usual Windows installation if Ollama is stopped. Open
Ollama manually if needed. Check installed models with ollama list. No models
are downloaded by this add-on. --check checks services without launching them.
The label General AI identifies a generated response, not a verified citation.
The assistant can make mistakes. Include AITAM, a department or a campus term
in college questions. Avoid sensitive data. Keep this personal installation private.

Use /voice, /text, /repeat, /check, /history, /clear and exit in CMD.
The last five questions are kept in memory. Use /clear between users.
For an index search say "search documents for" followed by a topic. This needs
local nomic-embed-text, ChromaDB and the existing index. Results are checked
against the current Word text. To check a backup say "search backup for"
followed by a topic. Backup information may be outdated.

Original commands continue to run v14. This add-on does not update v14 or
change any of its files. Source filenames are shown but filtered from speech.
The tests simulate AI and audio and use records in this particular dataset.
