"""Surya OCR adapter (transformer OCR, 90+ languages incl. Bangla and Arabic).

Uses the Intel Arc GPU through PyTorch XPU when available, else CPU.
"""
from __future__ import annotations

import inspect
import os
import re

from PIL import Image

_TAGS = re.compile(r"</?(?:b|i|u|br|sup|sub|math)[^>]*>")


def _pick_device() -> str:
    import torch

    forced = os.environ.get("OCR_SURYA_DEVICE")
    if forced:
        return forced
    # Intel Arc / Intel GPUs. Needs torch 2.8.x+xpu: newer XPU builds give
    # corrupted results with surya 0.17.
    if hasattr(torch, "xpu") and torch.xpu.is_available():
        return "xpu"
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


class SuryaEngine:
    def __init__(self):
        self.device = _pick_device()
        os.environ["TORCH_DEVICE"] = self.device  # surya reads this at import time
        if self.device == "xpu":
            # PyTorch routes some XPU ops to Triton kernels, which need a C
            # compiler at runtime (not installed). Use the stock kernels instead.
            try:
                from torch._native import registry

                registry.deregister_op_overrides(disable_dsl_names="triton")
            except Exception:
                pass
        from surya.detection import DetectionPredictor
        from surya.recognition import RecognitionPredictor

        try:  # surya >= 0.14 shares a foundation model
            from surya.foundation import FoundationPredictor

            self.rec = RecognitionPredictor(FoundationPredictor())
        except ImportError:
            self.rec = RecognitionPredictor()
        self.det = DetectionPredictor()
        self._takes_langs = "langs" in inspect.signature(self.rec.__call__).parameters

    @staticmethod
    def pix_to_pil(pix) -> Image.Image:
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)

    def recognize(self, images: list[Image.Image], langs: list[str]):
        """Return, per image, a list of (text, [x0, y0, x1, y1]) in image pixels."""
        if self._takes_langs:
            codes = [{"ben": "bn", "ara": "ar", "eng": "en"}.get(l, l) for l in langs]
            preds = self.rec(images, [codes] * len(images), det_predictor=self.det)
        else:
            preds = self.rec(images, det_predictor=self.det)
        out = []
        for p in preds:
            lines = []
            for ln in p.text_lines:
                text = _TAGS.sub("", ln.text or "").strip()
                if text:
                    lines.append((text, list(ln.bbox)))
            out.append(lines)
        return out
