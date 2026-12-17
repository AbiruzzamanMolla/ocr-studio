"""Dark / light palettes and the application stylesheet."""
from __future__ import annotations

from string import Template

DARK = {
    "bg": "#121418",
    "panel": "#181b21",
    "surface": "#1f232b",
    "surface2": "#272c36",
    "hover": "#2d333e",
    "border": "#2c313b",
    "text": "#e7e5e0",
    "muted": "#9298a3",
    "faint": "#5d6470",
    "accent": "#e3a857",
    "accent_hover": "#efb96d",
    "accent_text": "#1b1408",
    "accent_soft": "rgba(227,168,87,0.14)",
    "reader_bg": "#0e1013",
    "paper": "#1c1a17",
    "paper_text": "#ebe3d2",
    "ok": "#5cb87a",
    "err": "#e0605a",
    "warn": "#e3a857",
    "run": "#62a8e8",
    "idle": "#8a919c",
}

LIGHT = {
    "bg": "#f3f1ec",
    "panel": "#faf8f4",
    "surface": "#ffffff",
    "surface2": "#f0ede6",
    "hover": "#ebe7de",
    "border": "#e2ddd2",
    "text": "#24211c",
    "muted": "#6e685d",
    "faint": "#a8a194",
    "accent": "#b7701f",
    "accent_hover": "#a3621a",
    "accent_text": "#ffffff",
    "accent_soft": "rgba(183,112,31,0.12)",
    "reader_bg": "#e6e2d9",
    "paper": "#fbf7ee",
    "paper_text": "#2b2620",
    "ok": "#2f8f54",
    "err": "#c2413b",
    "warn": "#b7701f",
    "run": "#2f74c0",
    "idle": "#8a8478",
}

