"""Resolve the project without using the current working directory."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "documents"
DOCS = DATA / "Word"
EXCEL = DATA / "Excel"
BACKUP = DATA / "lookup_sources"
WHISPER = ROOT / "models" / "whisper_base"
DB = ROOT / "database" / "chroma_db"

for key,value in {"ANONYMIZED_TELEMETRY":"False","HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1",
                  "HF_HUB_DISABLE_TELEMETRY":"1","DO_NOT_TRACK":"1"}.items():
    os.environ[key]=value
