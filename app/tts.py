"""Text-to-speech helpers shared by the GUI and the TTS worker.

Text is split into sentence-sized chunks, and each chunk is tagged with its
script (Bangla / Arabic / English), so a mixed page is read with the right
voice for every part: a Bangla paragraph quoting an Arabic verse switches to
the Arabic voice for the quote and back again.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# Natural voices (Microsoft neural, online). Offline fallback: Meta MMS-TTS.
VOICES = {
    "female": {"ben": "bn-BD-NabanitaNeural", "ara": "ar-SA-ZariyahNeural", "eng": "en-US-AvaNeural"},
    "male": {"ben": "bn-BD-PradeepNeural", "ara": "ar-SA-HamedNeural", "eng": "en-US-AndrewNeural"},
}
MMS_MODELS = {"ben": "facebook/mms-tts-ben", "ara": "facebook/mms-tts-ara", "eng": "facebook/mms-tts-eng"}

_BN = re.compile(r"[ঀ-৿]")
_AR = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
_LA = re.compile(r"[A-Za-z]")
_SENT = re.compile(r"[^।॥.!?؟\n]*(?:[।॥.!?؟]+|\n|$)")
MAX_CHUNK = 280


@dataclass
class Chunk:
    start: int
    end: int
    lang: str
    text: str


def _script(ch: str) -> str | None:
    if _BN.match(ch):
        return "ben"
    if _AR.match(ch):
        return "ara"
    if _LA.match(ch):
        return "eng"
    return None


def _letters(s: str) -> int:
    return sum(1 for c in s if c.isalpha())


def _split_long(start: int, s: str) -> list[tuple[int, str]]:
    """Break an over-long sentence at commas, then at spaces."""
    out, pos = [], 0
    while len(s) - pos > MAX_CHUNK:
        window = s[pos:pos + MAX_CHUNK]
        cut = max(window.rfind(","), window.rfind("،"), window.rfind(";"))
        if cut < MAX_CHUNK // 3:
            cut = window.rfind(" ")
        if cut <= 0:
            cut = MAX_CHUNK - 1
        out.append((start + pos, s[pos:pos + cut + 1]))
        pos += cut + 1
    out.append((start + pos, s[pos:]))
    return out


def _runs(start: int, s: str, default: str) -> list[Chunk]:
    """Split one sentence into script runs. Short Latin runs stay with the
    surrounding Bangla/Arabic (those voices read short English fine)."""
    runs: list[list] = []  # [lang, start, end]
    for i, ch in enumerate(s):
        sc = _script(ch)
        if sc is None:
            if runs:
                runs[-1][2] = i + 1
            continue
        if runs and runs[-1][0] == sc:
            runs[-1][2] = i + 1
        else:
            if runs:
                runs[-1][2] = i
            runs.append([sc, i, i + 1])
    if not runs:
        return []
    runs[-1][2] = len(s)
    # merge tiny runs into the previous one
    merged: list[list] = []
    for r in runs:
        piece = s[r[1]:r[2]]
        small = _letters(piece) < 3 or (r[0] == "eng" and _letters(piece) < 12)
        if merged and (small or merged[-1][0] == r[0]):
            merged[-1][2] = r[2]
        else:
            merged.append(r)
    if len(merged) > 1 and _letters(s[merged[0][1]:merged[0][2]]) < 3:
        merged[1][1] = merged[0][1]
        merged.pop(0)
    out = []
    for lang, a, b in merged:
        piece = s[a:b]
        if piece.strip():
            out.append(Chunk(start + a, start + b, lang if lang else default, piece.strip()))
    return out


def chunk_text(text: str, default: str = "ben") -> list[Chunk]:
    chunks: list[Chunk] = []
    for m in _SENT.finditer(text):
        sent = m.group(0)
        if not sent.strip():
            continue
        for st, part in _split_long(m.start(), sent):
            chunks.extend(_runs(st, part, default))
    return chunks
