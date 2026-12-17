"""Check Surya on the Intel Arc GPU: runs the 3-page sample and prints speed + text."""
import os
import sys
import time

os.environ["OCR_SURYA_GPU"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pymupdf as fitz  # noqa: E402
import torch  # noqa: E402

from app.engines.surya_engine import SuryaEngine  # noqa: E402

print("torch", torch.__version__, "xpu", torch.xpu.is_available())
e = SuryaEngine()
print("device", e.device)
d = fitz.open(sys.argv[1])
imgs = [e.pix_to_pil(d[i].get_pixmap(dpi=192)) for i in range(d.page_count)]
for run in (1, 2):  # second run shows warm speed
    t = time.time()
    r = e.recognize(imgs, ["ben", "ara", "eng"])
    print(f"run {run}: {time.time() - t:.1f}s for {len(imgs)} pages")
for lines in r:
    print(ascii([t for t, _ in lines][:2]))
