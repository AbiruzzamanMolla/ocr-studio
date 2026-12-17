# OCR Studio: features in depth

This document explains how each feature works and why it was built that way. For installation and everyday use, see the [README](../README.md).

- [1. Two engines, one pipeline](#1-two-engines-one-pipeline)
- [2. Mixed Bangla, Arabic and English pages](#2-mixed-bangla-arabic-and-english-pages)
- [3. The searchable-PDF text layer](#3-the-searchable-pdf-text-layer)
- [4. A queue built for very large books](#4-a-queue-built-for-very-large-books)
- [5. Pause, resume and crash recovery](#5-pause-resume-and-crash-recovery)
- [6. GPU acceleration on Intel Arc](#6-gpu-acceleration-on-intel-arc)
- [7. The book-reader view](#7-the-book-reader-view)
- [8. Output formats](#8-output-formats)
- [9. Settings reference](#9-settings-reference)
- [10. Where things are stored](#10-where-things-are-stored)
- [11. Read aloud](#11-read-aloud)

---

## 1. Two engines, one pipeline

Every job goes through the same steps:

1. **Render.** PyMuPDF renders the page to an image: grayscale at 300 DPI for Fast, colour at 192 DPI for Accurate.
2. **Recognise.** The engine returns the page text and a box for each line.
3. **Checkpoint.** The result is written to `cache/<job>/p00012.json`. The file is first written to a temporary name and then renamed, so it is either complete or absent.
4. **Merge.** When every page has a checkpoint, the outputs are built.

| | Fast: Tesseract 5 | Accurate: Surya 0.17 |
|---|---|---|
| Model | LSTM, `tessdata_best` (`ben`, `ara`, `eng`) | Transformer text detector and recogniser |
| Parallelism | One process per CPU core (*Parallel pages*) | GPU batches (*Batch size*) |
| Layout hint | *Page layout* option (Tesseract PSM) | Automatic |
| Strength | Speed on clean prints | Faded, skewed, low-contrast or complex pages; Arabic punctuation |

Tesseract runs once per page with `tsv txt` output. The TSV gives word boxes, which are grouped into lines in reading order. Surya returns line boxes directly. Both engines therefore produce the same `{text, lines[]}` record, and everything after recognition is shared.

## 2. Mixed Bangla, Arabic and English pages

Religious and academic Bangla books often quote Arabic and use English terms on the same page. OCR Studio passes all selected languages to the engine together (`ben+ara+eng` for Tesseract, all three language codes for Surya), so one pass reads every script.

**Tip:** turn off any language the book doesn't use. For Tesseract, fewer languages means faster recognition and fewer wrong guesses between scripts.

## 3. The searchable-PDF text layer

The output PDF is **your original PDF**, with page images untouched, plus an invisible text layer drawn on top of each page.

### Why not just use Tesseract's own PDF output?
Tesseract's PDF renderer writes right-to-left words in reversed order. As a result, searching a Tesseract-made PDF for an Arabic word fails in most viewers.

### What OCR Studio does instead
- It embeds one tiny **GlyphLessFont** (the same technique used by Tesseract and OCRmyPDF). Every character code is its Unicode code point (`Identity-H` encoding with an identity `ToUnicode` map), and every glyph is blank.
- **Copy and search therefore return exactly the recognized characters.** That includes Bangla conjuncts (যুক্তাক্ষর) and Arabic letters, with no font shaping or presentation-form substitution in between.
- Each OCR line becomes one text run, stretched horizontally (`Tz`) to the width of its box. Search highlights then land on the right line.
- **Arabic and other right-to-left lines** are written in visual order. Digits and Latin words inside them keep their own direction. This is the order PDF viewers expect, so they reverse it back to logical order when you copy or search.
- Rotated pages and pages with crop-box offsets are handled by transforming from display space into PDF space.

Verified on the sample: searching for `ঢাকা`, `العربية` and `fox` finds matches in the output PDF.

## 4. A queue built for very large books

- **Streaming:** pages are rendered and recognised one at a time (or one GPU batch at a time). A 2,000-page PDF needs the same memory as a 20-page one.
- **Giant pages** such as posters, maps and fold-outs are rendered at a lower DPI so the image stays under about 60 megapixels.
- **Skip pages that already have text:** born-digital pages (30 or more characters of existing text) are not OCR'd again. Their existing text is used.
- **Page range:** `1-20, 25, 40-` processes only those pages.
- **Folders:** **Add folder** finds every PDF in all subfolders. Files that are already outputs (`*_ocr.pdf`) are ignored.
- **Order:** jobs run top to bottom, and you can reorder them at any time.

## 5. Pause, resume and crash recovery

Each job runs in its own **worker process** (`python -m app.worker job.json`):

- **Pause** kills the worker *and its whole process tree* (the Tesseract children too). Pages already written to `cache/<job>/` are kept, and **Start** continues from the next missing page.
- **Closing the app** while a job runs asks first, then pauses it.
- **Crash or power cut:** on the next start, any job left as *running* is marked *paused*. It resumes from its last checkpoint.
- **Errors** in one job never stop the queue. The job is marked *Failed* with the error message, and the next job starts.
- **Apply to selected document** changes a job's settings and clears its checkpoints, because pages recognised with other settings would not match.

## 6. GPU acceleration on Intel Arc

Accurate mode chooses its device automatically, in this order: Intel XPU, then NVIDIA CUDA, then CPU. Set the environment variable `OCR_SURYA_DEVICE` to `xpu`, `cuda` or `cpu` to choose one yourself.

Measured on an Arc A750 with an i5-13600K: **about 2.2 s/page on the GPU versus about 15 s/page on the CPU.**

How Intel Arc support was made to work:

| Problem | Fix |
|---|---|
| `surya-ocr` ≥ 0.18 is a vision-LLM that needs vLLM (NVIDIA + Docker) or llama.cpp | Pinned to **0.17.1**, the last release built on PyTorch |
| torch 2.16+xpu sends some operations to Triton kernels that need a C compiler | Those Triton overrides are turned off |
| torch 2.16+xpu returns corrupted tensors in Surya's decoder | Pinned to **torch 2.8.0+xpu** |
| A GPU failure in the middle of a job | The worker restarts the same job on the CPU, resuming from its checkpoints |

`tools/gpu_test.py samples/sample_mixed.pdf` checks the GPU in about a minute.

## 7. The book-reader view

- **Side by side**, **page only**, or **text only** (segmented control in the toolbar).
- The page is shown as a sheet of paper and fits the width of the pane; zoom with <kbd>Ctrl</kbd>+<kbd>+</kbd>/<kbd>−</kbd>/<kbd>0</kbd>.
- The text pane uses Nirmala UI (which covers Bangla and Latin; Arabic falls back automatically) on a paper-coloured background. Text size can be changed with **A− / A+**.
- **Paragraph reflow:** OCR returns one entry per scanned line, so the reader joins lines into paragraphs. A paragraph ends at a blank line, or at a short line ending in `।`, `.`, `?`, `!`, `:` and similar. Saved files keep the original line breaks.
- Each paragraph's direction is detected automatically, so Arabic paragraphs read right to left.
- **Follow live** jumps to every page as soon as it is recognised (at most about once a second). Turn it off to read other pages while the job runs.
- You can read any finished document later: text comes from its page checkpoints, or from its searchable PDF.

## 8. Output formats

| Format | File | Contents |
|---|---|---|
| Searchable PDF | `<name>_ocr.pdf` | Original pages plus an invisible text layer. Unused objects are removed and streams are compressed. |
| Text | `<name>_ocr.txt` | UTF-8, with `===== Page N =====` separators |
| Markdown | `<name>_ocr.md` | `## Page N` headings and paragraphs |
| Word | `<name>_ocr.docx` | One section per page with a page break. Arabic paragraphs are marked right-to-left (`w:bidi`). |

Outputs are written to a temporary file first and then renamed, so a half-written file never replaces a good one.

## 9. Settings reference

| Setting | Default | Notes |
|---|---|---|
| Recognition | Fast | Fast = Tesseract, Accurate = Surya |
| Languages | বাংলা, العربية, English | At least one is always used |
| Create | Searchable PDF, Text | Any combination |
| Save to | Next to the PDF | Or one shared folder |
| Skip pages that already have text | On | |
| Pages | All | `1-20, 25, 40-` |
| Scan resolution (DPI) | 300 | Fast only. Use 400 for very small print |
| Page layout | Automatic | Single column / one text block / sparse text |
| Parallel pages (Fast) | CPU cores − 4 | |
| Batch size (Accurate) | 4 | Lower it if the GPU runs out of memory |

## 10. Where things are stored

| Path | What |
|---|---|
| `queue.db` | The job queue (SQLite) |
| `settings.ini` | Window size, theme, last settings |
| `cache/<job id>/pNNNNN.json` | Per-page checkpoints. Deleted when the job is removed from the queue |
| `tessdata/` | Tesseract models and the GlyphLessFont (`pdf.ttf`) |
| `%LOCALAPPDATA%\datalab` | Surya model cache |
| `cache/tts/` | Spoken audio for this session (cleared at start) |

## 11. Read aloud

Press 🔊 (or <kbd>F5</kbd>) in the reader to hear the page. Click inside the text first to start from that sentence; <kbd>Esc</kbd> stops.

**How a page is spoken**

1. The text shown in the reader is split into sentences at `।`, `.`, `?`, `؟`, `!` and line breaks. Sentences longer than about 280 characters are split again at commas.
2. Each sentence is split into **script runs**. An Arabic quotation inside a Bangla sentence becomes its own run and is read by the Arabic voice; then the Bangla voice continues. Short English words (fewer than about 12 letters) stay with the surrounding Bangla or Arabic voice, which pronounces them naturally.
3. A separate speech process (`app/tts_worker.py`) turns each run into audio. Up to **5 sentences ahead** are prepared, 3 at a time, while the current one plays.
4. The sentence being read is **highlighted** and scrolled into view.
5. At the end of a page, reading continues on the next page if that page has been recognized (**⋯ → Continue to next page**).

**Voices**

| | Bangla | Arabic | English |
|---|---|---|---|
| Natural · female | bn-BD Nabanita | ar-SA Zariyah | en-US Ava |
| Natural · male | bn-BD Pradeep | ar-SA Hamed | en-US Andrew |
| Offline | MMS-TTS ben | MMS-TTS ara | MMS-TTS eng |

Speed can be set from 0.75× to 1.75×. Natural voices change their speaking rate without changing pitch.

**Reliability:** Microsoft's free endpoint sometimes stalls. Each request has a short timeout and several quick retries; if a sentence still fails, the reader shows *Waiting for the voice service…* and asks again with increasing delays. Only after repeated failures does it stop and suggest the offline voice. It never switches to the robotic voice on its own.

**Privacy:** natural voices send the text being read (not the PDF) to Microsoft. Choose **Offline** to keep everything on your PC.
