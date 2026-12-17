"""Tesseract engine: one page per call, run inside a process-pool worker.

Each call renders the page, runs the tesseract CLI once and gets back both a
plain-text file and a text-only PDF (invisible text layer) that is later laid
over the original page.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pymupdf as fitz

from app.config import TESSDATA, find_tesseract

MAX_PIXELS = 60_000_000  # guard against giant poster pages at high DPI

_doc = None
_tess = None


def init_worker(src: str) -> None:
    global _doc, _tess
    os.environ["OMP_THREAD_LIMIT"] = "1"
    _doc = fitz.open(src)
    _tess = find_tesseract()


def _safe_dpi(page, dpi: int) -> int:
    w, h = page.rect.width / 72, page.rect.height / 72
    while dpi > 72 and (w * dpi) * (h * dpi) > MAX_PIXELS:
        dpi -= 25
    return dpi


def _lines_from_tsv(tsv: str, scale: float) -> list[dict]:
    """Group word rows into lines (logical order) with line bbox in PDF points."""
    lines: dict[tuple, dict] = {}
    for row in tsv.splitlines()[1:]:
        c = row.split("\t")
        if len(c) < 12:
            continue
        level, key = c[0], (c[1], c[2], c[3], c[4])
        left, top, w, h = (int(v) for v in c[6:10])
        if level == "4":
            lines[key] = {"bbox": [left * scale, top * scale, (left + w) * scale, (top + h) * scale], "words": []}
        elif level == "5" and c[11].strip() and key in lines:
            lines[key]["words"].append(c[11])
    return [{"text": " ".join(v["words"]), "bbox": v["bbox"]} for v in lines.values() if v["words"]]


def ocr_page(args: tuple) -> tuple[int, str]:
    pno, cache_dir, langs, dpi, psm = args
    cache = Path(cache_dir)
    page = _doc[pno]
    dpi = _safe_dpi(page, dpi)
    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY)
    base = cache / f"p{pno:05d}"
    png = base.with_suffix(".png")
    pix.save(str(png))
    cmd = [
        _tess, str(png), str(base),
        "--tessdata-dir", str(TESSDATA),
        "-l", "+".join(langs),
        "--dpi", str(dpi),
        "--psm", str(psm),
        "tsv", "txt",
    ]
    proc = subprocess.run(
        cmd, capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    png.unlink(missing_ok=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"tesseract failed on page {pno + 1}: "
            + proc.stderr.decode("utf-8", "replace")[-500:]
        )
    txt_file, tsv_file = base.with_suffix(".txt"), base.with_suffix(".tsv")
    if not txt_file.exists() or not tsv_file.exists():
        raise RuntimeError(f"tesseract produced no output for page {pno + 1}")
    text = txt_file.read_text(encoding="utf-8", errors="replace")
    lines = _lines_from_tsv(tsv_file.read_text(encoding="utf-8", errors="replace"), 72 / dpi)
    txt_file.unlink(missing_ok=True)
    tsv_file.unlink(missing_ok=True)
    record = {"page": pno, "kind": "lines", "text": text, "lines": lines}
    tmp = base.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, base.with_suffix(".json"))  # atomic: json exists => page done
    return pno, text
