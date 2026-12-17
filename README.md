<div align="center">

# 📖 OCR Studio

### Turn scanned Bangla, Arabic and English books into searchable PDFs, offline, in bulk.

**বাংলা · العربية · English**

![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D6)
![Python](https://img.shields.io/badge/python-3.12-3776AB)
![License](https://img.shields.io/badge/license-GPL--3.0-blue)
![GPU](https://img.shields.io/badge/GPU-Intel%20Arc%20%7C%20NVIDIA%20%7C%20CPU-e3a857)

<img src="docs/screenshot-dark.png" alt="OCR Studio main window" width="100%">

</div>

---

OCR Studio is a desktop app for running OCR on a whole shelf of scanned PDFs. Drop in PDFs (or whole folders), pick **Fast** or **Accurate**, and press **Start**. Each page appears in the built-in reader beside its recognized text as it finishes. You get back a **searchable PDF** that looks exactly like the original, plus optional **Text, Word and Markdown** files.

It was built for mixed-script books: Bangla prose with Arabic quotations and English terms on the same page. Everything runs **on your own machine**. Nothing is uploaded.

## ✨ Highlights

| | |
|---|---|
| 🧠 **Two OCR engines** | **Fast** uses Tesseract 5 with the `tessdata_best` models and runs many pages in parallel on the CPU. **Accurate** uses Surya, a transformer OCR model that runs on your GPU. |
| 🌏 **Mixed-script pages** | Bangla, Arabic and English are recognized together on the same page. Arabic is stored in the correct right-to-left order, so copy and search work. |
| 🔎 **True searchable PDFs** | The original page images are kept untouched. An invisible text layer is added so <kbd>Ctrl</kbd>+<kbd>F</kbd> finds ঢাকা, العربية or "fox" in any PDF reader. |
| 📚 **Queue for huge books** | Add hundreds of PDFs of any size. Pages are processed one by one without loading the whole file into memory. |
| ⏸️ **Pause, resume, survive crashes** | Every finished page is saved as soon as it is done. Pausing, closing the app, or even a power cut loses at most the page that was in progress. |
| 📖 **Book-reader view** | The scanned page and the recognized text sit side by side. Text is reflowed into paragraphs and you can change its size. **Follow live** jumps to each page as it is read. |
| ⚡ **Intel Arc GPU support** | Surya runs on Intel Arc / Iris Xe GPUs through PyTorch XPU (about 7× faster than the CPU), and also on NVIDIA CUDA. If the GPU fails, the job continues on the CPU automatically. |
| 🔊 **Read aloud with natural voices** | Human-sounding Microsoft neural voices read the recognized text: বাংলা (Nabanita / Pradeep), العربية (Zariyah / Hamed), English (Ava / Andrew). The voice switches automatically for Arabic quotes inside Bangla text. The current sentence is highlighted, and reading continues onto the next page. |
| 🎨 **Dark & light themes** | A clean, calm interface for long reading sessions. |

## 🖼️ Screenshots

| Dark | Light |
|---|---|
| <img src="docs/screenshot-dark.png" width="100%"> | <img src="docs/screenshot-light.png" width="100%"> |

## 🚀 Quick start (Windows)

```powershell
git clone https://github.com/AbiruzzamanMolla/ocr-studio.git
cd ocr-studio
powershell -ExecutionPolicy Bypass -File setup.ps1
```

Then double-click **`run.bat`**.

`setup.ps1` does everything for you:

1. Installs **Tesseract 5** with `winget` if it is missing.
2. Creates a Python 3.12 environment with [uv](https://github.com/astral-sh/uv).
3. Picks the right **PyTorch** build for your GPU: Intel XPU, NVIDIA CUDA or CPU.
4. Downloads the Tesseract **`tessdata_best`** models for Bangla, Arabic and English into `./tessdata`. No admin rights are needed.

The first **Accurate** job also downloads the Surya models (about 1.5 GB, once).

> Force a build with `setup.ps1 -Device cpu|xpu|cuda`.

## 🧭 How to use

1. **Add documents.** Drag PDFs or folders onto the queue, or use **Add PDFs** / **Add folder** (<kbd>Ctrl</kbd>+<kbd>O</kbd>).
2. **Choose settings** in the right-hand panel *before* adding:
   - **Recognition:** *Fast* for clean printed books, *Accurate* for old, faded or complex scans.
   - **Languages in the book:** turn off any language the book doesn't use. Fewer languages means faster and more accurate results.
   - **Create:** Searchable PDF, Text, Word and/or Markdown.
   - **Save to:** the same folder as the PDF, or one folder for everything.
3. Press **Start**. Progress, pages per minute and time left appear on each card.
4. **Read** any document in the centre view while the queue runs, or after it finishes.
5. When a document is done, **double-click** its card to open the output in Explorer.

| Action | How |
|---|---|
| Pause the whole queue | **Pause** button (it resumes from the same page) |
| Retry a failed document, or redo one | Select it, then **↻** (or right-click → *Run again*) |
| Change the settings of a waiting document | Select it, set the options, then **Apply to selected document** |
| Reorder | ↑ / ↓ buttons, or right-click |
| Next / previous page | <kbd>PgDn</kbd> / <kbd>PgUp</kbd> or <kbd>→</kbd> / <kbd>←</kbd> |
| Zoom | <kbd>Ctrl</kbd> <kbd>+</kbd> / <kbd>−</kbd> / <kbd>0</kbd> (fit) |
| Process only some pages | Advanced → **Pages**, e.g. `1-20, 25, 40-` |
| Read the page aloud | 🔊 in the reader toolbar, or <kbd>F5</kbd>. Click a sentence first to start there. <kbd>Esc</kbd> stops |
| Voice, speed, auto-continue | **⋯** next to 🔊 |

## ⚖️ Fast or Accurate?

| | **Fast** (Tesseract 5) | **Accurate** (Surya 0.17) |
|---|---|---|
| Best for | Clean, modern printed books | Old, low-contrast, noisy or complex scans |
| Runs on | CPU, many pages at once | GPU (Intel Arc / NVIDIA), or CPU |
| Speed* | Seconds per page per core. A 300-page book takes minutes | ~2 s/page on an Arc A750, ~15 s/page on CPU |
| Arabic punctuation and diacritics | Good | Better |
| Text boxes | Per word | Per line |

\* Measured on an i5-13600K with an Intel Arc A750.

## 🔊 Read aloud

| Voice | Quality | Needs | Privacy |
|---|---|---|---|
| **Natural** (default, female or male) | Human-like Microsoft neural voices | Internet | The text being read is sent to Microsoft's speech service |
| **Offline** | Robotic (Meta MMS-TTS) | Nothing; runs on the CPU, ~150 MB per language downloaded once | Nothing leaves your PC |

The robotic voice is never swapped in silently. If the online service stalls, the reader waits and retries that sentence. Up to 5 sentences are prepared ahead, so playback stays smooth.

## 🔬 How it works

```
 PDF ──► render page (PyMuPDF) ──► OCR engine ──► per-page checkpoint (JSON)
                                    │                 │
                     Tesseract (CPU pool)             ▼
                     Surya (GPU batches)      merge into outputs
                                              ├─ searchable PDF (invisible text layer)
                                              ├─ .txt  ├─ .docx  └─ .md
```

- The GUI runs each job in a **separate worker process**, which reports progress as JSON lines. A crash in the OCR engine can never freeze the window, and pausing kills the whole process tree cleanly.
- The queue lives in **SQLite** (`queue.db`), so it survives restarts.
- The PDF text layer uses a **GlyphLessFont** (as Tesseract and OCRmyPDF do), where each character code equals its Unicode value. Bangla conjuncts and Arabic letters therefore copy out exactly as recognized, with no font shaping getting in the way.

👉 **[docs/FEATURES.md](docs/FEATURES.md)** explains every feature in depth.

## 🗂️ Project layout

```
app/
  main.py              main window: queue control and worker process management
  worker.py            OCR worker for one job (checkpointing, resume, outputs)
  merge.py             searchable-PDF text layer, txt / md / docx writers
  jobstore.py          persistent SQLite queue
  config.py            paths, defaults, page-range parser
  engines/tess.py      Tesseract adapter (TSV → line boxes)
  engines/surya_engine.py   Surya adapter (XPU / CUDA / CPU)
  tts.py               sentence + script (Bangla/Arabic/English) splitter, voice table
  tts_worker.py        speech process: Microsoft neural voices / offline MMS-TTS
  ui/speech.py         read-aloud player, sentence highlight, page continuation
  ui/                  theme, icons, queue cards, reader, settings drawer
tessdata/              language models (downloaded by setup.ps1)
tools/                 sample generator, GPU test, screenshot renderer
setup.ps1  run.bat  requirements.txt
```

## 🛠️ Troubleshooting

| Problem | Fix |
|---|---|
| `Tesseract not found` | Run `setup.ps1` again, or install the [UB-Mannheim build](https://github.com/UB-Mannheim/tesseract/wiki). |
| Accurate mode shows *Surya running on: CPU* even though you have an Intel GPU | Update your Intel Arc driver, then run `setup.ps1 -Device xpu`. |
| Garbled text or crashes on an Intel GPU | Keep **torch 2.8.x+xpu**. Newer XPU builds give corrupted results with Surya 0.17. |
| Don't upgrade `surya-ocr` | Surya ≥ 0.18 is a different program (a vision-LLM served by vLLM or llama.cpp) and is not compatible. |
| GPU runs out of memory | Lower **Advanced → Batch size (Accurate)**. |
| Read aloud says *Waiting for the voice service* | Microsoft's free service stalls at times; the reader retries on its own. If you are offline, choose **⋯ → Offline**. |
| A document failed | Open the activity log (pulse icon, top right) to see the error, then press **↻**. |

## 🤝 Credits

- [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) and [`tessdata_best`](https://github.com/tesseract-ocr/tessdata_best) (Apache-2.0)
- [Surya](https://github.com/datalab-to/surya) by Datalab (GPL-3.0 code; see their model licence for commercial use)
- [edge-tts](https://github.com/rany2/edge-tts) (LGPL-3.0) for Microsoft neural voices; [MMS-TTS](https://huggingface.co/facebook/mms-tts) by Meta (CC-BY-NC-4.0) for offline speech
- [PyMuPDF](https://github.com/pymupdf/PyMuPDF) (AGPL-3.0), [PySide6 / Qt](https://www.qt.io/qt-for-python) (LGPL-3.0)
- Icons drawn in the style of [Feather](https://feathericons.com) (MIT)

## 📄 License

[GPL-3.0](LICENSE). OCR Studio uses Surya (GPL-3.0). Surya's **model weights** have their own licence, which is free for personal use and small organisations.

See [CHANGELOG.md](CHANGELOG.md) for release history.
