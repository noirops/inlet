"""
watcher.py — the "Automated" part of the ETL pipeline.

Each pipeline has an inbox folder: data/inbox/<pipeline>/
A background thread looks at every inbox every few seconds. When a CSV
appears it is processed with the pipeline's saved rules, then moved to
_processed/, _needs_review/ or _skipped/ so it is never loaded twice.
"""
import logging
import shutil
import threading
import time
from datetime import datetime

from .config import INBOX_DIR, INBOX_POLL_SECONDS, UPLOAD_DIR, UPLOAD_TTL_HOURS
from .engine import runner

log = logging.getLogger("inlet.watcher")
ALLOWED = {".csv", ".tsv", ".txt"}
_stop = threading.Event()


def clean_uploads():
    """Uploaded files are only needed between "check" and "load"; drop them after a day."""
    cutoff = time.time() - UPLOAD_TTL_HOURS * 3600
    for f in UPLOAD_DIR.iterdir():
        if f.is_file() and f.stat().st_mtime < cutoff:
            f.unlink(missing_ok=True)


def scan_once():
    for pipeline in runner.list_pipelines():
        folder = INBOX_DIR / pipeline["slug"]
        folder.mkdir(parents=True, exist_ok=True)
        for path in sorted(folder.iterdir()):
            if not path.is_file() or path.name.startswith(".") or path.suffix.lower() not in ALLOWED:
                continue
            if time.time() - path.stat().st_mtime < 2:      # still being copied — try next round
                continue
            try:
                outcome = runner.process_inbox_file(runner.get_pipeline(pipeline["id"]), path)
            except Exception as exc:                         # never let one bad file stop the watcher
                log.exception("Inbox file failed: %s", path)
                outcome = "needs_review"
            target = folder / f"_{outcome}"
            target.mkdir(exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            shutil.move(str(path), str(target / f"{stamp}_{path.name}"))
            log.info("Inbox %s → %s", path.name, outcome)


def _loop():
    while not _stop.is_set():
        try:
            scan_once()
            clean_uploads()
        except Exception:
            log.exception("Watcher scan failed")
        _stop.wait(INBOX_POLL_SECONDS)


def start():
    _stop.clear()
    threading.Thread(target=_loop, name="inlet-inbox-watcher", daemon=True).start()


def stop():
    _stop.set()
