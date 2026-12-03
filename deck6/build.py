"""Builds deck6/index.html from CSV_to_MySQL_ETL_Pipeline6.pptx.

Every position, size, colour, font and image comes from the .pptx itself (1920×1080 stage, 1 pt = 2 px);
only motion is added. Run:  ../.venv/bin/python build.py [path/to/deck.pptx]
"""
import base64
import html
import re
import sys
from pathlib import Path

from lxml import etree
from pptx import Presentation

SRC = Path(sys.argv[1] if len(sys.argv) > 1 else "/Users/arpitsingh/Downloads/CSV_to_MySQL_ETL_Pipeline6.pptx")
OUT = Path(__file__).with_name("index.html")
EMU = 12192000 / 1920
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
THEME = {"TEXT_1": "#0B0B0F", "DARK_1": "#0B0B0F", "TEXT_2": "#1D1D1F", "DARK_2": "#1D1D1F", "BACKGROUND_1": "#FFFFFF",
         "LIGHT_1": "#FFFFFF", "BACKGROUND_2": "#F5F5F7", "LIGHT_2": "#F5F5F7", "ACCENT_1": "#0A7AFF", "ACCENT_2": "#6E6E73",
         "ACCENT_3": "#37DCDE", "ACCENT_4": "#1C2E80", "ACCENT_5": "#D2D2D7", "ACCENT_6": "#1A70D6"}
SCHEME = {"tx1": "#0B0B0F", "tx2": "#1D1D1F", "bg1": "#FFFFFF", "bg2": "#F5F5F7", "accent1": "#0A7AFF", "accent2": "#6E6E73",
          "accent5": "#D2D2D7"}

px = lambda v: round(v / EMU, 2)
esc = lambda s: html.escape(s, quote=True)


def color_of(font, default="#0B0B0F"):
    try:
        c = font.color
        if c.type == 1:
            return "#" + str(c.rgb)
        if c.type == 2:
            return THEME.get(str(c.theme_color).split()[0].replace("MSO_THEME_COLOR.", ""), default)
    except Exception:
        pass
    return default


def b64(blob, mime):
    return f"data:{mime};base64," + base64.b64encode(blob).decode()


def text_box(sh, cls, extra=""):
    tf = sh.text_frame
    bp = tf._txBody.find(A + "bodyPr")
    anchor = {"t": "flex-start", "ctr": "center", "b": "flex-end"}.get(bp.get("anchor", "t") if bp is not None else "t", "flex-start")
    paras, last = [], 18
    for p in tf.paragraphs:
        algn = p._p.find(A + "pPr")
        align = {"ctr": "center", "r": "right"}.get(algn.get("algn") if algn is not None else None, "left")
        runs = []
        for r in p.runs:
            sz = r.font.size.pt if r.font.size else last
            last = sz
            mono = (r.font.name or "") == "Courier New"
            runs.append(f'<span style="font-size:{sz * 2:g}px;{"font-weight:700;" if r.font.bold else ""}color:{color_of(r.font)};'
                        f'{"font-family:var(--mono);" if mono else ""}">{esc(r.text)}</span>')
        end = p._p.find(A + "endParaRPr")
        if end is not None and end.get("sz"):
            last = int(end.get("sz")) / 100
        body = "".join(runs) if runs else "&#8203;"
        mono_line = any("var(--mono)" in x for x in runs)
        paras.append(f'<div class="p{" code" if mono_line or (not runs and cls == "codetext") else ""}" style="text-align:{align};'
                     f'{"" if runs else f"font-size:{last * 2:g}px;"}">{body}</div>')
    return (f'<div class="tb {cls}" {extra} style="left:{px(sh.left)}px;top:{px(sh.top)}px;width:{px(sh.width)}px;'
            f'height:{px(sh.height)}px;justify-content:{anchor}">{"".join(paras)}</div>')


def adj_of(sh, default=16667):
    gd = sh._element.find(".//" + A + "prstGeom/" + A + "avLst/" + A + "gd")
    return int(re.search(r"val (\d+)", gd.get("fmla")).group(1)) if gd is not None else default


