"""OCR Studio - PDF OCR queue with a book-reader view (Bangla / Arabic / English)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pymupdf as fitz
from PySide6.QtCore import QProcess, QProcessEnvironment, QSettings, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QActionGroup, QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractButton, QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QListWidgetItem,
    QMainWindow, QMenu, QMessageBox, QProgressBar, QSplitter, QStackedWidget, QVBoxLayout, QWidget,
)

from app.config import CACHE, ROOT
from app.jobstore import CANCELLED, DONE, ERROR, PAUSED, QUEUED, RUNNING, JobStore
from app.ui import icons, theme
from app.ui.speech import LOADING, PLAYING, Speaker
from app.ui.widgets import (
    DropZone, JobCard, LogView, QueueList, Reader, SettingsDrawer, Theme, button, fmt_eta, tool,
)


class MainWindow(QMainWindow):
    def __init__(self, app: QApplication):
        super().__init__()
        self.app = app
        self.settings = QSettings(str(ROOT / "settings.ini"), QSettings.IniFormat)
        self.dark = self.settings.value("dark", "true") == "true"
        Theme.pal = theme.DARK if self.dark else theme.LIGHT
        self.app.setStyleSheet(theme.stylesheet(Theme.pal))

        self.setWindowTitle("OCR Studio")
        self.setWindowIcon(icons.icon("book", "#e3a857", 32))
        self.resize(1500, 920)

        self.store = JobStore()
        self.proc: QProcess | None = None
        self.current: dict | None = None
        self.queue_running = False
        self.stop_reason = ""
        self.buf = b""
        self.speed: dict[int, tuple[float, int]] = {}
        self.cards: dict[int, JobCard] = {}
        self.items: dict[int, QListWidgetItem] = {}
        self.last_live = 0.0

        self._build()
        self.refresh()
        if self.settings.value("geometry"):
            self.restoreGeometry(self.settings.value("geometry"))

    # ================================================================ layout
    def _build(self):
        root = QWidget()
        root.setObjectName("root")
        rl = QVBoxLayout(root)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        rl.addWidget(self._header())

        body = QSplitter(Qt.Horizontal)
        body.setChildrenCollapsible(False)
        body.addWidget(self._sidebar())

        center = QSplitter(Qt.Vertical)
        center.setChildrenCollapsible(False)
        self.reader = Reader()
        self.reader.setFocusPolicy(Qt.StrongFocus)
        center.addWidget(self.reader)
        self.speaker = Speaker(self.reader, self.settings, Theme.pal["accent"])
        self.speaker.state_changed.connect(self._on_speech_state)
        self.speaker.message.connect(lambda m: (self.sum_label.setText(m), self.logmsg(m)))
        self.reader.b_speak.clicked.connect(self.speaker.toggle)
        self.reader.b_speak_stop.clicked.connect(self.speaker.stop)
        self._build_speech_menu()
        self.log = LogView()
        self.log.setVisible(False)
        center.addWidget(self.log)
        center.setSizes([700, 180])
        body.addWidget(center)

        saved = json.loads(self.settings.value("options", "{}") or "{}")
        self.drawer = SettingsDrawer(saved)
        self.drawer.apply_selected.connect(self.apply_to_selected)
        self.drawer.setVisible(self.settings.value("drawer", "true") == "true")
        body.addWidget(self.drawer)
        body.setSizes([360, 900, 340])
        body.setStretchFactor(1, 1)
        rl.addWidget(body, 1)
        self.setCentralWidget(root)

        # status bar
        self.sum_label = QLabel("Ready")
        self.overall = QProgressBar()
        self.overall.setObjectName("overall")
        self.overall.setTextVisible(False)
        self.overall.setFixedWidth(220)
        self.overall.setVisible(False)
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        sb.addWidget(self.sum_label, 1)
        sb.addPermanentWidget(self.overall)

        # shortcuts
        QShortcut(QKeySequence("Ctrl+O"), self, self.add_files)
        QShortcut(QKeySequence(Qt.Key_PageDown), self, lambda: self.reader.go(self.reader.pno + 1))
        QShortcut(QKeySequence(Qt.Key_PageUp), self, lambda: self.reader.go(self.reader.pno - 1))
        QShortcut(QKeySequence("Ctrl+="), self, lambda: self.reader.page_view.zoom_by(1.2))
        QShortcut(QKeySequence("Ctrl+-"), self, lambda: self.reader.page_view.zoom_by(1 / 1.2))
        QShortcut(QKeySequence("Ctrl+0"), self, self.reader.page_view.fit)
        QShortcut(QKeySequence(Qt.Key_Delete), self.queue, self.remove_selected)
        QShortcut(QKeySequence(Qt.Key_F5), self, self.speaker.toggle)
        QShortcut(QKeySequence(Qt.Key_Escape), self, self.speaker.stop)

    def _build_speech_menu(self):
        sp = self.speaker
        m = QMenu(self)
        hdr = m.addAction("Voice")
        hdr.setEnabled(False)
        g = QActionGroup(m)
        for label, engine, voice in (("Natural  ·  female", "natural", "female"),
                                     ("Natural  ·  male", "natural", "male"),
                                     ("Offline  ·  robotic voice, no internet", "offline", sp.voice)):
            a = m.addAction(label)
            a.setCheckable(True)
            a.setChecked(sp.engine == engine and (engine == "offline" or sp.voice == voice))
            a.triggered.connect(lambda _=False, e=engine, v=voice: (sp.set_option("voice", v), sp.set_option("engine", e)))
            g.addAction(a)
        note = m.addAction("Natural voices use Microsoft's online speech service")
        note.setEnabled(False)
        m.addSeparator()
        hdr = m.addAction("Speed")
        hdr.setEnabled(False)
        g2 = QActionGroup(m)
        for label, rate in (("0.75×", -25), ("1×  normal", 0), ("1.25×", 25), ("1.5×", 50), ("1.75×", 75)):
            a = m.addAction(label)
            a.setCheckable(True)
            a.setChecked(sp.rate == rate)
            a.triggered.connect(lambda _=False, r=rate: sp.set_option("rate", r))
            g2.addAction(a)
        m.addSeparator()
        cont = m.addAction("Continue to next page")
        cont.setCheckable(True)
        cont.setChecked(sp.continue_pages)
        cont.toggled.connect(lambda v: sp.set_option("continue_pages", v))
        self.reader.b_speak_opts.setMenu(m)

    def _on_speech_state(self, state: str):
        b = self.reader.b_speak
        name = "pause" if state == PLAYING else "volume"
        b._icon_name = name
        b.setIcon(icons.icon(name, Theme.pal["accent"] if state != "idle" else Theme.pal["text"]))
        b.setToolTip({"playing": "Pause reading  (F5)", "paused": "Resume reading  (F5)",
                      "loading": "Preparing voice…"}.get(state, "Read aloud  (F5)\nClick a sentence first to start there"))
        if state == LOADING:
            self.sum_label.setText("Preparing voice…")

    def _header(self) -> QWidget:
        h = QFrame()
        h.setObjectName("header")
        lay = QHBoxLayout(h)
        lay.setContentsMargins(16, 10, 14, 10)
        lay.setSpacing(6)
        self.logo = QLabel()
        self.logo.setPixmap(icons.pixmap("book", Theme.pal["accent"], 26, 1.8))
        lay.addWidget(self.logo)
        lay.addSpacing(4)
        tcol = QVBoxLayout()
        tcol.setSpacing(0)
        t = QLabel("OCR Studio")
        t.setObjectName("appTitle")
        s = QLabel("বাংলা  ·  العربية  ·  English")
        s.setObjectName("appSub")
        tcol.addWidget(t)
        tcol.addWidget(s)
        lay.addLayout(tcol)
        lay.addStretch(1)

        self.b_add = button("Add PDFs", "plus")
        self.b_add.setToolTip("Add PDF files  (Ctrl+O)")
        self.b_add.clicked.connect(self.add_files)
        self.b_folder = button("Add folder", "folder")
        self.b_folder.clicked.connect(self.add_folder)
        self.b_run = button("Start", "play", obj="primary", color_key="accent_text")
        self.b_run.setMinimumWidth(110)
        self.b_run.clicked.connect(self.toggle_queue)
        lay.addWidget(self.b_add)
        lay.addWidget(self.b_folder)
        lay.addSpacing(6)
        lay.addWidget(self.b_run)
        sep = QFrame()
        sep.setObjectName("vsep")
        lay.addWidget(sep)
        self.b_log = tool("activity", "Show activity log", checkable=True)
        self.b_log.toggled.connect(lambda v: self.log.setVisible(v))
        self.b_settings = tool("sliders", "Show settings", checkable=True)
        self.b_settings.setChecked(self.settings.value("drawer", "true") == "true")
        self.b_settings.toggled.connect(self._toggle_drawer)
        self.b_theme = tool("sun" if self.dark else "moon", "Switch light / dark")
        self.b_theme.clicked.connect(self.toggle_theme)
        for b in (self.b_log, self.b_settings, self.b_theme):
            lay.addWidget(b)
        return h

    def _sidebar(self) -> QWidget:
        side = QFrame()
        side.setObjectName("sidebar")
        side.setMinimumWidth(300)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        head = QHBoxLayout()
        head.setContentsMargins(18, 14, 14, 8)
        t = QLabel("Queue")
        t.setObjectName("sectionTitle")
        self.count = QLabel("0")
        self.count.setObjectName("countBadge")
        head.addWidget(t)
        head.addWidget(self.count)
        head.addStretch(1)
        lay.addLayout(head)

        self.side_stack = QStackedWidget()
        empty_wrap = QWidget()
        ew = QVBoxLayout(empty_wrap)
        ew.setContentsMargins(16, 8, 16, 16)
        self.drop = DropZone()
        self.drop.files_dropped.connect(self.add_paths)
        self.drop.clicked.connect(self.add_files)
        ew.addWidget(self.drop)
        self.side_stack.addWidget(empty_wrap)

        self.queue = QueueList()
        self.queue.files_dropped.connect(self.add_paths)
        self.queue.itemSelectionChanged.connect(self.on_select)
        self.queue.customContextMenuRequested.connect(self.queue_menu)
        self.queue.itemDoubleClicked.connect(lambda _: self.open_output())
        self.side_stack.addWidget(self.queue)
        lay.addWidget(self.side_stack, 1)

        foot = QFrame()
        foot.setObjectName("sideFoot")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(10, 6, 10, 6)
        fl.setSpacing(2)
        self.b_retry = tool("retry", "Run again / resume")
        self.b_retry.clicked.connect(self.requeue_selected)
        self.b_cancel = tool("x", "Cancel")
        self.b_cancel.clicked.connect(self.cancel_selected)
        self.b_up = tool("up", "Move up")
        self.b_up.clicked.connect(lambda: self.move_selected(-1))
        self.b_down = tool("down", "Move down")
        self.b_down.clicked.connect(lambda: self.move_selected(1))
        self.b_open = tool("open", "Open output folder")
        self.b_open.clicked.connect(self.open_output)
        self.b_remove = tool("trash", "Remove from queue  (Del)")
        self.b_remove.clicked.connect(self.remove_selected)
        for b in (self.b_retry, self.b_cancel, self.b_up, self.b_down):
            fl.addWidget(b)
        fl.addStretch(1)
        fl.addWidget(self.b_open)
        fl.addWidget(self.b_remove)
        lay.addWidget(foot)
        return side

    # ================================================================ theme
    def toggle_theme(self):
        self.dark = not self.dark
        self.settings.setValue("dark", "true" if self.dark else "false")
        Theme.pal = theme.DARK if self.dark else theme.LIGHT
        self.app.setStyleSheet(theme.stylesheet(Theme.pal))
        for b in self.findChildren(QAbstractButton):
            name = getattr(b, "_icon_name", None)
            if name:
                key = getattr(b, "_icon_key", "text")
                b.setIcon(icons.icon(name, Theme.pal[key], disabled=Theme.pal["faint"]))
        self.b_theme._icon_name = "sun" if self.dark else "moon"
        self.b_theme.setIcon(icons.icon(self.b_theme._icon_name, Theme.pal["text"]))
        self.logo.setPixmap(icons.pixmap("book", Theme.pal["accent"], 26, 1.8))
        self.drop.retheme()
        self.speaker.accent = Theme.pal["accent"]
        self._on_speech_state(self.speaker.state)
        self.refresh(rebuild=True)
        self._update_run_button()

    def _toggle_drawer(self, v: bool):
        self.drawer.setVisible(v)
        self.settings.setValue("drawer", "true" if v else "false")

    # ================================================================ queue view
    def refresh(self, rebuild: bool = False):
        jobs = self.store.all()
        ids = [j["id"] for j in jobs]
        if rebuild or ids != [self.queue.item(i).data(Qt.UserRole) for i in range(self.queue.count())]:
            sel = set(self.selected_ids())
            self.queue.blockSignals(True)
            self.queue.clear()
            self.cards.clear()
            self.items.clear()
            for j in jobs:
                item = QListWidgetItem()
                item.setData(Qt.UserRole, j["id"])
                card = JobCard(j)
                item.setSizeHint(QSize(100, card.sizeHint().height() + 2))
                self.queue.addItem(item)
                self.queue.setItemWidget(item, card)
                self.cards[j["id"]] = card
                self.items[j["id"]] = item
                if j["id"] in sel:
                    item.setSelected(True)
            self.queue.blockSignals(False)
        else:
            for j in jobs:
                self.cards[j["id"]].update_job(j)
        self.side_stack.setCurrentIndex(1 if jobs else 0)
        self.count.setText(str(len(jobs)))
        self._sync_selection_style()
        self._update_summary(jobs)
        self._update_actions()

    def _update_summary(self, jobs=None):
        jobs = jobs if jobs is not None else self.store.all()
        if not jobs:
            self.sum_label.setText("Add PDFs to begin  ·  drag & drop works anywhere in the queue")
            self.overall.setVisible(False)
            return
        total = sum(j["pages_total"] or 0 for j in jobs if j["status"] != CANCELLED)
        done = sum(j["pages_done"] or 0 for j in jobs if j["status"] != CANCELLED)
        n_done = sum(1 for j in jobs if j["status"] == DONE)
        n_wait = sum(1 for j in jobs if j["status"] in (QUEUED, PAUSED, RUNNING))
        n_err = sum(1 for j in jobs if j["status"] == ERROR)
        parts = [f"{len(jobs)} document(s)", f"{n_done} done", f"{n_wait} to do"]
        if n_err:
            parts.append(f"{n_err} failed")
        parts.append(f"{done:,} / {total:,} pages")
        self.sum_label.setText("   ·   ".join(parts))
        self.overall.setVisible(total > 0)
        self.overall.setMaximum(max(1, total))
        self.overall.setValue(done)

    def selected_ids(self) -> list[int]:
        return [it.data(Qt.UserRole) for it in self.queue.selectedItems()]

    def _sync_selection_style(self):
        sel = set(self.selected_ids())
        for jid, card in self.cards.items():
            card.set_selected(jid in sel)

    def _update_actions(self):
        has = bool(self.selected_ids())
        for b in (self.b_retry, self.b_cancel, self.b_up, self.b_down, self.b_open, self.b_remove):
            b.setEnabled(has)
        self.drawer.b_apply.setEnabled(has)

    def on_select(self):
        self._sync_selection_style()
        self._update_actions()
        ids = self.selected_ids()
        if len(ids) == 1:
            j = self.store.get(ids[0])
            page = 0
            if self.current and j["id"] == self.current["id"]:
                page = max(0, (j["pages_done"] or 1) - 1)
            self.reader.open_job(j, page)

    def queue_menu(self, pos):
        if not self.selected_ids():
            return
        m = QMenu(self)
        m.addAction(icons.icon("retry", Theme.pal["text"]), "Run again / resume", self.requeue_selected)
        m.addAction(icons.icon("x", Theme.pal["text"]), "Cancel", self.cancel_selected)
        m.addSeparator()
        m.addAction(icons.icon("open", Theme.pal["text"]), "Open output folder", self.open_output)
        m.addAction(icons.icon("sliders", Theme.pal["text"]), "Apply current settings", self.apply_to_selected)
        m.addSeparator()
        m.addAction(icons.icon("up", Theme.pal["text"]), "Move up", lambda: self.move_selected(-1))
        m.addAction(icons.icon("down", Theme.pal["text"]), "Move down", lambda: self.move_selected(1))
        m.addSeparator()
        m.addAction(icons.icon("trash", Theme.pal["err"]), "Remove", self.remove_selected)
        m.exec(self.queue.mapToGlobal(pos))

    def logmsg(self, msg: str):
        self.log.appendPlainText(time.strftime("%H:%M:%S  ") + msg)

    # ================================================================ adding
    def add_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Add PDFs", self.settings.value("last_dir", ""), "PDF files (*.pdf)")
        if files:
            self.settings.setValue("last_dir", str(Path(files[0]).parent))
            self.add_paths(files)

    def add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Add every PDF in a folder", self.settings.value("last_dir", ""))
        if d:
            self.settings.setValue("last_dir", d)
            self.add_paths([d])

    def current_options(self) -> dict:
        o = self.drawer.options()
        self.settings.setValue("options", json.dumps(o))
        return o

    def add_paths(self, paths: list[str]):
        opts = self.current_options()
        added = []
        for p in paths:
            pp = Path(p)
            files = sorted(pp.rglob("*.pdf")) if pp.is_dir() else [pp]
            for f in files:
                if f.suffix.lower() != ".pdf" or f.stem.endswith("_ocr"):
                    continue
                jid = self.store.add(str(f), opts)
                try:
                    with fitz.open(str(f)) as d:
                        self.store.update(jid, pages_total=d.page_count)
                except Exception as e:
                    self.store.update(jid, status=ERROR, error=f"Cannot open: {e}")
                added.append(jid)
        self.logmsg(f"Added {len(added)} PDF(s)")
        self.refresh()
        if added and not self.selected_ids():
            self.items[added[0]].setSelected(True)
        if self.queue_running and self.proc is None:
            self.run_next()

    # ================================================================ queue control
    def toggle_queue(self):
        if self.queue_running:
            self.pause_queue()
        else:
            self.start_queue()

    def _update_run_button(self):
        running = self.queue_running
        self.b_run.setText("Pause" if running else "Start")
        name = "pause" if running else "play"
        self.b_run._icon_name = name
        self.b_run.setIcon(icons.icon(name, Theme.pal["accent_text"]))

    def start_queue(self):
        # paused/failed-midway jobs are picked up by next_queued() and resume
        if not self.store.next_queued():
            failed = [j for j in self.store.all() if j["status"] in (ERROR, CANCELLED)]
            if failed:
                QMessageBox.information(
                    self, "Nothing to run",
                    f"{len(failed)} document(s) failed or were cancelled.\n"
                    "Select them and press  ↻ Run again  to retry.")
            elif self.store.all():
                self.sum_label.setText("Everything in the queue is already done.")
            else:
                self.add_files()
            return
        self.queue_running = True
        self._update_run_button()
        self.logmsg("Queue started")
        self.run_next()

    def pause_queue(self):
        self.queue_running = False
        self._update_run_button()
        if self.proc:
            self.stop_reason = PAUSED
            self.kill_worker()
        self.logmsg("Paused. Finished pages are kept; Start resumes from the same page.")

    def run_next(self):
        if not self.queue_running or self.proc is not None:
            return
        job = self.store.next_queued()
        if not job:
            self.queue_running = False
            self._update_run_button()
            self.logmsg("Queue finished")
            self._update_summary()
            QApplication.alert(self)
            return
        self.current = job
        self.stop_reason = ""
        self.buf = b""
        CACHE.mkdir(exist_ok=True)
        job_file = CACHE / f"job_{job['id']}.json"
        job_file.write_text(json.dumps(job), encoding="utf-8")
        self.store.update(job["id"], status=RUNNING, error="")
        self.refresh()
        self.logmsg(f"Starting: {Path(job['path']).name}  [{job['options']['engine']}, {'+'.join(job['options']['langs'])}]")
        if len(self.selected_ids()) <= 1 and (not self.reader.job or self.reader.job["status"] != RUNNING):
            self.queue.clearSelection()
            self.items[job["id"]].setSelected(True)

        proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        env.insert("PYTHONUNBUFFERED", "1")
        proc.setProcessEnvironment(env)
        proc.setWorkingDirectory(str(ROOT))
        proc.readyReadStandardOutput.connect(self.on_stdout)
        proc.readyReadStandardError.connect(self.on_stderr)
        proc.finished.connect(self.on_finished)
        self.proc = proc
        proc.start(sys.executable, ["-m", "app.worker", str(job_file)])

    def kill_worker(self):
        """Kill the worker and its whole process tree (pool + tesseract children)."""
        if not self.proc:
            return
        pid = self.proc.processId()
        if pid and os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            self.proc.kill()

    def on_stderr(self):
        data = bytes(self.proc.readAllStandardError()).decode("utf-8", "replace")
        for line in data.splitlines():
            line = line.strip()
            # tqdm progress bars and warnings are noise for the user
            if line and "it/s]" not in line and "s/it]" not in line and "%|" not in line:
                self.logmsg("  " + line[:400])

    def on_stdout(self):
        self.buf += bytes(self.proc.readAllStandardOutput())
        *lines, self.buf = self.buf.split(b"\n")
        for raw in lines:
            raw = raw.strip()
            if not raw:
                continue
            try:
                ev = json.loads(raw.decode("utf-8"))
            except Exception:
                self.logmsg("  " + raw.decode("utf-8", "replace")[:400])
                continue
            self.handle_event(ev)

    def handle_event(self, ev: dict):
        job = self.current
        jid = job["id"]
        card = self.cards.get(jid)
        t = ev.get("type")
        if t == "start":
            self.store.update(jid, pages_total=ev["total"], pages_done=ev["done"])
            self.speed[jid] = (time.time(), ev["done"])
            self.refresh()
            if ev["done"]:
                self.logmsg(f"Resuming: {ev['done']}/{ev['total']} pages already done")
            if card:
                card.set_speed("Loading engine…")
        elif t == "page":
            done, total = ev["done"], ev["total"]
            self.store.update(jid, pages_done=done)
            if card:
                card.set_progress(done, total)
                t0, d0 = self.speed.get(jid, (time.time(), done))
                el = time.time() - t0
                if done > d0 and el > 1:
                    ppm = (done - d0) / el * 60
                    eta = (total - done) / max(ppm, 1e-6) * 60
                    card.set_speed(f"Page {done} of {total}   ·   {ppm:.1f} pages/min   ·   {fmt_eta(eta)} left")
                else:
                    card.set_speed(f"Page {done} of {total}")
            self._update_summary()
            if self.reader.job and self.reader.job["id"] == jid and not self.speaker.active:
                if self.reader.b_live.isChecked() and time.time() - self.last_live > 0.7:
                    self.last_live = time.time()
                    self.reader.go(ev["page"])
                elif self.reader.pno == ev["page"]:
                    self.reader.refresh_text()
        elif t == "log":
            self.logmsg(ev["msg"])
            if card and self.store.get(jid)["pages_done"] == 0:
                card.set_speed(ev["msg"])
        elif t == "done":
            self.store.update(jid, status=DONE, outputs=ev["outputs"])
            for o in ev["outputs"]:
                self.logmsg(f"  → {o}")
        elif t == "error":
            self.store.update(jid, status=ERROR, error=ev["msg"])
            self.logmsg(f"ERROR: {ev['msg']}")
            if ev.get("trace"):
                self.log.appendPlainText(ev["trace"])
            self.b_log.setChecked(True)

    def on_finished(self, code, _status):
        job = self.current
        self.on_stdout()
        cur = self.store.get(job["id"]) if job else None
        if cur and cur["status"] == RUNNING:
            if self.stop_reason == PAUSED:
                self.store.update(job["id"], status=PAUSED)
            elif self.stop_reason == CANCELLED:
                self.store.update(job["id"], status=CANCELLED)
            else:
                self.store.update(job["id"], status=ERROR, error=f"Worker stopped unexpectedly (code {code})")
                self.b_log.setChecked(True)
        if cur and self.store.get(job["id"])["status"] == DONE:
            self.logmsg(f"Finished: {Path(job['path']).name}")
        (CACHE / f"job_{job['id']}.json").unlink(missing_ok=True)
        self.proc.deleteLater()
        self.proc = None
        self.current = None
        self.refresh()
        if self.reader.job and job and self.reader.job["id"] == job["id"]:
            self.reader.job = self.store.get(job["id"])
            if not self.speaker.active:
                self.reader.refresh_text()
        QTimer.singleShot(200, self.run_next)

    # ================================================================ row actions
    def cancel_selected(self):
        for jid in self.selected_ids():
            if self.current and jid == self.current["id"] and self.proc:
                self.stop_reason = CANCELLED
                self.kill_worker()
            else:
                j = self.store.get(jid)
                if j and j["status"] in (QUEUED, PAUSED):
                    self.store.update(jid, status=CANCELLED)
        self.refresh()

    def requeue_selected(self):
        n = 0
        for jid in self.selected_ids():
            j = self.store.get(jid)
            if j and j["status"] in (ERROR, CANCELLED, DONE, PAUSED):
                self.store.update(jid, status=QUEUED, error="")
                n += 1
        self.refresh()
        if n and not self.queue_running:
            self.start_queue()

    def remove_selected(self):
        ids = self.selected_ids()
        if not ids:
            return
        if self.current and self.current["id"] in ids:
            QMessageBox.information(self, "Still running", "Pause or cancel this document before removing it.")
            ids.remove(self.current["id"])
        if self.reader.job and self.reader.job["id"] in ids:
            self.reader.open_job(None)
        for jid in ids:
            self.store.remove(jid)
        self.refresh()

    def move_selected(self, d: int):
        ids = self.selected_ids()
        for jid in (ids if d < 0 else reversed(ids)):
            self.store.move(jid, d)
        self.refresh()
        for jid in ids:
            self.items[jid].setSelected(True)

    def apply_to_selected(self):
        opts = self.current_options()
        n = 0
        for jid in self.selected_ids():
            j = self.store.get(jid)
            if j and j["status"] in (QUEUED, ERROR, CANCELLED, DONE, PAUSED):
                self.store.clear_cache(jid)  # different engine/DPI invalidates cached pages
                self.store.update(jid, options=opts, pages_done=0,
                                  status=QUEUED if j["status"] != DONE else DONE)
                n += 1
        self.sum_label.setText(f"Settings applied to {n} document(s)")
        self.refresh()
        if self.reader.job and self.reader.job["id"] in self.selected_ids():
            self.reader.job = self.store.get(self.reader.job["id"])
            self.reader.refresh_text()

    def open_output(self):
        ids = self.selected_ids()
        if not ids:
            return
        j = self.store.get(ids[0])
        folder = j["options"].get("out_dir") or str(Path(j["path"]).parent)
        if j["outputs"] and os.name == "nt":
            subprocess.Popen(["explorer", "/select,", str(Path(j["outputs"][0]))])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def closeEvent(self, e):
        if self.proc:
            r = QMessageBox.question(self, "OCR is running",
                                     "A document is being processed. Pause it and quit?\nProgress is kept.")
            if r != QMessageBox.Yes:
                e.ignore()
                return
            self.queue_running = False
            self.stop_reason = PAUSED
            self.kill_worker()
            self.proc.waitForFinished(3000)
            self.store.update(self.current["id"], status=PAUSED)
        self.speaker.shutdown()
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("options", json.dumps(self.drawer.options()))
        e.accept()


def main():
    if os.name == "nt":
        import ctypes
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("OCRStudio.App")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName("OCR Studio")
    app.setStyle("Fusion")
    w = MainWindow(app)
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
