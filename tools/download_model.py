"""Optional, manually invoked repair for a missing model. Never used at startup."""
from pathlib import Path
import argparse
import tempfile
import shutil

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "models" / "whisper_base"
FILES = ("model.bin","config.json","tokenizer.json","vocabulary.txt")


def repair():
    missing = [name for name in FILES if not (MODEL/name).is_file()]
    if not missing:
        print("All four Whisper files are present. Nothing to download.")
        return
    from huggingface_hub import snapshot_download
    from faster_whisper import WhisperModel
    MODEL.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=MODEL.parent) as stage:
        snapshot_download(repo_id="Systran/faster-whisper-base",local_dir=stage,
                          allow_patterns=list(missing))
        for name in FILES:
            target = Path(stage)/name
            if name not in missing:
                shutil.copyfile(MODEL/name,target)
            if not target.is_file() or target.stat().st_size == 0:
                raise RuntimeError(f"Missing or empty file: {name}")
        model = WhisperModel(stage,device="cpu",compute_type="int8",local_files_only=True)
        del model
        for name in missing:
            with (Path(stage)/name).open("rb") as src, (MODEL/name).open("xb") as dst:
                shutil.copyfileobj(src,dst)
    print("Missing Whisper files restored.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Allow a download of missing files")
    if parser.parse_args().download:
        repair()
    else:
        print("Missing files:", [n for n in FILES if not (MODEL/n).is_file()])
        print("Use --download for online repair. No files changed.")
