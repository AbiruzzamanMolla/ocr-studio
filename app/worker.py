"""OCR worker process: `python -m app.worker <job.json>`.

Runs one job, prints JSON-lines progress on stdout. The GUI kills this process
to pause/cancel; every finished page is checkpointed in cache/<job_id>/, so a
re-run resumes where it stopped.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import pymupdf as fitz

from app import merge
from app.config import CACHE, find_tesseract, parse_page_range


def emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _write_record(cache: Path, rec: dict) -> None:
    base = cache / f"p{rec['page']:05d}"
    tmp = base.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    tmp.replace(base.with_suffix(".json"))


def run_tesseract(src, pending, cache, opts, on_page):
    from app.engines import tess

    if not find_tesseract():
        raise RuntimeError("Tesseract not found. Install it from https://github.com/UB-Mannheim/tesseract/wiki")
    workers = max(1, int(opts.get("workers", 4)))
    args = [(p, str(cache), opts["langs"], int(opts["dpi"]), int(opts["psm"])) for p in pending]
    with ProcessPoolExecutor(max_workers=workers, initializer=tess.init_worker, initargs=(src,)) as ex:
        futs = [ex.submit(tess.ocr_page, a) for a in args]
        for fut in as_completed(futs):
            pno, text = fut.result()
            on_page(pno, text)


def run_surya(src, pending, cache, opts, on_page):
    try:
        _run_surya(src, pending, cache, opts, on_page)
    except Exception as e:
        if os.environ.get("TORCH_DEVICE", "cpu") == "cpu":
            raise
        # GPU failed: finished pages are checkpointed, so rerun this job on CPU
        emit({"type": "log", "msg": f"GPU failed ({str(e)[:150]}). Continuing on CPU..."})
        env = {**os.environ, "OCR_SURYA_DEVICE": "cpu"}
        rc = subprocess.run([sys.executable, "-m", "app.worker", JOB_FILE], env=env).returncode
        sys.exit(rc)


def _run_surya(src, pending, cache, opts, on_page):
    from app.engines.surya_engine import SuryaEngine

    emit({"type": "log", "msg": "Loading Surya models..."})
    eng = SuryaEngine()
    names = {"xpu": "Intel GPU", "cuda": "NVIDIA GPU", "cpu": "CPU"}
    emit({"type": "log", "msg": f"Surya running on: {names.get(eng.device, eng.device)}"})
    doc = fitz.open(src)
    dpi = int(opts.get("surya_dpi", 192))
    bs = max(1, int(opts.get("batch", 4)))
    for i in range(0, len(pending), bs):
        chunk = pending[i:i + bs]
        images, zooms = [], []
        for p in chunk:
            pix = doc[p].get_pixmap(dpi=dpi)
            images.append(eng.pix_to_pil(pix))
            zooms.append(dpi / 72)
        results = eng.recognize(images, opts["langs"])
        for p, lines, z in zip(chunk, results, zooms):
            lines = [{"text": t, "bbox": [b[0] / z, b[1] / z, b[2] / z, b[3] / z]} for t, b in lines]
            text = "\n".join(ln["text"] for ln in lines)
            _write_record(cache, {"page": p, "kind": "lines", "text": text, "lines": lines})
            on_page(p, text)


JOB_FILE = ""


def main(job_file: str) -> int:
    global JOB_FILE
    JOB_FILE = job_file
    job = json.loads(Path(job_file).read_text(encoding="utf-8"))
    src, opts, job_id = job["path"], job["options"], job["id"]
    cache = CACHE / str(job_id)
    cache.mkdir(parents=True, exist_ok=True)

    doc = fitz.open(src)
    if doc.needs_pass:
        raise RuntimeError("PDF is password protected")
    pages = parse_page_range(opts.get("page_range", ""), doc.page_count)
    total = len(pages)
    done_pages = {p for p in pages if (cache / f"p{p:05d}.json").exists()}
    emit({"type": "start", "total": total, "done": len(done_pages), "page_count": doc.page_count})

    pending = [p for p in pages if p not in done_pages]
    state = {"done": len(done_pages)}

    def on_page(pno: int, text: str) -> None:
        state["done"] += 1
        emit({"type": "page", "page": pno, "done": state["done"], "total": total, "text": text[:3000]})

    if opts.get("skip_text", True) and pending:
        still = []
        for p in pending:
            existing = doc[p].get_text().strip()
            if len(existing) >= 30:
                _write_record(cache, {"page": p, "kind": "existing", "text": existing})
                on_page(p, existing)
            else:
                still.append(p)
        if len(still) < len(pending):
            emit({"type": "log", "msg": f"{len(pending) - len(still)} page(s) already had text; skipped OCR"})
        pending = still
    doc.close()

    t0 = time.time()
    if pending:
        if opts["engine"] == "surya":
            run_surya(src, pending, cache, opts, on_page)
        else:
            run_tesseract(src, pending, cache, opts, on_page)
        emit({"type": "log", "msg": f"OCR of {len(pending)} page(s) took {time.time() - t0:.0f}s"})

    emit({"type": "log", "msg": "Building outputs..."})
    results = merge.load_results(cache, pages)
    srcp = Path(src)
    out_dir = Path(opts.get("out_dir") or srcp.parent)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = srcp.stem + "_ocr"
    outputs = []
    fmts = opts.get("formats", ["pdf"])
    if "pdf" in fmts:
        out = out_dir / f"{stem}.pdf"
        merge.build_pdf(src, results, cache, out, emit)
        outputs.append(str(out))
    if "txt" in fmts:
        out = out_dir / f"{stem}.txt"
        merge.build_txt(results, out)
        outputs.append(str(out))
    if "md" in fmts:
        out = out_dir / f"{stem}.md"
        merge.build_md(results, out)
        outputs.append(str(out))
    if "docx" in fmts:
        out = out_dir / f"{stem}.docx"
        merge.build_docx(results, out)
        outputs.append(str(out))
    emit({"type": "done", "outputs": outputs})
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.exit(main(sys.argv[1]))
    except Exception as e:  # report to GUI, never die silently
        emit({"type": "error", "msg": f"{e}", "trace": traceback.format_exc()[-2000:]})
        sys.exit(1)