QSS = Template("""
* { font-family: "Segoe UI Variable Text", "Segoe UI", "Nirmala UI"; font-size: 10pt; color: $text; }
QMainWindow, #root { background: $bg; }
QToolTip { background: $surface2; color: $text; border: 1px solid $border; padding: 6px 8px; border-radius: 6px; }

/* header */
#header { background: $panel; border-bottom: 1px solid $border; }
#appTitle { font-size: 13pt; font-weight: 600; }
#appSub { color: $muted; font-size: 9pt; }
#vsep { background: $border; min-width: 1px; max-width: 1px; margin: 8px 4px; }

/* buttons */
QPushButton, QToolButton { background: transparent; border: 1px solid transparent; border-radius: 8px; padding: 7px 12px; }
QPushButton:hover, QToolButton:hover { background: $hover; }
QPushButton:pressed, QToolButton:pressed { background: $surface2; }
QPushButton:disabled, QToolButton:disabled { color: $faint; }
QToolButton:checked { background: $accent_soft; color: $accent; }
QPushButton#primary { background: $accent; color: $accent_text; font-weight: 600; padding: 7px 16px; }
QPushButton#primary:hover { background: $accent_hover; }
QPushButton#primary:disabled { background: $surface2; color: $faint; }
QPushButton#secondary { background: $surface; border: 1px solid $border; }
QPushButton#secondary:hover { background: $hover; }
QToolButton#iconBtn { padding: 6px; border-radius: 7px; }

/* sidebar / queue */
#sidebar { background: $panel; border-right: 1px solid $border; }
#sectionTitle { font-size: 11pt; font-weight: 600; }
#countBadge { background: $surface2; color: $muted; border-radius: 9px; padding: 1px 8px; font-size: 8.5pt; }
QListWidget#queue { background: transparent; border: none; outline: 0; padding: 4px 8px; }
QListWidget#queue::item { background: transparent; border: none; margin: 3px 0; }
QListWidget#queue::item:selected { background: transparent; }
#card { background: $surface; border: 1px solid $border; border-radius: 12px; }
#card:hover { border-color: $faint; }
#card[selected="true"] { border: 1px solid $accent; background: $surface; }
#cardTitle { font-weight: 600; font-size: 10pt; }
#cardMeta { color: $muted; font-size: 8.5pt; }
#cardFoot { color: $muted; font-size: 8.5pt; }
#chip { border-radius: 9px; padding: 2px 9px; font-size: 8pt; font-weight: 600; }
#emptyTitle { font-size: 12pt; font-weight: 600; }
#emptySub { color: $muted; }
#dropZone { border: 2px dashed $border; border-radius: 14px; background: transparent; }
#sideFoot { border-top: 1px solid $border; }

QProgressBar { background: $surface2; border: none; border-radius: 2px; max-height: 4px; min-height: 4px; }
QProgressBar::chunk { background: $accent; border-radius: 2px; }
QProgressBar#overall { max-height: 6px; min-height: 6px; border-radius: 3px; }
QProgressBar#overall::chunk { border-radius: 3px; }

/* reader */
#reader { background: $reader_bg; }
#readerBar { background: $panel; border-bottom: 1px solid $border; }
#docTitle { font-weight: 600; font-size: 10.5pt; }
#docSub { color: $muted; font-size: 8.5pt; }
#pageScroll, #pageScroll > QWidget > QWidget { background: $reader_bg; border: none; }
QTextEdit#paper { background: $paper; color: $paper_text; border: none; border-radius: 10px;
                  selection-background-color: $accent; selection-color: $accent_text; }
#paneLabel { color: $muted; font-size: 8pt; font-weight: 600; letter-spacing: 1px; }
#readerEmpty { color: $muted; font-size: 11pt; }
QPlainTextEdit#log { background: $panel; border: none; border-top: 1px solid $border;
                     font-family: "Cascadia Mono", Consolas; font-size: 9pt; color: $muted; padding: 6px; }
QSpinBox#pageBox { background: $surface; border: 1px solid $border; border-radius: 7px; padding: 4px 6px; min-width: 52px; }

/* segmented */
#segment { background: $surface2; border-radius: 9px; }
#segment QToolButton { border-radius: 7px; padding: 5px 10px; color: $muted; }
#segment QToolButton:checked { background: $surface; color: $text; }

/* settings drawer */
#drawer { background: $panel; border-left: 1px solid $border; }
#drawerTitle { font-size: 11pt; font-weight: 600; }
#fieldLabel { color: $muted; font-size: 8.5pt; font-weight: 600; letter-spacing: 0.5px; }
#engineCard { background: $surface; border: 1px solid $border; border-radius: 12px; padding: 10px 12px; text-align: left; }
#engineCard:hover { border-color: $faint; }
#engineCard:checked { border: 1px solid $accent; background: $accent_soft; }
#engineName { font-weight: 600; }
#engineDesc { color: $muted; font-size: 8.5pt; }
QPushButton#toggleChip { background: $surface; border: 1px solid $border; border-radius: 15px; padding: 5px 12px; }
QPushButton#toggleChip:checked { background: $accent_soft; border-color: $accent; color: $accent; font-weight: 600; }
QLineEdit, QSpinBox, QComboBox { background: $surface; border: 1px solid $border; border-radius: 8px; padding: 6px 8px; }
QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border-color: $accent; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView { background: $surface; border: 1px solid $border; selection-background-color: $hover; outline: 0; }
QSpinBox::up-button, QSpinBox::down-button { width: 0; border: none; }
QCheckBox { spacing: 8px; }
QCheckBox::indicator { width: 34px; height: 18px; border-radius: 9px; background: $surface2; border: 1px solid $border; }
QCheckBox::indicator:checked { background: $accent; border-color: $accent; }
#advToggle { color: $muted; text-align: left; padding: 6px 0; }
#hint { color: $faint; font-size: 8.5pt; }

/* scrollbars & splitters */
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $surface2; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: $hover; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: $surface2; border-radius: 4px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background: none; border: none; width: 0; height: 0; }
QSplitter::handle { background: $border; }
QSplitter::handle:horizontal { width: 1px; }
QSplitter::handle:vertical { height: 1px; }
QMenu { background: $surface; border: 1px solid $border; border-radius: 8px; padding: 4px; }
QMenu::item { padding: 6px 18px 6px 10px; border-radius: 5px; }
QMenu::item:selected { background: $hover; }
QMenu::separator { height: 1px; background: $border; margin: 4px 6px; }
QStatusBar { background: $panel; border-top: 1px solid $border; color: $muted; }
QStatusBar QLabel { color: $muted; font-size: 8.5pt; padding: 3px 12px; }
QStatusBar QProgressBar { margin-right: 14px; }
""")


def stylesheet(pal: dict) -> str:
    return QSS.substitute(pal)
