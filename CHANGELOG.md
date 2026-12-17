# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [1.1.0] - 2026-12-17

### Added
- **Read aloud** in the reader (🔊, <kbd>F5</kbd> / <kbd>Esc</kbd>):
  - Natural Microsoft neural voices for Bangla, Arabic and English, female or male
  - The voice switches automatically for Arabic quotes inside Bangla text
  - The current sentence is highlighted; you can start from any clicked sentence; reading continues onto the next page
  - Speed from 0.75× to 1.75×
  - An optional **offline** voice (Meta MMS-TTS) that needs no internet
  - Speech runs in its own process: 5 sentences are prepared ahead, 3 at a time, with fast retries; the robotic voice is never used unless you choose it
- Changing the text size keeps your reading position and highlight

## [1.0.0] - 2026-12-17

First public release.

### Added
- **Desktop app "OCR Studio"** (PySide6) with a book-reader layout:
  - a queue of document cards (status, progress, pages/min, time left)
  - a reader showing the scanned page and recognized text side by side, with page navigation, zoom, text size, copy, and *Follow live*
  - a settings drawer (engine cards, language and output toggles, advanced options)
  - dark and light themes, drag and drop of files and folders, keyboard shortcuts
- **Two OCR engines**
  - *Fast*: Tesseract 5 with `tessdata_best` models for Bangla, Arabic and English, run in parallel CPU processes.
  - *Accurate*: Surya 0.17 on Intel Arc (PyTorch XPU), NVIDIA CUDA or CPU. If the GPU fails, the job continues on the CPU automatically.
- **Searchable PDF output** with an invisible GlyphLessFont text layer. Arabic is written in visual order so that viewers copy and search it correctly.
- **Text, Word (.docx) and Markdown outputs**. Word paragraphs are marked right-to-left for Arabic.
- **Persistent SQLite queue** with pause and resume, per-page checkpoints, and crash recovery.
- **Large-PDF handling**: page-by-page streaming, a page-range selection, a cap on very large page images, and automatic skipping of pages that already have text.
- `setup.ps1`: one-command install (Tesseract, uv, a PyTorch build matched to the GPU, language models).
- Developer tools: a sample PDF generator, a GPU self-test and a screenshot renderer.

### Known issues
- Intel XPU requires **torch 2.8.x**. Newer XPU builds (≥ 2.16) give corrupted Surya results.
- On rare occasions the first Accurate run after installing a new PyTorch build can drop the last word of a line. It has not been reproducible after warm-up. Re-run the document if you see this.

[1.1.0]: https://github.com/AbiruzzamanMolla/ocr-studio/releases/tag/v1.1.0
[1.0.0]: https://github.com/AbiruzzamanMolla/ocr-studio/releases/tag/v1.0.0
