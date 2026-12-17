"""Building blocks of the main window: queue cards, book-style reader, settings drawer."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pymupdf as fitz
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPixmap, QTextBlockFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame, QGraphicsDropShadowEffect,
    QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit,
    QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QSplitter, QStackedWidget,
    QTextEdit, QToolButton, QVBoxLayout, QWidget,
)

from app.config import CACHE, DEFAULT_OPTIONS
from app.jobstore import CANCELLED, DONE, ERROR, PAUSED, QUEUED, RUNNING
from app.ui import icons

LANG_SHORT = {"ben": "বাংলা", "ara": "العربية", "eng": "English"}
STATUS_TEXT = {QUEUED: "Waiting", RUNNING: "Running", DONE: "Done", ERROR: "Failed", CANCELLED: "Cancelled", PAUSED: "Paused"}


class Theme:
    """Current palette, shared by widgets that paint icons/chips themselves."""
    pal: dict = {}


def tool(name: str, tip: str, checkable: bool = False, obj: str = "iconBtn") -> QToolButton:
    b = QToolButton()
    b.setObjectName(obj)
    b.setIcon(icons.icon(name, Theme.pal["text"], disabled=Theme.pal["faint"]))
    b.setIconSize(icons.ICON_SIZE)
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setCursor(Qt.PointingHandCursor)
    b._icon_name = name
    return b


def button(text: str, name: str | None = None, obj: str = "secondary", color_key: str = "text") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(obj)
    b.setCursor(Qt.PointingHandCursor)
    if name:
        b.setIcon(icons.icon(name, Theme.pal[color_key], disabled=Theme.pal["faint"]))
        b.setIconSize(icons.ICON_SIZE)
        b._icon_name, b._icon_key = name, color_key
    return b


def fmt_eta(sec: float) -> str:
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h {m:02d}m" if h else (f"{m}m {s:02d}s" if m else f"{s}s")


# ---------------------------------------------------------------- queue

class JobCard(QFrame):
    def __init__(self, job: dict):
        super().__init__()
        self.setObjectName("card")
        self.job_id = job["id"]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)
        ico = QLabel()
        ico.setPixmap(icons.pixmap("file", Theme.pal["muted"], 16))
        self.title = QLabel()
        self.title.setObjectName("cardTitle")
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.chip = QLabel()
        self.chip.setObjectName("chip")
        top.addWidget(ico)
        top.addWidget(self.title, 1)
        top.addWidget(self.chip)
        lay.addLayout(top)

        self.meta = QLabel()
        self.meta.setObjectName("cardMeta")
        lay.addWidget(self.meta)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        lay.addWidget(self.bar)
        self.foot = QLabel()
        self.foot.setObjectName("cardFoot")
        lay.addWidget(self.foot)
        self.update_job(job)

    def update_job(self, job: dict):
        self.job = job
        name = Path(job["path"]).stem
        self._full_title = name
        self._elide()
        self.setToolTip(job["path"] + (f"\n\n{job['error']}" if job["error"] else ""))
        o = job["options"]
        langs = " · ".join(LANG_SHORT.get(l, l) for l in o["langs"])
        engine = "Accurate" if o["engine"] == "surya" else "Fast"
        pages = f"{job['pages_total']} pages" if job["pages_total"] else ""
        self.meta.setText("   ".join(x for x in (pages, engine, langs) if x))
        self.set_status(job["status"])
        self.set_progress(job["pages_done"], job["pages_total"])
        if job["status"] == ERROR:
            self.foot.setText(_short(job["error"]))
        elif job["status"] == DONE:
            self.foot.setText("Finished · right-click to open output")
        elif job["status"] == PAUSED:
            self.foot.setText(f"Paused at {job['pages_done']}/{job['pages_total']} · resumes from here")
        elif job["status"] == QUEUED:
            self.foot.setText("Waiting in queue")
        else:
            self.foot.setText("Starting…")

    def _elide(self):
        fm = QFontMetrics(self.title.font())
        w = max(60, self.title.width())
        self.title.setText(fm.elidedText(self._full_title, Qt.ElideMiddle, w))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide()

    def set_status(self, status: str):
        key = {DONE: "ok", ERROR: "err", RUNNING: "run", PAUSED: "warn"}.get(status, "idle")
        c = QColor(Theme.pal[key])
        self.chip.setText(STATUS_TEXT.get(status, status))
        self.chip.setStyleSheet(
            f"background: rgba({c.red()},{c.green()},{c.blue()},0.16); color: {c.name()};"
        )

    def set_progress(self, done: int, total: int):
        self.bar.setMaximum(max(1, total))
        self.bar.setValue(done)

    def set_speed(self, text: str):
        self.foot.setText(text)

    def set_selected(self, sel: bool):
        self.setProperty("selected", "true" if sel else "false")
        self.style().unpolish(self)
        self.style().polish(self)


_END = tuple("।.?!:;\"'”’)॥؟")


def reflow(text: str) -> str:
    """Join scanned lines back into paragraphs for comfortable reading.

    A line ends a paragraph when it is followed by a blank line, or when it ends
    with sentence punctuation and is clearly shorter than a full line.
    """
    lines = [l.rstrip() for l in text.splitlines()]
    full = max((len(l) for l in lines if l.strip()), default=0)
    paras, cur = [], []
    for ln in lines:
        if not ln.strip():
            if cur:
                paras.append(" ".join(cur))
                cur = []
            continue
        cur.append(ln.strip())
        if ln.endswith(_END) and len(ln) < full * 0.8:
            paras.append(" ".join(cur))
            cur = []
    if cur:
        paras.append(" ".join(cur))
    return "\n".join(paras)


def _short(msg: str, n: int = 80) -> str:
    msg = (msg or "").strip().splitlines()[0] if msg else ""
    return msg if len(msg) <= n else msg[: n - 1] + "…"


class QueueList(QListWidget):
    files_dropped = Signal(list)

    def __init__(self):
        super().__init__()
        self.setObjectName("queue")
        self.setAcceptDrops(True)
        self.setSelectionMode(QListWidget.ExtendedSelection)
        self.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.setContextMenuPolicy(Qt.CustomContextMenu)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.files_dropped.emit([u.toLocalFile() for u in e.mimeData().urls()])
        e.acceptProposedAction()


class DropZone(QFrame):
    files_dropped = Signal(list)
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignCenter)
        lay.setSpacing(8)
        self.ico = QLabel()
        self.ico.setAlignment(Qt.AlignCenter)
        t = QLabel("Drop PDFs here")
        t.setObjectName("emptyTitle")
        t.setAlignment(Qt.AlignCenter)
        s = QLabel("or click to choose files.\nWhole folders work too.")
        s.setObjectName("emptySub")
        s.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.ico)
        lay.addWidget(t)
        lay.addWidget(s)
        self.retheme()

    def retheme(self):
        self.ico.setPixmap(icons.pixmap("upload", Theme.pal["faint"], 40, 1.6))

    def mousePressEvent(self, e):
        self.clicked.emit()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.files_dropped.emit([u.toLocalFile() for u in e.mimeData().urls()])


# ---------------------------------------------------------------- reader

class Segmented(QFrame):
    changed = Signal(int)

    def __init__(self, items: list[tuple[str, str]]):
        super().__init__()
        self.setObjectName("segment")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        self.buttons = []
        for i, (ico, tip) in enumerate(items):
            b = tool(ico, tip, checkable=True, obj="segBtn")
            self.group.addButton(b, i)
            lay.addWidget(b)
            self.buttons.append(b)
        self.buttons[0].setChecked(True)
        self.group.idClicked.connect(self.changed.emit)

    def set_index(self, i: int):
        self.buttons[i].setChecked(True)


class PageView(QScrollArea):
    """Displays one PDF page like a sheet of paper on a desk."""

    def __init__(self):
        super().__init__()
        self.setObjectName("pageScroll")
        self.setWidgetResizable(True)
        self.setAlignment(Qt.AlignCenter)
        holder = QWidget()
        lay = QVBoxLayout(holder)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignCenter)
        shadow = QGraphicsDropShadowEffect(self.label)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 110))
        self.label.setGraphicsEffect(shadow)
        lay.addWidget(self.label)
        self.setWidget(holder)
        self.zoom = 0.0  # 0 = fit width
        self.page = None

    def show_page(self, page):
        self.page = page
        self.render()

    def effective_zoom(self) -> float:
        if not self.page:
            return 1.0
        if self.zoom > 0:
            return self.zoom
        avail_w = self.viewport().width() - 60
        avail_h = self.viewport().height() - 50
        z = avail_w / self.page.rect.width
        # fit whole page if it is short enough to avoid a needless scrollbar
        return max(0.1, min(z, 3.0) if self.page.rect.height * z < avail_h * 1.6 else z)

    def render(self):
        if not self.page:
            self.label.clear()
            return
        dpr = self.devicePixelRatioF()
        z = self.effective_zoom()
        pix = self.page.get_pixmap(matrix=fitz.Matrix(z * dpr, z * dpr), alpha=False)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
        pm = QPixmap.fromImage(img)
        pm.setDevicePixelRatio(dpr)
        self.label.setPixmap(pm)

    def zoom_by(self, f: float):
        self.zoom = min(5.0, max(0.15, self.effective_zoom() * f))
        self.render()

    def fit(self):
        self.zoom = 0.0
        self.render()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.zoom == 0.0 and self.page:
            QTimer.singleShot(0, self.render)


class Reader(QWidget):
    """Book-reader view: page image and recognized text side by side."""

    page_changed = Signal(int)

    def __init__(self):
        super().__init__()
        self.setObjectName("reader")
        self.text_ready = False
        self.doc = None
        self.job = None
        self.pno = 0
        self.font_pt = 14
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # top bar
        bar = QFrame()
        bar.setObjectName("readerBar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(16, 8, 12, 8)
        bl.setSpacing(6)
        tcol = QVBoxLayout()
        tcol.setSpacing(0)
        self.title = QLabel("No document")
        self.title.setObjectName("docTitle")
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.sub = QLabel("")
        self.sub.setObjectName("docSub")
        tcol.addWidget(self.title)
        tcol.addWidget(self.sub)
        bl.addLayout(tcol, 1)

        self.b_prev = tool("left", "Previous page  (←, PgUp)")
        self.page_box = QSpinBox()
        self.page_box.setObjectName("pageBox")
        self.page_box.setAlignment(Qt.AlignCenter)
        self.page_box.setButtonSymbols(QSpinBox.NoButtons)
        self.page_box.setKeyboardTracking(False)
        self.page_of = QLabel("/ 0")
        self.page_of.setObjectName("docSub")
        self.b_next = tool("right", "Next page  (→, PgDn)")
        for w in (self.b_prev, self.page_box, self.page_of, self.b_next):
            bl.addWidget(w)
        bl.addSpacing(10)

        self.b_zoom_out = tool("zoom_out", "Zoom out  (Ctrl −)")
        self.b_fit = tool("fit", "Fit width  (Ctrl 0)")
        self.b_zoom_in = tool("zoom_in", "Zoom in  (Ctrl +)")
        for w in (self.b_zoom_out, self.b_fit, self.b_zoom_in):
            bl.addWidget(w)
        bl.addSpacing(10)

        self.b_font_dn = QToolButton()
        self.b_font_dn.setText("A−")
        self.b_font_dn.setToolTip("Smaller text")
        self.b_font_up = QToolButton()
        self.b_font_up.setText("A+")
        self.b_font_up.setToolTip("Larger text")
        self.b_copy = tool("copy", "Copy page text")
        for w in (self.b_font_dn, self.b_font_up, self.b_copy):
            bl.addWidget(w)
        bl.addSpacing(10)

        self.mode = Segmented([("columns", "Page and text side by side"), ("image", "Page only"), ("text", "Text only")])
        bl.addWidget(self.mode)
        self.b_live = tool("live", "Follow live: jump to each page as it is recognized", checkable=True)
        self.b_live.setChecked(True)
        bl.addWidget(self.b_live)
        bl.addSpacing(10)

        # read aloud
        self.speak_box = QFrame()
        self.speak_box.setObjectName("segment")
        sl = QHBoxLayout(self.speak_box)
        sl.setContentsMargins(3, 3, 3, 3)
        sl.setSpacing(2)
        self.b_speak = tool("volume", "Read aloud  (F5)\nClick a sentence first to start there", obj="segBtn")
        self.b_speak_stop = tool("stop", "Stop reading", obj="segBtn")
        self.b_speak_opts = tool("more", "Voice, speed and options", obj="segBtn")
        self.b_speak_opts.setPopupMode(QToolButton.InstantPopup)
        self.b_speak_opts.setStyleSheet("QToolButton::menu-indicator { image: none; width: 0; }")
        for w in (self.b_speak, self.b_speak_stop, self.b_speak_opts):
            sl.addWidget(w)
        bl.addWidget(self.speak_box)
        root.addWidget(bar)

        # body
        self.stack = QStackedWidget()
        empty = QLabel("Select a document in the queue to read it here")
        empty.setObjectName("readerEmpty")
        empty.setAlignment(Qt.AlignCenter)
        self.stack.addWidget(empty)

        body = QSplitter(Qt.Horizontal)
        body.setHandleWidth(1)
        self.page_view = PageView()
        txt_wrap = QWidget()
        tl = QVBoxLayout(txt_wrap)
        tl.setContentsMargins(20, 24, 28, 24)
        self.paper = QTextEdit()
        self.paper.setObjectName("paper")
        self.paper.setReadOnly(True)
        self.paper.document().setDocumentMargin(30)
        shadow = QGraphicsDropShadowEffect(self.paper)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 90))
        self.paper.setGraphicsEffect(shadow)
        tl.addWidget(self.paper)
        body.addWidget(self.page_view)
        body.addWidget(txt_wrap)
        body.setSizes([500, 500])
        self.body = body
        self.txt_wrap = txt_wrap
        self.stack.addWidget(body)
        root.addWidget(self.stack, 1)

        self.b_prev.clicked.connect(lambda: self.go(self.pno - 1))
        self.b_next.clicked.connect(lambda: self.go(self.pno + 1))
        self.page_box.valueChanged.connect(lambda v: self.go(v - 1))
        self.b_zoom_in.clicked.connect(lambda: self.page_view.zoom_by(1.2))
        self.b_zoom_out.clicked.connect(lambda: self.page_view.zoom_by(1 / 1.2))
        self.b_fit.clicked.connect(self.page_view.fit)
        self.b_font_up.clicked.connect(lambda: self.set_font(self.font_pt + 1))
        self.b_font_dn.clicked.connect(lambda: self.set_font(self.font_pt - 1))
        self.b_copy.clicked.connect(lambda: QApplication.clipboard().setText(self.paper.toPlainText()))
        self.mode.changed.connect(self.set_mode)
        self._update_nav()

    # -- document
    def open_job(self, job: dict | None, page: int = 0):
        if job is None:
            self.job, self.doc = None, None
            self.stack.setCurrentIndex(0)
            self.title.setText("No document")
            self.sub.setText("")
            self._update_nav()
            return
        if not self.job or self.job["path"] != job["path"]:
            try:
                self.doc = fitz.open(job["path"])
            except Exception as e:
                self.doc = None
                self.title.setText(Path(job["path"]).name)
                self.sub.setText(f"Cannot open: {e}")
                self.stack.setCurrentIndex(0)
                return
        self.job = job
        self.stack.setCurrentIndex(1)
        self.title.setText(Path(job["path"]).stem)
        self.page_box.blockSignals(True)
        self.page_box.setRange(1, max(1, self.doc.page_count))
        self.page_box.blockSignals(False)
        self.page_of.setText(f"/ {self.doc.page_count}")
        self.go(page, force=True)

    def go(self, pno: int, force: bool = False):
        if not self.doc:
            return
        pno = max(0, min(self.doc.page_count - 1, pno))
        if pno == self.pno and not force:
            return
        self.pno = pno
        self.page_box.blockSignals(True)
        self.page_box.setValue(pno + 1)
        self.page_box.blockSignals(False)
        self.page_view.show_page(self.doc[pno])
        self.refresh_text()
        self._update_nav()
        self.page_changed.emit(pno)

    def refresh_text(self, live_text: str | None = None):
        if not self.job:
            return
        text, state = live_text, "Recognized text"
        if text is None:
            f = CACHE / str(self.job["id"]) / f"p{self.pno:05d}.json"
            if f.exists():
                try:
                    text = json.loads(f.read_text(encoding="utf-8"))["text"]
                except Exception:
                    text = ""
            else:
                text = self._text_from_output()
                if text is None:
                    text, state = "", "Not recognized yet"
        self.text_ready = bool(text.strip())
        engine = "Accurate (Surya)" if self.job["options"]["engine"] == "surya" else "Fast (Tesseract)"
        self.sub.setText(f"Page {self.pno + 1} of {self.doc.page_count}   ·   {engine}   ·   {state}")
        self.set_text(text if text.strip() else
                      ("This page has not been processed yet.\nStart the queue to recognize it."
                       if state != "Recognized text" else "(No text found on this page)"))

    def _text_from_output(self) -> str | None:
        """Finished jobs from older runs have no page cache: read the searchable PDF."""
        pdfs = [o for o in self.job.get("outputs", []) if o.lower().endswith(".pdf") and Path(o).exists()]
        if not pdfs:
            return None
        try:
            with fitz.open(pdfs[0]) as d:
                return d[self.pno].get_text() if self.pno < d.page_count else None
        except Exception:
            return None

    def set_text(self, text: str):
        self.paper.setPlainText(reflow(text))
        f = QFont("Nirmala UI", self.font_pt)
        self.paper.document().setDefaultFont(f)
        cur = QTextCursor(self.paper.document())
        cur.select(QTextCursor.Document)
        bf = QTextBlockFormat()
        bf.setLineHeight(140.0, 1)  # proportional
        bf.setBottomMargin(12)
        cur.mergeBlockFormat(bf)
        self.paper.moveCursor(QTextCursor.Start)

    def set_font(self, pt: int):
        # only the font changes; text and its positions (read-aloud highlight) stay
        self.font_pt = max(9, min(32, pt))
        self.paper.document().setDefaultFont(QFont("Nirmala UI", self.font_pt))

    def set_mode(self, i: int):
        self.page_view.setVisible(i in (0, 1))
        self.txt_wrap.setVisible(i in (0, 2))
        if self.page_view.isVisible():
            QTimer.singleShot(0, self.page_view.render)

    def _update_nav(self):
        has = self.doc is not None
        n = self.doc.page_count if has else 0
        self.b_prev.setEnabled(has and self.pno > 0)
        self.b_next.setEnabled(has and self.pno < n - 1)
        for w in (self.page_box, self.b_zoom_in, self.b_zoom_out, self.b_fit, self.b_copy,
                  self.b_font_up, self.b_font_dn, self.b_speak, self.b_speak_stop):
            w.setEnabled(has)

    def keyPressEvent(self, e):
        k, mod = e.key(), e.modifiers()
        if k in (Qt.Key_Right, Qt.Key_PageDown):
            self.go(self.pno + 1)
        elif k in (Qt.Key_Left, Qt.Key_PageUp):
            self.go(self.pno - 1)
        elif k == Qt.Key_Home:
            self.go(0)
        elif k == Qt.Key_End and self.doc:
            self.go(self.doc.page_count - 1)
        elif mod & Qt.ControlModifier and k in (Qt.Key_Plus, Qt.Key_Equal):
            self.page_view.zoom_by(1.2)
        elif mod & Qt.ControlModifier and k == Qt.Key_Minus:
            self.page_view.zoom_by(1 / 1.2)
        elif mod & Qt.ControlModifier and k == Qt.Key_0:
            self.page_view.fit()
        else:
            super().keyPressEvent(e)


# ---------------------------------------------------------------- settings drawer

class EngineCard(QPushButton):
    def __init__(self, name: str, desc: str):
        super().__init__()
        self.setObjectName("engineCard")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(2)
        n = QLabel(name)
        n.setObjectName("engineName")
        d = QLabel(desc)
        d.setObjectName("engineDesc")
        d.setWordWrap(True)
        for w in (n, d):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            lay.addWidget(w)
        self.setMinimumHeight(64)


def chip(text: str) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("toggleChip")
    b.setCheckable(True)
    b.setCursor(Qt.PointingHandCursor)
    return b


def field_label(text: str) -> QLabel:
    l = QLabel(text.upper())
    l.setObjectName("fieldLabel")
    return l


class SettingsDrawer(QFrame):
    apply_selected = Signal()

    def __init__(self, saved: dict):
        super().__init__()
        self.setObjectName("drawer")
        self.setFixedWidth(340)
        o = {**DEFAULT_OPTIONS, **saved}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("background: transparent;")
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)
        scroll.setWidget(inner)
        outer.addWidget(scroll)

        t = QLabel("Settings for new documents")
        t.setObjectName("drawerTitle")
        lay.addWidget(t)
        h = QLabel("Used when you add PDFs. To change a waiting document, select it and press Apply.")
        h.setObjectName("hint")
        h.setWordWrap(True)
        lay.addWidget(h)
        lay.addSpacing(6)

        lay.addWidget(field_label("Recognition"))
        self.eng_fast = EngineCard("Fast  ·  Tesseract", "Clean printed books. Many pages per minute on CPU.")
        self.eng_acc = EngineCard("Accurate  ·  Surya", "Old, faded or complex scans. ~25 pages/min on Intel Arc GPU, ~4 on CPU.")
        g = QButtonGroup(self)
        g.addButton(self.eng_fast)
        g.addButton(self.eng_acc)
        (self.eng_acc if o["engine"] == "surya" else self.eng_fast).setChecked(True)
        lay.addWidget(self.eng_fast)
        lay.addWidget(self.eng_acc)
        lay.addSpacing(6)

        lay.addWidget(field_label("Languages in the book"))
        lrow = QHBoxLayout()
        lrow.setSpacing(6)
        self.lang = {}
        for k, label in (("ben", "বাংলা"), ("ara", "العربية"), ("eng", "English")):
            c = chip(label)
            c.setChecked(k in o["langs"])
            self.lang[k] = c
            lrow.addWidget(c)
        lrow.addStretch()
        lay.addLayout(lrow)
        lay.addSpacing(6)

        lay.addWidget(field_label("Create"))
        grid = QGridLayout()
        grid.setSpacing(6)
        self.fmt = {}
        for i, (k, label) in enumerate((("pdf", "Searchable PDF"), ("txt", "Text"), ("docx", "Word"), ("md", "Markdown"))):
            c = chip(label)
            c.setChecked(k in o["formats"])
            self.fmt[k] = c
            grid.addWidget(c, i // 2, i % 2)
        lay.addLayout(grid)
        lay.addSpacing(6)

        lay.addWidget(field_label("Save to"))
        srow = QHBoxLayout()
        self.out_dir = QLineEdit(o["out_dir"])
        self.out_dir.setPlaceholderText("Same folder as the PDF")
        browse = tool("folder", "Choose folder")
        browse.clicked.connect(self._pick)
        srow.addWidget(self.out_dir, 1)
        srow.addWidget(browse)
        lay.addLayout(srow)

        self.skip = QCheckBox("Skip pages that already have text")
        self.skip.setChecked(bool(o["skip_text"]))
        lay.addSpacing(4)
        lay.addWidget(self.skip)
        lay.addSpacing(6)

        # advanced
        self.adv_btn = QPushButton("▸  Advanced")
        self.adv_btn.setObjectName("advToggle")
        self.adv_btn.setCursor(Qt.PointingHandCursor)
        self.adv_btn.setFlat(True)
        lay.addWidget(self.adv_btn)
        self.adv = QWidget()
        al = QGridLayout(self.adv)
        al.setContentsMargins(0, 0, 0, 0)
        al.setHorizontalSpacing(10)
        al.setVerticalSpacing(8)
        self.pages = QLineEdit(o["page_range"])
        self.pages.setPlaceholderText("All   e.g. 1-20, 25, 40-")
        self.dpi = QSpinBox()
        self.dpi.setRange(100, 600)
        self.dpi.setSingleStep(50)
        self.dpi.setValue(int(o["dpi"]))
        self.psm = QComboBox()
        for val, label in [(3, "Automatic"), (4, "Single column"), (6, "One text block"), (11, "Sparse text")]:
            self.psm.addItem(label, val)
        idx = self.psm.findData(int(o["psm"]))
        self.psm.setCurrentIndex(max(0, idx))
        self.workers = QSpinBox()
        self.workers.setRange(1, os.cpu_count() or 8)
        self.workers.setValue(int(o["workers"]))
        self.batch = QSpinBox()
        self.batch.setRange(1, 32)
        self.batch.setValue(int(o["batch"]))
        rows = [("Pages", self.pages), ("Scan resolution (DPI)", self.dpi), ("Page layout", self.psm),
                ("Parallel pages (Fast)", self.workers), ("Batch size (Accurate)", self.batch)]
        for r, (label, w) in enumerate(rows):
            l = QLabel(label)
            l.setObjectName("cardMeta")
            al.addWidget(l, r, 0)
            al.addWidget(w, r, 1)
        lay.addWidget(self.adv)
        self.adv.setVisible(False)
        self.adv_btn.clicked.connect(self._toggle_adv)

        lay.addStretch(1)
        self.b_apply = button("Apply to selected document", "check")
        self.b_apply.clicked.connect(self.apply_selected.emit)
        lay.addWidget(self.b_apply)

    def _toggle_adv(self):
        v = not self.adv.isVisible()
        self.adv.setVisible(v)
        self.adv_btn.setText(("▾" if v else "▸") + "  Advanced")

    def _pick(self):
        d = QFileDialog.getExistingDirectory(self, "Save results to")
        if d:
            self.out_dir.setText(d)

    def options(self) -> dict:
        return {
            "engine": "surya" if self.eng_acc.isChecked() else "tesseract",
            "langs": [k for k, c in self.lang.items() if c.isChecked()] or ["eng"],
            "dpi": self.dpi.value(),
            "psm": self.psm.currentData(),
            "workers": self.workers.value(),
            "batch": self.batch.value(),
            "page_range": self.pages.text().strip(),
            "formats": [k for k, c in self.fmt.items() if c.isChecked()] or ["pdf"],
            "skip_text": self.skip.isChecked(),
            "out_dir": self.out_dir.text().strip(),
        }


class LogView(QPlainTextEdit):
    def __init__(self):
        super().__init__()
        self.setObjectName("log")
        self.setReadOnly(True)
        self.setMaximumBlockCount(5000)