def table(sh):
    t = sh.table
    cols = "".join(f'<col style="width:{px(c.width)}px">' for c in t.columns)
    rows = []
    for ri, r in enumerate(t.rows):
        cells = []
        for c in r.cells:
            run = next((x for p in c.text_frame.paragraphs for x in p.runs), None)
            txt = c.text_frame.text
            st = f'color:{color_of(run.font) if run else "#0B0B0F"};{"font-weight:700;" if run and run.font.bold else ""}'
            cells.append(f'<td style="{st}">{esc(txt) if txt else "&#8203;"}</td>')
        rows.append(f'<tr class="tr" style="height:{px(r.height)}px">{"".join(cells)}</tr>')
    return (f'<table class="tbl" data-b="rows" style="left:{px(sh.left)}px;top:{px(sh.top)}px;width:{px(sh.width)}px">'
            f'<colgroup>{cols}</colgroup>{"".join(rows)}</table>')


def build():
    prs = Presentation(str(SRC))
    media = {}
    for lay in prs.slide_layouts:
        bg = lay.background._element.find(".//" + A + "blip") if lay.background is not None else None
        for rel in lay.part.rels.values():
            if "image" in rel.reltype:
                media[lay.name] = b64(rel.target_part.blob, rel.target_part.content_type)
    slides_html, notes = [], []
    for si, s in enumerate(prs.slides, 1):
        kind = s.slide_layout.name                       # HERO or BODY
        items = []
        callouts, codetext = [], None
        for sh in s.shapes:
            name = sh.name
            if name.startswith("Slide Number"):
                items.append(f'<div class="num" data-b="fade" style="--d:900">{si}</div>')
                continue
            if sh.shape_type == 19:
                items.append(table(sh))
                continue
            if sh.shape_type == 13:
                img = b64(sh.image.blob, sh.image.content_type)
                items.append(f'<div class="pic" data-b="pic" style="left:{px(sh.left)}px;top:{px(sh.top)}px;width:{px(sh.width)}px;'
                             f'height:{px(sh.height)}px"><img src="{img}" alt="{esc(sh._element.find(".//{*}cNvPr").get("descr") or "")}">'
                             f'<i class="scan"></i></div>')
                continue
            if sh.has_text_frame and sh.text_frame.text.strip():
                if name == "!!title":
                    items.append(text_box(sh, "title" + (" hero-title" if kind == "HERO" else ""), 'data-morph="title"'))
                elif any((r.font.name or "") == "Courier New" for p in sh.text_frame.paragraphs for r in p.runs):
                    codetext = text_box(sh, "codetext", 'data-b="code"')
                    items.append(codetext)
                elif sh.left / EMU > 1100 and sh.top / EMU > 270 and kind == "BODY" and len(sh.text_frame.paragraphs) == 2 \
                        and sh.text_frame.paragraphs[0].runs and sh.text_frame.paragraphs[0].runs[0].font.bold:
                    callouts.append(sh)
                    items.append(text_box(sh, "callout", f'data-b="callout" data-i="{len(callouts) - 1}"'))
                else:
                    items.append(text_box(sh, "txt", 'data-b="rise"'))
                continue
            # shapes: rounded cards, plain frames, rules
            if sh.height == 0 or sh.height / EMU < 2:
                items.append(f'<div class="rule" data-b="rule" style="left:{px(sh.left)}px;top:{px(sh.top)}px;width:{px(sh.width)}px"></div>')
                continue
            fill = "#F5F5F7"
            try:
                if sh.fill.type == 1:
                    fc = sh.fill.fore_color
                    fill = "#" + str(fc.rgb) if fc.type == 1 else THEME.get(str(fc.theme_color).split()[0], fill)
            except Exception:
                pass
            rad = adj_of(sh) / 100000 * min(sh.width, sh.height) / EMU
            morph = ' data-morph="codecard"' if name == "!!codecard" else ""
            items.append(f'<div class="card" data-b="card"{morph} style="left:{px(sh.left)}px;top:{px(sh.top)}px;width:{px(sh.width)}px;'
                         f'height:{px(sh.height)}px;border-radius:{rad:.1f}px;background:{fill}"></div>')
        note = s.notes_slide.notes_text_frame.text.strip() if s.has_notes_slide else ""
        notes.append(note)
        slides_html.append(f'<section class="slide {kind.lower()}" data-n="{si}" data-kind="{kind.lower()}">{"".join(items)}</section>')
    tpl = Path(__file__).with_name("template.html").read_text()
    out = (tpl.replace("{{SLIDES}}", "\n".join(slides_html))
              .replace("{{BG_HERO}}", media.get("HERO", ""))
              .replace("{{BG_BODY}}", media.get("BODY", ""))
              .replace("{{NOTES}}", repr(notes).replace("</", "<\\/")))
    OUT.write_text(out)
    print(f"wrote {OUT} · {len(slides_html)} slides · {len(out) / 1e6:.2f} MB")


if __name__ == "__main__":
    build()
