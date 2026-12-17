"""Paths and defaults shared by the GUI and the worker process."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESSDATA = ROOT / "tessdata"
CACHE = ROOT / "cache"
DB_PATH = ROOT / "queue.db"

LANGS = {"ben": "Bangla", "ara": "Arabic", "eng": "English"}
ENGINES = {"tesseract": "Tesseract (fast, CPU)", "surya": "Surya (accurate, GPU)"}
FORMATS = {"pdf": "Searchable PDF", "txt": "Text (.txt)", "md": "Markdown (.md)", "docx": "Word (.docx)"}

DEFAULT_OPTIONS = {
    "engine": "tesseract",
    "langs": ["ben", "ara", "eng"],
    "dpi": 300,
    "psm": 3,
    "page_range": "",
    "formats": ["pdf", "txt"],
    "skip_text": True,
    "out_dir": "",
    "workers": max(1, (os.cpu_count() or 4) - 4),
    "batch": 4,
}


def find_tesseract() -> str | None:
    found = shutil.which("tesseract")
    if found:
        return found
    for cand in (
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ):
        if os.path.exists(cand):
            return cand
    return None


def parse_page_range(spec: str, page_count: int) -> list[int]:
    """'1-5, 8, 10-' -> zero-based page indices. Empty spec = all pages."""
    spec = (spec or "").strip()
    if not spec:
        return list(range(page_count))
    pages: set[int] = set()
    for part in spec.replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            start = int(a) if a else 1
            end = int(b) if b else page_count
        else:
            start = end = int(part)
        start, end = max(1, start), min(page_count, end)
        pages.update(range(start - 1, end))
    return sorted(pages)
