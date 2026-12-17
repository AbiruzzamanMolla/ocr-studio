"""Build final outputs (searchable PDF, txt, md, docx) from per-page cache files."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pymupdf as fitz

from app.config import TESSDATA

_BN = re.compile(r"[ঀ-৿]")
_AR = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")


def load_results(cache_dir: Path, pages: list[int]) -> list[dict]:
    out = []
    for p in pages:
        f = cache_dir / f"p{p:05d}.json"
        out.append(json.loads(f.read_text(encoding="utf-8")))
    return out


class GlyphLessFont:
    """Invisible-text font: character code == Unicode code point (Identity-H).

    Same technique as Tesseract/OCRmyPDF: every CID maps to one blank glyph,
    ToUnicode is the identity, so copy/search returns exactly the OCR text in
    logical order for any script (Bangla, Arabic, Latin), with no shaping.
    """

    def __init__(self, doc: fitz.Document):
        ttf = (TESSDATA / "pdf.ttf").read_bytes()
        x = {k: doc.get_new_xref() for k in ("t0", "cid", "fd", "ff", "c2g", "tu")}
        for v in x.values():
            doc.update_object(v, "<<>>")
        doc.update_object(x["t0"], (
            f"<</Type/Font/Subtype/Type0/BaseFont/GlyphLessFont/Encoding/Identity-H"
            f"/DescendantFonts[{x['cid']} 0 R]/ToUnicode {x['tu']} 0 R>>"))
        doc.update_object(x["cid"], (
            f"<</Type/Font/Subtype/CIDFontType2/BaseFont/GlyphLessFont"
            f"/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>"
            f"/FontDescriptor {x['fd']} 0 R/DW 500/CIDToGIDMap {x['c2g']} 0 R>>"))
        doc.update_object(x["fd"], (
            f"<</Type/FontDescriptor/FontName/GlyphLessFont/Flags 5/FontBBox[0 0 500 1000]"
            f"/ItalicAngle 0/Ascent 1000/Descent 0/CapHeight 1000/StemV 80/FontFile2 {x['ff']} 0 R>>"))
        doc.update_stream(x["ff"], ttf)
        doc.update_stream(x["c2g"], b"\x00\x01" * 65536)
        ranges = [f"<{h:02X}00><{h:02X}FF><{h:02X}00>" for h in range(256) if not 0xD8 <= h <= 0xDF]
        cmap = ["/CIDInit /ProcSet findresource begin 12 dict begin begincmap",
                "/CIDSystemInfo<</Registry(Adobe)/Ordering(UCS)/Supplement 0>> def",
                "/CMapName/Adobe-Identity-UCS def /CMapType 2 def",
                "1 begincodespacerange <0000><FFFF> endcodespacerange"]
        for i in range(0, len(ranges), 100):
            chunk = ranges[i:i + 100]
            cmap += [f"{len(chunk)} beginbfrange", *chunk, "endbfrange"]
        cmap += ["endcmap CMapName currentdict /CMap defineresource pop end end"]
        doc.update_stream(x["tu"], "\n".join(cmap).encode())
        self.xref = x["t0"]


_LTR_RUN = re.compile(r"[A-Za-z0-9ঀ-৿০-৯][A-Za-z0-9ঀ-৿০-৯.,:;%/\-+]*")


def _visual(text: str) -> str:
    """Logical -> visual order for RTL lines (PDF glyphs are laid out left to right;
    viewers reverse RTL runs back when copying/searching). LTR runs inside an RTL
    line (Latin words, digits) keep their own direction."""
    if not _AR.search(text):
        return text
    rev = text[::-1]
    return _LTR_RUN.sub(lambda m: m.group(0)[::-1], rev)


def _hex(text: str) -> str:
    # BMP only; astral chars (emoji etc.) become U+FFFD
    return "".join(f"{ord(c):04X}" if ord(c) < 0x10000 else "FFFD" for c in text)


def _insert_lines(doc: fitz.Document, page: fitz.Page, lines: list[dict], font: GlyphLessFont) -> None:
    """Add one invisible text run per OCR line, stretched to the line box.

    Line boxes are in displayed (rotated) page space, top-left origin.
    """
    if not lines:
        return
    # map display space -> PDF user space (handles rotation, cropbox offset, y flip)
    to_pdf = page.derotation_matrix * ~page.transformation_matrix
    ops = []
    for ln in lines:
        text = ln["text"].strip()
        x0, y0, x1, y1 = ln["bbox"]
        w, h = x1 - x0, y1 - y0
        if not text or w <= 1 or h <= 1:
            continue
        fs = h
        tz = 100.0 * w / (len(text) * 0.5 * fs)
        # text space (y up) -> display space at baseline (x0, y1)
        m = fitz.Matrix(1, 0, 0, -1, x0, y1) * to_pdf
        ops.append(
            f"BT 3 Tr /FGL {fs:.2f} Tf {tz:.2f} Tz "
            f"{m.a:.4f} {m.b:.4f} {m.c:.4f} {m.d:.4f} {m.e:.2f} {m.f:.2f} Tm "
            f"<{_hex(_visual(text))}> Tj ET"
        )
    if not ops:
        return
    page.insert_font(fontname="helv")  # materialises a /Resources/Font dict safely
    # walk Resources -> Font, following indirect references
    owner, prefix = page.xref, "Resources/"
    typ, val = doc.xref_get_key(owner, "Resources")
    if typ == "xref":
        owner, prefix = int(val.split()[0]), ""
    typ, val = doc.xref_get_key(owner, prefix + "Font")
    if typ == "xref":
        owner, key = int(val.split()[0]), "FGL"
    else:
        key = prefix + "Font/FGL"
    doc.xref_set_key(owner, key, f"{font.xref} 0 R")
    page.wrap_contents()
    sx = doc.get_new_xref()
    doc.update_object(sx, "<<>>")
    doc.update_stream(sx, ("q\n" + "\n".join(ops) + "\nQ").encode())
    cont = page.get_contents() + [sx]
    doc.xref_set_key(page.xref, "Contents", "[" + " ".join(f"{c} 0 R" for c in cont) + "]")


def build_pdf(src: str, results: list[dict], cache_dir: Path, out_path: Path, emit) -> None:
    doc = fitz.open(src)
    font = GlyphLessFont(doc)
    for i, res in enumerate(results):
        if res["kind"] in ("lines", "surya"):
            _insert_lines(doc, doc[res["page"]], res.get("lines", []), font)
        if i % 50 == 0:
            emit({"type": "log", "msg": f"Merging text layer {i + 1}/{len(results)}"})
    tmp = out_path.with_suffix(".tmp.pdf")
    doc.save(str(tmp), garbage=3, deflate=True)
    doc.close()
    tmp.replace(out_path)


def build_txt(results: list[dict], out_path: Path) -> None:
    with out_path.open("w", encoding="utf-8") as f:
        for res in results:
            f.write(f"===== Page {res['page'] + 1} =====\n")
            f.write(res["text"].rstrip() + "\n\n")


def build_md(results: list[dict], out_path: Path) -> None:
    with out_path.open("w", encoding="utf-8") as f:
        for res in results:
            f.write(f"## Page {res['page'] + 1}\n\n")
            paras = [p.strip() for p in re.split(r"\n\s*\n", res["text"]) if p.strip()]
            for p in paras:
                f.write(p + "\n\n")


def build_docx(results: list[dict], out_path: Path) -> None:
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    d = Document()
    for i, res in enumerate(results):
        if i:
            d.add_page_break()
        d.add_heading(f"Page {res['page'] + 1}", level=2)
        for para in re.split(r"\n\s*\n", res["text"]):
            para = para.strip()
            if not para:
                continue
            p = d.add_paragraph(para)
            if _AR.search(para) and not _BN.search(para):
                bidi = OxmlElement("w:bidi")
                p._p.get_or_add_pPr().append(bidi)
                for run in p.runs:
                    rpr = run._r.get_or_add_rPr()
                    rpr.append(OxmlElement("w:rtl"))
            for run in p.runs:
                rfonts = run._r.get_or_add_rPr().get_or_add_rFonts()
                rfonts.set(qn("w:cs"), "Nirmala UI")
    tmp = out_path.with_suffix(".tmp.docx")
    d.save(str(tmp))
    tmp.replace(out_path)
