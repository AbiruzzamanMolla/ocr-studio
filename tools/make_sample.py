"""Create a scanned-looking 3-page test PDF (Bangla, Arabic, English) with no text layer."""
import sys

import pymupdf as fitz

TEXTS = [
    ("Vrinda", "আমার সোনার বাংলা, আমি তোমায় ভালোবাসি। চিরদিন তোমার আকাশ, তোমার বাতাস, আমার প্রাণে বাজায় বাঁশি। "
               "বাংলাদেশের রাজধানী ঢাকা একটি বড় শহর।", "ltr"),
    ("Arial", "بسم الله الرحمن الرحيم. اللغة العربية من أكثر اللغات انتشاراً في العالم، "
              "ويتحدث بها أكثر من أربعمائة مليون شخص.", "rtl"),
    ("Arial", "The quick brown fox jumps over the lazy dog. Optical character recognition "
              "converts scanned documents into searchable, editable text.", "ltr"),
]

FONTFILES = {"Vrinda": "vrinda.ttf", "Arial": "arial.ttf"}
ARCH = fitz.Archive("C:/Windows/Fonts")
out = sys.argv[1]
tmp = fitz.open()
for font, text, direction in TEXTS:
    page = tmp.new_page(width=595, height=842)
    css = (f"@font-face {{font-family: F; src: url({FONTFILES[font]});}} "
           f"* {{font-family: F; font-size: 18px; direction: {direction};}}")
    html = f'<p dir="{direction}">{text}</p>'
    page.insert_htmlbox(fitz.Rect(50, 60, 545, 400), html, css=css, archive=ARCH)
    page.insert_htmlbox(fitz.Rect(50, 420, 545, 780), html, css=css.replace("18px", "14px"), archive=ARCH)

scan = fitz.open()
for page in tmp:
    pix = page.get_pixmap(dpi=200, colorspace=fitz.csGRAY)
    p = scan.new_page(width=page.rect.width, height=page.rect.height)
    p.insert_image(p.rect, pixmap=pix)
scan.save(out)
print("pages:", scan.page_count, "has text:", any(pg.get_text().strip() for pg in scan))
