"""Speech worker: `python -m app.tts_worker`.

Long-lived process. Reads JSON requests on stdin, one per line:
    {"id": 7, "gen": 3, "text": "...", "lang": "ben", "engine": "natural", "voice": "female", "rate": 0}
and answers on stdout:
    {"id": 7, "path": "...mp3", "engine": "natural"}   or   {"id": 7, "error": "..."}

engine "natural": Microsoft neural voices (online, via edge-tts). The service
  sometimes stalls, so every request gets short timeouts and several quick
  retries, and up to 3 sentences are fetched in parallel ahead of playback.
engine "offline": Meta MMS-TTS on the local CPU.
A sentence whose natural voice still fails is reported with "retry": true and
the reader asks again; the robotic offline voice is only used when chosen. Requests from an older "gen" (the reader stopped or
changed page) are skipped.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import sys
import threading
import wave
from concurrent.futures import ThreadPoolExecutor

from app.config import CACHE
from app.tts import MMS_MODELS, VOICES

OUT = CACHE / "tts"
NATURAL_PARALLEL = 3
ATTEMPTS = 6
ATTEMPT_TIMEOUT = 6.0

_mms: dict = {}
_offline_pool = ThreadPoolExecutor(max_workers=1)  # torch model is not shared across threads
_latest_gen = 0


def reply(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _key(*parts) -> str:
    return hashlib.sha1("|".join(map(str, parts)).encode("utf-8")).hexdigest()[:20]


async def natural(text: str, lang: str, voice: str, rate: int) -> str:
    import edge_tts

    name = VOICES.get(voice, VOICES["female"])[lang]
    path = OUT / f"{_key('n', name, rate, text)}.mp3"
    if path.exists():
        return str(path)
    err = None
    for attempt in range(ATTEMPTS):
        tmp = OUT / f"{path.stem}.{attempt}.part"
        try:
            com = edge_tts.Communicate(text, name, rate=f"{rate:+d}%", connect_timeout=4,
                                       receive_timeout=4, max_retries=0)
            await asyncio.wait_for(com.save(str(tmp)), ATTEMPT_TIMEOUT)
            if tmp.stat().st_size < 200:
                raise RuntimeError("empty audio")
            tmp.replace(path)
            return str(path)
        except Exception as e:  # stalled / closed connection: try again quickly
            err = e
            tmp.unlink(missing_ok=True)
            await asyncio.sleep(0.3 * (attempt + 1))
    raise RuntimeError(str(err) or type(err).__name__)


def offline(text: str, lang: str, rate: int) -> str:
    import numpy as np
    import torch
    from transformers import AutoTokenizer, VitsModel

    path = OUT / f"{_key('o', lang, rate, text)}.wav"
    if path.exists():
        return str(path)
    if lang not in _mms:
        reply({"log": f"Loading offline voice for {lang} (first time downloads ~150 MB)..."})
        _mms[lang] = (AutoTokenizer.from_pretrained(MMS_MODELS[lang]),
                      VitsModel.from_pretrained(MMS_MODELS[lang]))
    tok, model = _mms[lang]
    model.speaking_rate = max(0.5, 1.0 + rate / 100)
    with torch.no_grad():
        wav = model(**tok(text, return_tensors="pt")).waveform[0].numpy()
    pcm = (np.clip(wav, -1, 1) * 32767).astype(np.int16)
    tmp = path.with_suffix(".part")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(model.config.sampling_rate)
        w.writeframes(pcm.tobytes())
    tmp.replace(path)
    return str(path)


async def handle(req: dict, sem: asyncio.Semaphore) -> None:
    rid, gen = req.get("id"), int(req.get("gen", 0))
    if gen < _latest_gen:
        return  # reader moved on; nobody wants this audio
    text, rate = req.get("text", ""), int(req.get("rate", 0))
    lang = req.get("lang") if req.get("lang") in MMS_MODELS else "ben"
    loop = asyncio.get_running_loop()
    try:
        if req.get("engine", "natural") == "natural":
            async with sem:
                if gen < _latest_gen:
                    return
                try:
                    path = await natural(text, lang, req.get("voice", "female"), rate)
                    reply({"id": rid, "path": path, "engine": "natural"})
                except Exception as e:
                    # never swap in the robotic voice silently: let the reader wait/retry
                    reply({"id": rid, "error": f"natural voice unreachable: {str(e)[:120]}", "retry": True})
            return
        path = await loop.run_in_executor(_offline_pool, offline, text, lang, rate)
        reply({"id": rid, "path": path, "engine": "offline"})
    except Exception as e:
        reply({"id": rid, "error": str(e)[:300]})


async def main_async() -> None:
    global _latest_gen
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()

    def read_stdin():
        for line in sys.stdin:
            loop.call_soon_threadsafe(queue.put_nowait, line)
        loop.call_soon_threadsafe(queue.put_nowait, None)

    threading.Thread(target=read_stdin, daemon=True).start()
    sem = asyncio.Semaphore(NATURAL_PARALLEL)
    reply({"ready": True})
    while True:
        line = await queue.get()
        if line is None:
            break
        try:
            req = json.loads(line)
        except Exception:
            continue
        _latest_gen = max(_latest_gen, int(req.get("gen", 0)))
        if "text" in req:
            asyncio.create_task(handle(req, sem))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdin.reconfigure(encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    asyncio.run(main_async())


if __name__ == "__main__":
    main()
