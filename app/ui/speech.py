"""Read-aloud controller: drives the TTS worker process and plays chunks in order,
highlighting each sentence in the reader as it is spoken."""
from __future__ import annotations

import json
import shutil
import sys

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QTextCursor
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import QTextEdit

from app.config import CACHE, ROOT
from app.tts import chunk_text

PREFETCH = 5
IDLE, LOADING, PLAYING, PAUSED = "idle", "loading", "playing", "paused"


class Speaker(QObject):
    state_changed = Signal(str)
    message = Signal(str)

    def __init__(self, reader, settings, accent: str):
        super().__init__()
        self.reader = reader
        self.settings = settings
        self.accent = accent
        self.engine = settings.value("tts_engine", "natural")
        self.voice = settings.value("tts_voice", "female")
        self.rate = int(settings.value("tts_rate", 0))
        self.continue_pages = settings.value("tts_continue", "true") == "true"

        self.proc: QProcess | None = None
        self.buf = b""
        self.state = IDLE
        self.gen = 0
        self.chunks = []
        self.idx = 0
        self.paths: dict[int, str] = {}
        self.pending: dict[int, tuple[int, int]] = {}  # request id -> (gen, idx)
        self.next_rid = 1
        self.retries: dict[int, int] = {}
        self._navigating = False

        self.audio = QAudioOutput()
        self.audio.setVolume(1.0)
        self.player = QMediaPlayer()
        self.player.setAudioOutput(self.audio)
        self.player.mediaStatusChanged.connect(self._on_media_status)
        self.player.errorOccurred.connect(lambda *_: self._advance())
        reader.page_changed.connect(self._on_page_changed)
        shutil.rmtree(CACHE / "tts", ignore_errors=True)  # audio cache is per session

    # ------------------------------------------------------------- settings
    def set_option(self, key: str, value):
        setattr(self, key, value)
        self.settings.setValue("tts_" + {"continue_pages": "continue"}.get(key, key),
                               ("true" if value else "false") if isinstance(value, bool) else value)
        if self.state in (PLAYING, LOADING, PAUSED):
            # restart from the current sentence with the new voice/speed
            pos = self.chunks[self.idx].start if self.idx < len(self.chunks) else 0
            self.stop()
            self.start(pos)

    @property
    def active(self) -> bool:
        return self.state != IDLE

    # ------------------------------------------------------------- control
    def toggle(self):
        if self.state == PLAYING:
            self.player.pause()
            self._set_state(PAUSED)
        elif self.state == PAUSED:
            self.player.play()
            self._set_state(PLAYING)
        elif self.state == IDLE:
            cur = self.reader.paper.textCursor()
            self.start(cur.selectionStart() if cur.hasSelection() or cur.position() > 0 else 0)

    def start(self, from_pos: int = 0):
        if not self.reader.text_ready:
            self.message.emit("Nothing to read on this page yet")
            return
        self._ensure_worker()
        self.gen += 1
        self.paths.clear()
        self.retries.clear()
        text = self.reader.paper.toPlainText()
        langs = (self.reader.job or {}).get("options", {}).get("langs", ["ben"])
        self.chunks = chunk_text(text, default=langs[0] if langs else "ben")
        if not self.chunks:
            self._page_finished()
            return
        self.idx = next((i for i, c in enumerate(self.chunks) if c.end > from_pos), 0)
        self._set_state(LOADING)
        self._prefetch()
        self._highlight()

    def stop(self):
        self.gen += 1
        if self.proc and self.proc.state() == QProcess.Running:
            self.proc.write((json.dumps({"gen": self.gen}) + "\n").encode())  # drop queued requests
        self.player.stop()
        self.chunks = []
        self.reader.paper.setExtraSelections([])
        self._set_state(IDLE)

    def shutdown(self):
        self.stop()
        if self.proc:
            self.proc.kill()
            self.proc.waitForFinished(2000)

    # ------------------------------------------------------------- worker
    def _ensure_worker(self):
        if self.proc and self.proc.state() != QProcess.NotRunning:
            return
        p = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        env.insert("PYTHONUNBUFFERED", "1")
        p.setProcessEnvironment(env)
        p.setWorkingDirectory(str(ROOT))
        p.readyReadStandardOutput.connect(self._on_stdout)
        p.readyReadStandardError.connect(lambda: p.readAllStandardError())
        p.start(sys.executable, ["-m", "app.tts_worker"])
        self.proc = p

    def _request(self, i: int):
        if i >= len(self.chunks) or i in self.paths or any(v == (self.gen, i) for v in self.pending.values()):
            return
        c = self.chunks[i]
        rid = self.next_rid
        self.next_rid += 1
        self.pending[rid] = (self.gen, i)
        req = {"id": rid, "gen": self.gen, "text": c.text, "lang": c.lang, "engine": self.engine,
               "voice": self.voice, "rate": self.rate}
        self.proc.write((json.dumps(req, ensure_ascii=False) + "\n").encode("utf-8"))

    def _prefetch(self):
        for i in range(self.idx, min(len(self.chunks), self.idx + PREFETCH)):
            self._request(i)

    def _on_stdout(self):
        self.buf += bytes(self.proc.readAllStandardOutput())
        *lines, self.buf = self.buf.split(b"\n")
        for raw in lines:
            try:
                msg = json.loads(raw.decode("utf-8"))
            except Exception:
                continue
            if "log" in msg:
                self.message.emit(msg["log"])
                continue
            rid = msg.get("id")
            if rid not in self.pending:
                continue
            gen, i = self.pending.pop(rid)
            if gen != self.gen:
                continue  # stale (stopped / restarted meanwhile)
            if "error" in msg and msg.get("retry"):
                n = self.retries.get(i, 0) + 1
                self.retries[i] = n
                if n > 6:
                    self.message.emit("Natural voice is not reachable. Check your internet, "
                                      "or pick the offline voice in the ⋯ menu.")
                    self.stop()
                    return
                if i == self.idx:
                    self.message.emit("Waiting for the voice service…")
                g = self.gen
                QTimer.singleShot(1500 * n, lambda g=g, i=i: self._request(i) if g == self.gen else None)
                continue
            if "error" in msg:
                self.message.emit("Speech error: " + msg["error"])
                self.paths[i] = ""
            else:
                self.paths[i] = msg["path"]
            if i == self.idx and self.state == LOADING:
                self._play_current()

    # ------------------------------------------------------------- playback
    def _play_current(self):
        path = self.paths.get(self.idx)
        if path is None:
            self._set_state(LOADING)
            self._request(self.idx)
            return
        if not path:  # failed chunk: skip it
            self._advance()
            return
        self._highlight()
        self.player.setSource(QUrl.fromLocalFile(path))
        self.player.play()
        self._set_state(PLAYING)
        self._prefetch()

    def _on_media_status(self, status):
        if status == QMediaPlayer.EndOfMedia and self.state == PLAYING:
            self._advance()

    def _advance(self):
        if self.state == IDLE:
            return
        self.idx += 1
        if self.idx >= len(self.chunks):
            self._page_finished()
        else:
            self._play_current()

    def _page_finished(self):
        r = self.reader
        if self.continue_pages and r.doc and r.pno < r.doc.page_count - 1:
            self._navigating = True
            r.go(r.pno + 1)
            self._navigating = False
            if r.text_ready:
                self.start(0)
                return
            self.message.emit("Stopped: the next page has not been recognized yet")
        self.stop()

    def _on_page_changed(self, _pno: int):
        if not self._navigating and self.active:
            self.stop()

    # ------------------------------------------------------------- ui
    def _highlight(self):
        if self.idx >= len(self.chunks):
            return
        c = self.chunks[self.idx]
        sel = QTextEdit.ExtraSelection()
        cur = QTextCursor(self.reader.paper.document())
        cur.setPosition(c.start)
        cur.setPosition(c.end, QTextCursor.KeepAnchor)
        sel.cursor = cur
        col = QColor(self.accent)
        col.setAlpha(70)
        sel.format.setBackground(col)
        self.reader.paper.setExtraSelections([sel])
        view = QTextCursor(self.reader.paper.document())
        view.setPosition(c.start)
        self.reader.paper.setTextCursor(view)
        self.reader.paper.ensureCursorVisible()

    def _set_state(self, s: str):
        if s != self.state:
            self.state = s
            self.state_changed.emit(s)
