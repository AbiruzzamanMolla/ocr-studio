"""Render README screenshots from the bundled sample PDF using a throwaway queue DB.

    python tools/demo_shot.py docs/screenshot-dark.png [--light]
Requires samples/out_surya/sample_mixed_ocr.pdf (run the sample through the app first).
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QSettings, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import app.jobstore as js  # noqa: E402
import app.main as m  # noqa: E402
from app.config import DEFAULT_OPTIONS, ROOT  # noqa: E402

tmpdir = tempfile.mkdtemp()
db = os.path.join(tmpdir, "demo.db")
store = js.JobStore(db)
sample = str(ROOT / "samples" / "sample_mixed.pdf")
opts_acc = {**DEFAULT_OPTIONS, "engine": "surya"}
demo = [
    (sample, opts_acc, "done", 3, 3, [str(ROOT / "samples/out_surya/sample_mixed_ocr.pdf")]),
    (str(ROOT / "samples/Tafsir Ibn Kathir vol 2.pdf"), opts_acc, "paused", 612, 248, []),
    (str(ROOT / "samples/History of Bengal.pdf"), DEFAULT_OPTIONS, "queued", 340, 0, []),
    (str(ROOT / "samples/Riyadus Saliheen.pdf"), DEFAULT_OPTIONS, "queued", 1180, 0, []),
]
for i, (path, o, st, tot, done, outs) in enumerate(demo):
    jid = store.add(path, o)
    store.update(jid, status=st, pages_total=tot, pages_done=done, outputs=outs)
    store.db.execute("UPDATE jobs SET id=? WHERE id=?", (90001 + i, jid))
store.db.commit()
js.JobStore.__init__.__defaults__ = (db,)

# throwaway settings so the user's theme/geometry are untouched
ini = os.path.join(tmpdir, "s.ini")
QSettings(ini, QSettings.IniFormat).setValue("dark", "false" if "--light" in sys.argv else "true")
class _S(QSettings):
    def __init__(self, *_a, **_k):
        super().__init__(ini, QSettings.IniFormat)


m.QSettings = _S

app = QApplication(sys.argv)
app.setStyle("Fusion")
w = m.MainWindow(app)
w.resize(1600, 950)
w.show()


def snap():
    w.queue.item(0).setSelected(True)
    QTimer.singleShot(900, lambda: (w.grab().save(sys.argv[1]), app.quit()))


QTimer.singleShot(500, snap)
app.exec()
print("saved", sys.argv[1], json.dumps({"db": db}))
