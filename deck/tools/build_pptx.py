"""Builds deck/Inlet_Deck.pptx — 12 slides, same story and look as Inlet_Deck.html.

Design space is 1920x1080 px (1 px = 6350 EMU = 0.5 pt). Positions come from the HTML deck itself
(measured in the browser), so both files match. One shape named "!!row" is the signature: Morph
carries it from slide to slide (Keynote imports it as Magic Move). The header shapes are named "!!h…"
so they stay put between slides. Every slide builds itself; speaker notes on every slide.

    .venv/bin/python deck/tools/build_pptx.py [live-url]
"""
import math
import os
import re
import shutil
import sys
import zipfile

from lxml import etree
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

HERE = os.path.dirname(os.path.abspath(__file__))
DECK = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from pptx_fx import Builds, set_transition  # noqa: E402

OUT = os.path.join(DECK, "Inlet_Deck.pptx")
LIVE = sys.argv[1] if len(sys.argv) > 1 else "inlet.onrender.com"
PX = 6350
# Manrope, as static instances in deck/Fonts (install them on any computer that opens the .pptx)
FACE = {400: "Manrope", 500: "Manrope Medium", 600: "Manrope SemiBold", 700: "Manrope"}
TTF = {400: "Manrope-Regular.ttf", 500: "Manrope-Medium.ttf", 600: "Manrope-SemiBold.ttf", 700: "Manrope-Bold.ttf"}
ASC, DESC = 1.066, 0.300            # Manrope hhea metrics (em)
T = dict(paper="FFFFFF", ink="101010", ink2="505559", ink3="9A9D9B", ink4="C4C6C8", line="E8E8EB", soft="F4F4F5",
         card="1F2029", card2="2A2B35", cardline="353641", dotc="4E4F55", on="FFFFFF", on2="CDCED3", on3="8C8D94",
         lime="B1FF01", blue="0439C7", tint="EAF0FF", bluelite="4C7DFF")
_fonts = {}


def measure(text, px, weight=600, track=0.0, wsp=0.0):
    key = (weight, px)
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(os.path.join(DECK, "Fonts", TTF[weight]), px)
    return _fonts[key].getlength(text) + track * px * len(text) + wsp * px * text.count(" ")


def rgb(h):
    return RGBColor.from_string(h)


def baseline(css_top, css_lh, px):
    """Where the browser puts the baseline of a line box (CSS line-height model)."""
    return css_top + (css_lh - (ASC + DESC) * px) / 2 + ASC * px


class Deck:
    def __init__(self):
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = Emu(1920 * PX), Emu(1080 * PX)
        self.n = 0

    def slide(self, notes):
        s = self.prs.slides.add_slide(self.prs.slide_layouts[6])
        self.n += 1
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = rgb(T["paper"])
        s.notes_slide.notes_text_frame.text = notes
        if self.n > 1:
            set_transition(s, "morph", 1100)
        sl = Slide(s)
        sl.header(self.n)
        return sl

    def save(self):
        def walk(shapes):
            for sh in shapes:
                yield sh
                if sh.shape_type == 6:
                    yield from walk(sh.shapes)
        for i, slide in enumerate(self.prs.slides, 1):   # only "!!" shapes may travel between slides
            for sh in walk(slide.shapes):
                if not sh.name.startswith("!!"):
                    sh.name = f"s{i:02d} {sh.name}"
        for p in audit_text(self.prs):
            print("CLIP RISK:", p)
        pres = self.prs.part._element                       # Keynote needs the notes master listed
        if pres.find(qn("p:notesMasterIdLst")) is None:
            rid = next(r.rId for r in self.prs.part.rels.values() if r.reltype.endswith("/notesMaster"))
            lst = pres.makeelement(qn("p:notesMasterIdLst"), {})
            nm = lst.makeelement(qn("p:notesMasterId"), {})
            nm.set(qn("r:id"), rid)
            lst.append(nm)
            pres.find(qn("p:sldMasterIdLst")).addnext(lst)
        for lay in list(self.prs.slide_master.slide_layouts):
            if not lay.used_by_slides:
                self.prs.slide_master.slide_layouts.remove(lay)
        self.prs.save(OUT)
        _patch(OUT)


def _plain(shp):
    try:
        shp.shadow.inherit = False
    except AttributeError:
        pass
    st = shp._element.find(qn("p:style"))
    if st is not None:
        shp._element.remove(st)


def shadow(shp, blur=70, dist=30, alpha=20):
    sppr = shp._element.spPr
    eff = etree.SubElement(sppr, qn("a:effectLst"))
    sh = etree.SubElement(eff, qn("a:outerShdw"), blurRad=str(blur * PX), dist=str(dist * PX), dir="5400000", algn="t", rotWithShape="0")
    c = etree.SubElement(sh, qn("a:srgbClr"), val="101010")
    etree.SubElement(c, qn("a:alpha"), val=str(alpha * 1000))


class Slide:
    def __init__(self, s):
        self.s = s
        self.b = Builds(s)

    def rect(self, x, y, w, h, fill=None, radius=0, line=None, lw=1.5, name=None, grad=None):
        shp = self.s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,
                                      Emu(int(x * PX)), Emu(int(y * PX)), Emu(int(w * PX)), Emu(int(h * PX)))
        if radius:
            shp.adjustments[0] = min(0.5, radius / min(w, h))
        if grad:
            shp.fill.gradient(); shp.fill.gradient_angle = 0
            st = shp.fill.gradient_stops
            st[0].color.rgb, st[0].position = rgb(grad[0]), 0
            st[1].color.rgb, st[1].position = rgb(grad[1]), 1.0
        elif fill:
            shp.fill.solid(); shp.fill.fore_color.rgb = rgb(fill)
        else:
            shp.fill.background()
        if line:
            shp.line.color.rgb = rgb(line); shp.line.width = Emu(int(lw * PX))
        else:
            shp.line.fill.background()
        _plain(shp)
        if name:
            shp.name = name
        tf = shp.text_frame
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        return shp

    def oval(self, x, y, d, fill=None, line=None, lw=2, name=None):
        shp = self.s.shapes.add_shape(MSO_SHAPE.OVAL, Emu(int(x * PX)), Emu(int(y * PX)), Emu(int(d * PX)), Emu(int(d * PX)))
        if fill:
            shp.fill.solid(); shp.fill.fore_color.rgb = rgb(fill)
        else:
            shp.fill.background()
        if line:
            shp.line.color.rgb = rgb(line); shp.line.width = Emu(int(lw * PX))
        else:
            shp.line.fill.background()
        _plain(shp)
        if name:
            shp.name = name
        return shp

    def vline(self, x, y1, y2, color, lw=2, dash=False, arrow=False, name=None, x2=None):
        c = self.s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Emu(int(x * PX)), Emu(int(y1 * PX)), Emu(int((x2 if x2 is not None else x) * PX)), Emu(int(y2 * PX)))
        c.line.color.rgb = rgb(color); c.line.width = Emu(int(lw * PX))
        if dash:
            c.line.dash_style = MSO_LINE_DASH_STYLE.DASH
        if arrow:
            ln = c.line._get_or_add_ln()
            etree.SubElement(ln, qn("a:tailEnd"), type="arrow", w="sm", len="sm")
        _plain(c)
        if name:
            c.name = name
        return c

    def runs_into(self, p, runs, px, weight, color, track, wsp):
        for run in runs:
            txt, col = run[0], run[1]
            wt = run[2] if len(run) > 2 else weight
            parts = re.split(r"( +)", txt) if wsp else [txt]
            for part in parts:
                if not part:
                    continue
                r = p.add_run()
                r.text = part
                r.font.size = Pt(px / 2)
                r.font.name = FACE[wt]
                r.font.bold = wt == 700
                r.font.color.rgb = rgb(col or color or T["ink"])
                rpr = r._r.get_or_add_rPr()
                sp = track + (wsp if part.startswith(" ") else 0)
                if sp:
                    rpr.set("spc", str(int(round(sp * px / 2 * 100))))
                for tag in ("a:ea", "a:cs"):
                    rpr.append(rpr.makeelement(qn(tag), {"typeface": FACE[wt]}))

    def text(self, x, y, w, h, paras, px=26, weight=600, color=None, lh=1.0, align="l", anchor="t", name=None, track=0.0, wsp=0.0, exact=None):
        """paras: str or list of paragraphs; a paragraph is str or a list of (text, color[, weight])."""
        if isinstance(paras, str):
            paras = paras.split("\n")
        tb = self.s.shapes.add_textbox(Emu(int(x * PX)), Emu(int(y * PX)), Emu(int(w * PX)), Emu(int(h * PX)))
        if name:
            tb.name = name
        tf = tb.text_frame
        tf.word_wrap = True
        tf.auto_size = None
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
        for i, para in enumerate(paras):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[align]
            p.line_spacing = Pt(exact / 2) if exact else lh
            self.runs_into(p, [(para, None)] if isinstance(para, str) else para, px, weight, color, track, wsp)
        return tb

    def line(self, x, css_top, css_lh, content, px, weight=600, color=None, w=None, align="l", track=0.0, wsp=0.0, name=None):
        """One line of text whose baseline lands exactly where the browser draws it."""
        b = baseline(css_top, css_lh, px)
        w = w or measure(content if isinstance(content, str) else "".join(r[0] for r in content), px, weight, track, wsp) + 24
        bx = x - w if align == "r" else (x - w / 2 if align == "c" else x)
        para = content if isinstance(content, str) else content
        return self.text(bx, b - ASC * px, w, (ASC + DESC) * px, [para], px=px, weight=weight, color=color, align=align, track=track, wsp=wsp, name=name)

    def picture(self, path, x, y, w=None, h=None, name=None):
        pic = self.s.shapes.add_picture(path, Emu(int(x * PX)), Emu(int(y * PX)),
                                        Emu(int(w * PX)) if w else None, Emu(int(h * PX)) if h else None)
        if name:
            pic.name = name
        return pic

    # shared pieces ---------------------------------------------------------
    def header(self, n):
        """Pill with the page number → deck name, the mark on the right. Same names on every slide."""
        pw = measure(f"{n:02d}", 17, 600) + 33
        self.rect(120, 54, pw, 36, radius=18, line=T["ink"], lw=1.5, name="!!h-pill")
        self.text(120, 54, pw, 36, f"{n:02d}", px=17, align="c", anchor="m", name="!!h-num")
        self.vline(120 + pw + 18, 72, 72, T["ink"], lw=1.5, arrow=True, name="!!h-arrow", x2=120 + pw + 18 + 46)
        self.line(120 + pw + 82, 54, 36, "Inlet — CSV to MySQL ETL", 17, 600, T["ink"], wsp=.1, name="!!h-title")
        k = 34 / 32
        for i, (bx, y0, y1) in enumerate([(9, 8, 25), (16, 8, 25), (23, 13, 25)]):
            self.rect(1766 + (bx - 1.8) * k, 55 + (y0 - 1.8) * k, 3.6 * k, (y1 - y0 + 3.6) * k, fill=T["blue"], radius=1.9 * k, name=f"!!h-mark{i}")
        self.oval(1766 + (23 - 2.7) * k, 55 + (6.8 - 2.7) * k, 5.4 * k, fill=T["blue"], name="!!h-mark3")

    def eyebrow(self, label, d=0):
        tx = self.line(120, 150, 17, label.upper(), 17, 600, T["ink3"], track=.12)
        self.b.add(tx, "rise", dur=600)

    def title(self, *lines, px=88, y0=189, lh=89.76, track=-.045, wsp=.07):
        out = []
        for i, l in enumerate(lines):
            t = self.line(120, y0 + i * lh, lh, l, px, 600, T["ink"], track=track, wsp=wsp)
            self.b.add(t, "rise", dur=800, delay=0 if i == 0 else 100, trigger="after" if i == 0 else "with")
            out.append(t)
        return out

    def row(self, x, y, w, h, style="fill", radius=None):
        """The signature shape. Same name on every slide, so Morph moves it."""
        radius = min(w, h) / 2 if radius is None else radius
        if style in ("fill", "lfill"):
            return self.rect(x, y, w, h, fill=T["blue"] if style == "fill" else T["lime"], radius=radius, name="!!row")
        line, lw = {"ring": (T["blue"], 3), "warn": (T["blue"], 3), "bone": (T["ink"], 2), "lring": (T["lime"], 3)}[style]
        return self.rect(x, y, w, h, fill=None, radius=radius, line=line, lw=lw, name="!!row")


KEYNOTE_SLACK = 1.03
WEIGHT_OF = {"Manrope Medium": 500, "Manrope SemiBold": 600}


def audit_text(prs):
    """Flags text that could wrap or spill in PowerPoint or Keynote; single lines get word-wrap off."""
    out = []
    for si, slide in enumerate(prs.slides, 1):
        for sh in slide.shapes:
            if not sh.has_text_frame or not sh.text_frame.text.strip():
                continue
            tf, bw, bh, x = sh.text_frame, sh.width / PX, sh.height / PX, sh.left / PX
            widths, heights = [], []
            for p in tf.paragraphs:
                w, size = 0.0, 0
                for r in p.runs:
                    px = r.font.size.pt * 2
                    size = max(size, px)
                    wt = 700 if r.font.bold else WEIGHT_OF.get(r.font.name, 400)
                    spc = int(r._r.get_or_add_rPr().get("spc", "0")) / 100 * 2   # back to px
                    w += measure(r.text, int(round(px)), wt) + spc * len(r.text)
                widths.append(w)
                heights.append(max(1, math.ceil(w * KEYNOTE_SLACK / bw)) * size * 1.2)
            label = f"slide {si} '{tf.text[:36]}'"
            if all(w <= bw for w in widths):
                tf.word_wrap = False
                if tf.paragraphs[0].alignment in (None, PP_ALIGN.LEFT) and x + max(widths) * KEYNOTE_SLACK > 1920 - 20:
                    out.append(f"{label}: runs off the edge")
            elif sum(heights) > bh * 1.08:
                out.append(f"{label}: needs ~{sum(heights):.0f}px, box is {bh:.0f}px")
    return out


MC_ROOT = (b'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
           b'xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main" '
           b'xmlns:p159="http://schemas.microsoft.com/office/powerpoint/2015/09/main" mc:Ignorable="p14 p159"')


def _patch(path):
    """Theme fonts -> Manrope (no missing-font warnings); declare Morph namespaces on each slide for Keynote."""
    tmp = path + ".tmp"
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for it in zin.infolist():
            data = zin.read(it.filename)
            if it.filename.startswith("ppt/theme/"):
                data = re.sub(rb'(<a:latin typeface=")[^"]*(")', rb"\1Manrope\2", data)
            if re.match(r"ppt/slides/slide\d+\.xml$", it.filename):
                data = re.sub(rb"<mc:AlternateContent xmlns:[^>]*>", b"<mc:AlternateContent>", data)
                data = data.replace(b"<p:sld ", b"<p:sld " + MC_ROOT + b" ", 1)
            zout.writestr(it, data)
    shutil.move(tmp, path)


# small raster pieces (drawn 4× and scaled down, so edges stay smooth) ------------
B = os.path.join(DECK, "_build")


def shot(name, w, h, radius=22):
    """A real screenshot, cropped to the frame's aspect and given rounded corners."""
    out = os.path.join(B, f"{name}_{w}x{h}.png")
    im = Image.open(os.path.join(DECK, "assets", "shots", f"{name}.png")).convert("RGB")
    tw = 1600
    th = round(tw * h / w)
    sc = tw / im.width
    im = im.resize((tw, round(im.height * sc)), Image.LANCZOS).crop((0, 0, tw, th))
    mask = Image.new("L", (tw * 2, th * 2), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, tw * 2 - 1, th * 2 - 1), radius=round(radius * tw / w * 2), fill=255)
    im = im.convert("RGBA"); im.putalpha(mask.resize((tw, th), Image.LANCZOS))
    im.save(out)
    return out


def dots_png(name, spec, width=438):
    """Slide 10: one dot per row of the real file (12 px dots, 6 px gaps, wrapping like the HTML)."""
    col = {"n": (177, 255, 1, 255), "u": (255, 255, 255, 255), "g": (78, 79, 85, 255), "a": (76, 125, 255, 255)}
    seq = [k for part in spec.split() for k in part[0] * int(part[1:])]
    per = (width + 6) // 18
    rows = math.ceil(len(seq) / per)
    S = 4
    im = Image.new("RGBA", (width * S, (rows * 18 - 6) * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, k in enumerate(seq):
        x, y = (i % per) * 18 * S, (i // per) * 18 * S
        if k == "m":
            d.ellipse((x + S, y + S, x + 12 * S - S, y + 12 * S - S), outline=(140, 141, 148, 255), width=2 * S)
        else:
            d.ellipse((x, y, x + 12 * S, y + 12 * S), fill=col[k])
    out = os.path.join(B, f"dots_{name}.png")
    im.resize((width * 2, (rows * 18 - 6) * 2), Image.LANCZOS).save(out)
    return out, rows * 18 - 6


def icon_png(name, draw, size, S=8):
    im = Image.new("RGBA", (size * S, size * S), (0, 0, 0, 0))
    draw(ImageDraw.Draw(im), S)
    out = os.path.join(B, f"icon_{name}.png")
    im.resize((size * 3, size * 3), Image.LANCZOS).save(out)
    return out


def _check(d, S):
    d.ellipse((0, 0, 28 * S, 28 * S), fill=(4, 57, 199, 255))
    pts = [(9.0, 14.7), (12.6, 18.1), (19.4, 10.6)]
    d.line([(x * S, y * S) for x, y in pts], fill=(255, 255, 255, 255), width=int(2.4 * S), joint="curve")


def _undo(d, S):
    c, r = 15 * S, 10 * S
    d.arc((c - r, c - r, c + r, c + r), start=200, end=520 - 120, fill=(255, 255, 255, 255), width=int(2.3 * S))
    d.polygon([(4.2 * S, 7.2 * S), (4.6 * S, 14.4 * S), (11.2 * S, 12.0 * S)], fill=(255, 255, 255, 255))


NOTES = {}


def load_notes():
    """Speaker notes are shared with the HTML deck, so both say exactly the same thing."""
    html = open(os.path.join(DECK, "src", "deck.html"), encoding="utf-8").read()
    for sid, raw in re.findall(r'<section class="slide" id="(s\d+)"[^>]*data-notes="([^"]*)"', html):
        txt = re.sub(r"<b>(.*?)</b>", r"\1:", raw)
        NOTES[sid] = re.sub(r"<[^>]+>", "", txt).replace("&amp;", "&").replace("&#39;", "'")


def mix(a, b, t):
    """Colour a at opacity t over colour b."""
    pa, pb = [int(a[i:i + 2], 16) for i in (0, 2, 4)], [int(b[i:i + 2], 16) for i in (0, 2, 4)]
    return "".join(f"{round(x * t + y * (1 - t)):02X}" for x, y in zip(pa, pb))


# ============================================================================
def build():
    load_notes()
    os.makedirs(B, exist_ok=True)
    D = Deck()

    # 1 · title ---------------------------------------------------------------
    s = D.slide(NOTES["s1"])
    s.eyebrow("BCA (AI & ML) · LPU · 2026")
    for i, (nm, role) in enumerate([("Arpit Singh", "interface · algorithms"), ("Aryan Sharma", "engine · SQL"), ("Amiya Kumar", "reliability · deployment")]):
        t = s.line(1800, 150 + i * 33.25, 33.25, [(nm, T["ink"], 600), ("  " + role, T["ink3"], 500)], 19, align="r", w=520)
        s.b.add(t, "fade", dur=600, trigger="with" if i else "after")
    h1 = s.line(120, 191, 129.36, "Messy files in.", 132, 600, T["ink"], track=-.048, wsp=.09)
    h2 = s.line(120, 320, 129.36, "Clean MySQL out.", 132, 600, T["ink"], track=-.048, wsp=.09)
    sub = s.line(120, 480, 33.8, "CSV to MySQL Automated ETL Pipeline · Python · SQL · MySQL", 26, 500, T["ink2"])
    flow = s.picture(os.path.join(DECK, "assets", "flow_card.png"), 120, 616, 1680, 400)
    s.b.add(h1, "rise", dur=800).add(h2, "rise", dur=800, delay=150, trigger="with").add(sub, "fade", dur=600).add(flow, "rise", dur=900)
    bl = baseline(320, 129.36, 132)
    cw = measure("Clean MySQL out.", 132, 600, -.048, .09)
    s.row(120 + cw + 16, bl - 120, 14, 144, "fill", radius=4)
    s.b.write()

    # 2 · problem -------------------------------------------------------------
    s = D.slide(NOTES["s2"])
    s.eyebrow("The problem")
    s.title("The first import is easy.", "The tenth one is the problem.")
    csv = s.rect(120, 425, 1050, 506, fill=T["soft"], radius=28)
    s.b.add(csv, "zoom", dur=700)
    lines = ["ShopKart Seller Hub — Orders, March 2026", "", "Order ID,Order Date,Customer Name,Mobile No,Amount",
             ['OD-1001,03/04/2026,Ananya Reddy,+91 98765 43210,', '"₹1,23,456.00"'], ["OD-1009,04/03/2026,Kavya Singh,", "9.87654E+09", ',"₹1,798.00"'],
             "OD-1015,05/03/2026,Rohan Verma,98123-45678,₹899.00", "OD-1015,05/03/2026,Rohan Verma,98123-45678,₹899.00", [",,,", "Grand Total", ',"₹1,26,153.00"']]
    LY = [455 + i * 53.36 for i in range(8)]
    base = []
    for i, ln in enumerate(lines):
        txt = ln if isinstance(ln, str) else "".join(ln)
        n = s.line(150, LY[i], 53.36, str(i + 1), 23, 500, T["ink4"])
        t = s.line(192, LY[i], 53.36, txt or " ", 23, 500, T["ink2"], w=960)
        s.b.add(n, "fade", dur=400, trigger="after" if i == 0 else "with").add(t, "fade", dur=400, trigger="with")
        base.append(t)
    issues = ["Report title above the header", "₹ amounts with Indian commas", "Phone number broken by Excel", "03/04 — March or April?",
              "Column renamed this week", "Same order exported twice", "A “Grand Total” row"]
    s.rect(1234, 425, 566, 1, fill=T["line"])
    plain = []
    for i, t in enumerate(issues):
        y = 425 + i * 72.3
        s.rect(1234, y + 72, 566, 1, fill=T["line"])
        pill = s.rect(1234, y + 21, 46, 30, radius=15, line=T["ink4"], lw=1.5)
        pn = s.text(1234, y + 21, 46, 30, f"0{i + 1}", px=14, weight=700, color=T["ink3"], align="c", anchor="m")
        tx = s.line(1298, y + 20, 31.2, t, 26, 600, T["ink4"], track=-.01, w=500)
        s.b.add(pill, "fade", dur=300, trigger="after" if i == 0 else "with").add(pn, "fade", trigger="with").add(tx, "fade", trigger="with")
        plain.append(y)
    # each problem lights up with its spot in the file
    hl_line = {0: 0, 3: 3, 4: 2, 5: 6}
    marks = {1: (3, 1), 2: (4, 1), 6: (7, 1)}
    for i, t in enumerate(issues):
        y = plain[i]
        lit_pill = s.rect(1234, y + 21, 46, 30, fill=T["blue"], radius=15)
        lit_n = s.text(1234, y + 21, 46, 30, f"0{i + 1}", px=14, weight=700, color="FFFFFF", align="c", anchor="m")
        lit_t = s.line(1298, y + 20, 31.2, t, 26, 600, T["ink"], track=-.01, w=500)
        s.b.add(lit_pill, "fade", dur=350, delay=250).add(lit_n, "fade", trigger="with", dur=350).add(lit_t, "fade", trigger="with", dur=350)
        if i in hl_line:
            k = hl_line[i]
            ln = lines[k] if isinstance(lines[k], str) else "".join(lines[k])
            band = s.rect(120, LY[k], 1050, 53.36, fill=mix(T["blue"], T["soft"], .07))
            n = s.line(150, LY[k], 53.36, str(k + 1), 23, 500, T["ink4"])
            tt = s.line(192, LY[k], 53.36, ln, 23, 500, T["blue"], w=960)
            s.b.add(band, "fade", trigger="with", dur=350).add(n, "fade", trigger="with", dur=350).add(tt, "fade", trigger="with", dur=350)
        if i in marks:
            k, idx = marks[i]
            pre, seg = "".join(lines[k][:idx]), lines[k][idx]
            mx = 192 + measure(pre, 23, 500)
            chip = s.rect(mx - 3, LY[k] + 10, measure(seg, 23, 700) + 6, 33, fill=T["tint"], radius=6)
            mt = s.line(mx, LY[k], 53.36, seg, 23, 700, T["blue"])
            s.b.add(chip, "fade", trigger="with", dur=350).add(mt, "fade", trigger="with", dur=350)
    pre = lines[3][0]
    rx = 192 + measure(pre, 23, 500)
    s.row(rx - 7, LY[3] + 5, measure(lines[3][1], 23, 700) + 14, 43, "warn", radius=12)
    s.b.write()

    # 3 · why -----------------------------------------------------------------
    s = D.slide(NOTES["s3"])
    s.eyebrow("Why we chose it")
    s.title("Five titles were datasets.", "One was an engine.")
    titles = [("Python · Pandas · MySQL", "Student Data Management Pipeline"), ("Python · SQL · MySQL", "CSV to MySQL Automated ETL Pipeline"),
              ("Python · Pandas · Excel", "Employee Attendance Data Processing"), ("Python · SQL · Power BI", "E-commerce Sales Data Analysis"),
              ("Python · REST API · MySQL", "Weather Data Collection & Storage"), ("Python · MongoDB · Pandas", "Hospital Patient Data Processing")]
    dim = .35
    for i, (stack, name) in enumerate(titles):
        x, y = [120, 687, 1253][i % 3], [423, 657][i // 3]
        pick = i == 1
        bg = T["card"] if pick else mix(T["soft"], T["paper"], dim)
        c_stack = T["on2"] if pick else mix(T["ink3"], bg, dim)
        c_name = T["on"] if pick else mix(T["ink"], bg, dim)
        c_tag = T["lime"] if pick else mix(T["ink4"], bg, dim)
        box = s.rect(x, y, 547, 214, fill=bg, radius=28 if not pick else 30)
        st = s.line(x + 36, y + 34, 15, stack, 15, 600, c_stack, track=.02)
        words, l1 = name.split(), ""
        while words and measure((l1 + " " + words[0]).strip(), 29, 600, -.02) < 365:
            l1 = (l1 + " " + words.pop(0)).strip()
        nm = s.text(x + 36, baseline(y + 63, 33.35, 29) - ASC * 29, 420, 80, [l1, " ".join(words)], px=29, color=c_name, track=-.02, exact=33.35 * 1.0)
        tag = "ENGINE" if pick else "DATASET"
        tw = measure(tag, 13, 700, .1) + 27
        tg = s.rect(x + 547 - 24 - tw, y + 24, tw, 32, radius=16, line=c_tag, lw=1.5)
        tt = s.text(x + 547 - 24 - tw, y + 24, tw, 32, tag, px=13, weight=700, color=c_tag, align="c", anchor="m", track=.1)
        s.b.add(box, "rise", dur=600, delay=0 if i else 200, trigger="after" if i == 0 else "with") \
             .add(st, "rise", trigger="with", dur=600).add(nm, "rise", trigger="with", dur=600).add(tg, "fade", trigger="with").add(tt, "fade", trigger="with")
        if pick:
            s.row(x - 9, y - 9, 565, 232, "lring", radius=36)
    dom = s.line(120, 923, 52, "The others became our demo data", 24, 600, T["ink2"], track=-.01)
    s.b.add(dom, "fade", dur=600, delay=300)
    for x, w, lab in [(516, 136, "marks.csv"), (666, 184, "attendance.csv"), (864, 140, "orders.csv")]:
        c = s.rect(x, 923, w, 52, radius=26, line=T["ink"], lw=1.5)
        ct = s.text(x, 923, w, 52, lab, px=19, align="c", anchor="m")
        s.b.add(c, "fade", trigger="with").add(ct, "fade", trigger="with")
    s.b.write()

    # 4 · idea ----------------------------------------------------------------
    s = D.slide(NOTES["s4"])
    s.eyebrow("The idea")
    s.title("Teach it once.", "Every file after that loads itself.")
    steps = [("01", "Teach", "Show it one sample. It works out every\ncolumn."), ("02", "Drop", "Upload next week's file, or copy it into a\nfolder."),
             ("03", "Check or undo", "See what changed. One click takes it back.")]
    undo_icon = icon_png("undo", _undo, 30)
    for i, (n, h, p) in enumerate(steps):
        x = [120, 688, 1256][i]
        box = s.rect(x, 423, 544, 520, fill=T["card"], radius=32)
        ring = s.oval(x + 38, 459, 62, line=T["dotc"], lw=1.5)
        num = s.text(x + 38, 459, 62, 62, n, px=22, color=T["on"], align="c", anchor="m")
        hh = s.line(x + 38, 551, 44.1, h, 42, 600, T["on"], track=-.035)
        pp = s.text(x + 38, baseline(605, 30.8, 22) - ASC * 22, 470, 70, p.split("\n"), px=22, weight=500, color=T["on2"], exact=30.8)
        vz = s.rect(x + 38, 727, 468, 180, fill=T["card2"], radius=22)
        s.b.add(box, "rise", dur=600, delay=0 if i else 150, trigger="after").add(ring, "fade", trigger="with").add(num, "fade", trigger="with") \
             .add(hh, "rise", trigger="with").add(pp, "rise", trigger="with").add(vz, "fade", trigger="with")
        cxv = x + 38 + 234
        if i == 0:
            for j, (a, b2) in enumerate([("Order Date", "date"), ("Mobile No", "phone"), ("Amount", "₹ number")]):
                y = 753.5 + j * 45
                chip = s.rect(x + 85, y, 374, 37, fill=T["card"], radius=10)
                ca = s.line(x + 99, y + 10, 17, a, 17, 600, T["on"])
                cb = s.line(x + 85 + 374 - 14, y + 10, 17, b2, 14, 700, T["lime"], align="r", track=.02)
                s.b.add(chip, "rise", dur=400).add(ca, "rise", trigger="with", dur=400).add(cb, "rise", trigger="with", dur=400)
        elif i == 1:
            tab = s.rect(cxv - 75 + 14, 765, 60, 18, fill=T["card"], radius=8, line=T["dotc"], lw=1.5)
            fold = s.rect(cxv - 75, 780, 150, 104, fill=T["card"], radius=14, line=T["dotc"], lw=1.5)
            f2 = s.rect(cxv - 26, 760, 52, 62, fill=T["card2"], radius=9, line=T["lime"], lw=1.5)
            ft = s.text(cxv - 26, 760, 52, 62, "csv", px=13, weight=700, color=T["lime"], align="c", anchor="m")
            s.b.add(tab, "fade", dur=400).add(fold, "fade", trigger="with", dur=400).add(f2, "rise", dur=700).add(ft, "rise", trigger="with", dur=700)
        else:
            gx = cxv - 82
            ar = s.oval(gx, 785, 64, line=T["dotc"], lw=1.5)
            ic = s.picture(undo_icon, gx + 17, 802, 30, 30)
            nm = s.line(gx + 64 + 26, 785, 64, "58", 64, 600, T["lime"], track=-.04)
            s.b.add(ar, "zoom", dur=500).add(ic, "zoom", trigger="with", dur=500).add(nm, "fade", dur=500)
    s.row(150, 451, 78, 78, "lring")
    s.b.write()

    # 5 · architecture --------------------------------------------------------
    s = D.slide(NOTES["s5"])
    s.eyebrow("Architecture")
    s.title("One Python process.", "Two MySQL databases.")
    arch = s.picture(os.path.join(DECK, "assets", "architecture_light.png"), 100, 400, 1720, 620)
    s.b.add(arch, "wipe", dur=1200, direction="l")
    s.row(1040, 420, 340, 240, "bone", radius=34)
    s.b.write()

    # 6 · seven stages --------------------------------------------------------
    s = D.slide(NOTES["s6"])
    s.eyebrow("How a file flows")
    s.title("Seven stages.", "Every file, every time.")
    stages = [("E", "Extract", "real header, no titles or\ntotals"), ("M", "Match", "renamed columns still fit"), ("T", "Transform", "₹, dates, phones\ncleaned"),
              ("V", "Validate", "bad rows set aside, with\nwhy"), ("S", "Stage", "temporary table, 1,000 a\nbatch"), ("M", "Merge", "one transaction, all or\nnothing"),
              ("R", "Record", "counts, fingerprint, the\nSQL")]
    tr = s.rect(180, 529, 1560, 2, fill=T["line"])
    fl = s.rect(180, 529, 1560, 2, fill=T["blue"])
    s.b.add(tr, "fade", dur=300).add(fl, "wipe", dur=2400, direction="l")
    for i, (n, t, d) in enumerate(stages):
        cx = 240 + i * 240
        c = s.oval(cx - 60, 469, 120, fill=T["blue"])
        tn = s.text(cx - 60, 469, 120, 120, n, px=44, color="FFFFFF", align="c", anchor="m", track=-.03)
        tt = s.line(cx, 605, 29.7, t, 27, 600, T["ink"], align="c", track=-.02, w=260)
        td = s.text(cx - 115, baseline(650, 24.3, 18) - ASC * 18, 230, 52, d.split("\n"), px=18, weight=500, color=T["ink2"], align="c", exact=24.3)
        s.b.add(c, "zoom", dur=400, delay=0 if i else 150, trigger="with" if i else "after").add(tn, "zoom", trigger="with", dur=400) \
             .add(tt, "fade", trigger="with").add(td, "fade", trigger="with")
    for j, (a, b2) in enumerate([("₹1,23,456.50", "123456.50"), ("03/04/2026", "2026-04-03")]):
        x = [120, 972][j]
        box = s.rect(x, 843, 828, 120, fill=T["card"], radius=32)
        fa = s.line(x + 40, 885, 36, a, 36, 600, T["on3"], track=-.02)
        aw, bw = measure(a, 36, 600, -.02), measure(b2, 36, 600, -.02)
        ln = s.rect(x + 40 + aw + 24, 902, 828 - 80 - aw - bw - 48, 2, grad=(T["dotc"], T["lime"]))
        to = s.line(x + 828 - 40, 885, 36, b2, 36, 600, T["lime"], align="r", track=-.02)
        s.b.add(box, "rise", dur=500).add(fa, "rise", trigger="with", dur=500).add(ln, "wipe", dur=900, direction="l").add(to, "fade", dur=500)
    s.row(660, 725, 120, 10, "fill")
    s.b.write()

    # 7 · algorithms ----------------------------------------------------------
    s = D.slide(NOTES["s7"])
    s.eyebrow("The algorithms")
    s.title("Rules, not guesswork.")
    for i, (h, lead) in enumerate([("Type detection", "Pick the most specific type that fits ≥ 80% of values."),
                                   ("Column matching", "Renamed columns still find their place.")]):
        x = [120, 972][i]
        box = s.rect(x, 329, 828, 610, fill=T["card"], radius=32)
        hh = s.line(x + 46, 373, 44, h, 40, 600, T["on"], track=-.035)
        ll = s.line(x + 46, 425, 29.4, lead, 21, 500, T["on2"])
        s.b.add(box, "rise", dur=600, delay=0 if i == 0 else 150, trigger="after" if i == 0 else "with").add(hh, "rise", trigger="with").add(ll, "rise", trigger="with")
    bars = [("Order Date", 1.0, "date 100%"), ("Mobile No", 0.98, "phone 98%"), ("Amount", 1.0, "₹ decimal"), ("Qty", 1.0, "integer"), ("Emp Code", 1.0, "text · 00123")]
    for j, (name, w, lab) in enumerate(bars):
        y = 484 + j * 51
        n = s.line(166, y, 21, name, 21, 600, T["on"])
        tk = s.rect(364, y + 4, 360, 14, fill=T["card2"], radius=7)
        fl = s.rect(364, y + 4, 360 * w, 14, fill=T["lime"] if j < 4 else T["on3"], radius=7)
        lb = s.line(902, y, 21, lab, 18, 600, T["on2"], align="r")
        s.b.add(n, "fade", dur=300).add(tk, "fade", trigger="with").add(fl, "wipe", trigger="with", dur=900, direction="l").add(lb, "fade", trigger="with")
    note = s.line(166, 739, 27.6, "Codes with leading zeros stay text. Ambiguous 03/04 is read day-first, and flagged.", 19, 500, T["on3"], w=760)
    s.b.add(note, "fade", dur=500)
    for j, (r, sc) in enumerate([("Exact name", "100%"), ("Remembered alias", "100%"), ("Synonym · mobile = phone", "95%"), ("Similar spelling · difflib", "ratio")]):
        y = 484 + j * 81
        box = s.rect(1018, y, 736, 67, radius=14, line=T["cardline"], lw=1.5)
        t1 = s.line(1042, y + 22.5, 22, r, 22, 600, T["on"])
        t2 = s.line(1754 - 24, y + 23.5, 20, sc, 20, 700, T["lime"], align="r")
        s.b.add(box, "rise", dur=400).add(t1, "rise", trigger="with", dur=400).add(t2, "rise", trigger="with", dur=400)
    c1 = s.rect(1018, 824, 117, 56, fill=T["card2"], radius=14)
    c1t = s.text(1018, 824, 117, 56, "Phone", px=24, color=T["on"], align="c", anchor="m")
    wire = s.rect(1135, 851, 110, 2, fill=T["lime"])
    c2 = s.rect(1245, 824, 166, 56, fill=T["card2"], radius=14, line=T["lime"], lw=1.5)
    c2t = s.text(1245, 824, 166, 56, "mobile_no", px=24, color=T["lime"], align="c", anchor="m")
    sv = s.text(1434, baseline(828, 24.3, 18) - ASC * 18, 300, 52, ["saved as an alias", "→ rules v2"], px=18, weight=500, color=T["on3"], exact=24.3)
    s.b.add(c1, "fade", dur=400).add(c1t, "fade", trigger="with").add(wire, "wipe", dur=700, direction="l").add(c2, "fade", dur=400).add(c2t, "fade", trigger="with").add(sv, "fade", dur=400)
    s.row(1006, 812, 417, 80, "lring", radius=24)
    s.b.write()

    # 8 · reliability ---------------------------------------------------------
    s = D.slide(NOTES["s8"])
    s.eyebrow("Reliability")
    s.title("Never twice.", "Always reversible.")
    for x, w, h, dark in [(120, 490, "Fingerprints", False), (634, 653, "One transaction", False), (1310, 490, "Proof", True)]:
        box = s.rect(x, 419, w, 560, fill=T["card"] if dark else T["soft"], radius=32 if dark else 28)
        hh = s.line(x + 36, 455, 37.4, h, 34, 600, T["on"] if dark else T["ink"], track=-.03)
        s.b.add(box, "rise", dur=600, delay=0 if x == 120 else 150, trigger="after" if x == 120 else "with").add(hh, "rise", trigger="with")
    r1 = s.rect(156, 562, 418, 55, fill=T["paper"], radius=14, line=T["line"], lw=1.5)
    r1t = s.line(176, 562, 55, "OD-1046 · Shipped", 20, 600, T["ink"])
    fp = s.text(156, baseline(670, 31, 20) - ASC * 20, 418, 66, ["_row_key = sha256(key)", "UNIQUE index → one row"], px=20, weight=700, color=T["blue"], exact=31)
    sm = s.text(156, baseline(754, 29, 20) - ASC * 20, 418, 76, ["A changed row gets a new _row_hash, so it's", "updated, never duplicated."], px=20, weight=500, color=T["ink2"], exact=29)
    s.b.add(r1, "zoom", dur=500).add(r1t, "zoom", trigger="with", dur=500).add(fp, "fade", dur=500).add(sm, "fade", trigger="with")
    sql = ["CREATE TEMPORARY TABLE staging", "INSERT rows · 1,000 per batch", "copy old versions → __history", "UPDATE … JOIN where changed",
           "INSERT … SELECT where new", "COMMIT"]
    for j, q in enumerate(sql):
        y = 516 + j * 66.6
        box = s.rect(670, y, 581, 57, fill=T["paper"], radius=14, line=T["line"], lw=1.5)
        tx = s.line(688, y + 15.5, 25.65, [(f"{j + 1}", T["ink3"], 700)], 19, 700)
        tq = s.line(734, y + 15.5, 25.65, q, 19, 600, T["ink"])
        s.b.add(box, "rise", dur=350).add(tx, "rise", trigger="with", dur=350).add(tq, "rise", trigger="with", dur=350)
    for j, (k, v) in enumerate([("Week 1 loaded again", "0 new · 58 same"), ("Undo week 3", "−25 rows"), ("Old values restored", "6 orders")]):
        y = 516 + j * 135.5
        ln = s.rect(1346, y, 418, 1.5, fill=T["cardline"])
        kt = s.line(1346, y + 24, 23.4, k, 18, 600, T["on2"])
        vt = s.line(1346, y + 57.4, 52.5, v, 50, 600, T["lime"], track=-.04)
        s.b.add(ln, "wipe", dur=450, direction="l").add(kt, "rise", trigger="with", dur=450).add(vt, "rise", trigger="with", dur=450)
    s.row(663, 842, 595, 71, "ring", radius=20)
    s.b.write()

    # 9 · interface -----------------------------------------------------------
    s = D.slide(NOTES["s9"])
    s.eyebrow("Interface")
    s.title("Built to explain itself.")
    pa = s.picture(shot("hero", 661, 413), 119, 358, 661, 413); shadow(pa)
    pc = s.picture(shot("check_week2", 601, 375), 1199, 388, 601, 375); shadow(pc)
    pb = s.picture(shot("workbench", 760, 475), 640, 319, 760, 475); shadow(pb, blur=80, dist=36, alpha=24)
    s.b.add(pa, "fade", dur=700).add(pc, "fade", trigger="with", dur=700).add(pb, "zoom", dur=800)
    for (x, y, lab, right) in [(119 + 18, 358 + 413 - 16 - 37, "3D pipeline · drag it", False), (640 + 18, 319 + 475 - 16 - 37, "Live engine · turn the dial", False),
                               (1199 + 601 - 18, 388 + 375 - 16 - 37, "Column-matching wires", True)]:
        w = measure(lab, 15, 700) + 32
        x = x - w if right else x
        pill = s.rect(x, y, w, 37, fill="FFFFFF", radius=18.5); shadow(pill, blur=18, dist=6, alpha=25)
        pt = s.text(x, y, w, 37, lab, px=15, weight=700, align="c", anchor="m")
        s.b.add(pill, "fade", dur=400).add(pt, "fade", trigger="with")
    for j, col in enumerate(["101010", "1D1A18", "EEEEEE", "A0CA92", "EE6018"]):
        sw = s.rect(120 + j * 50, 872, 38, 38, fill=col, radius=12, line="E2E2E4", lw=1)
        s.b.add(sw, "fade", dur=300, trigger="after" if j == 0 else "with")
    swt = s.line(370, 872, 38, "One token file · both surfaces · WCAG AA", 16, 600, T["ink2"])
    s.b.add(swt, "fade", trigger="with")
    s.row(628, 307, 784, 499, "ring", radius=32)
    s.b.write()

    # 10 · results ------------------------------------------------------------
    s = D.slide(NOTES["s10"])
    s.eyebrow("Real output")
    s.title("Real files. Real numbers.")
    stats = [((120, 325), "Week 1", "upload · 61 rows", "58", [("2", 1), (" set aside · ", 0), ("1", 1), (" merged", 0)], "n58 a2 m1"),
             ((638, 325), "Week 1 again", "same file", "0", [("58", 1), (" unchanged · nothing doubled", 0)], "g58 a2 m1"),
             ((120, 615), "Week 2", "inbox · renamed columns", "50", [("6", 1), (" updated · ", 0), ("9", 1), (" unchanged", 0)], "n50 u6 g9"),
             ((638, 615), "Week 3", "Windows-1252 · “;”", "25", [("5", 1), (" set aside, each with a reason", 0)], "n25 a5")]
    for j, ((x, y), w, sub2, big, more, spec) in enumerate(stats):
        box = s.rect(x, y, 498, 270, fill=T["card"], radius=32)
        wl = s.line(x + 30, y + 26, 22.1, w, 17, 600, T["on2"])
        wr = s.line(x + 468, y + 26, 22.1, sub2, 17, 600, T["on3"], align="r")
        bn = s.line(x + 30, y + 62, 72.2, big, 76, 600, T["lime"], track=-.05)
        bw = measure(big, 76, 600, -.05)
        nw = s.line(x + 30 + bw + 14, y + 62 + 72.2 - 22 - 12, 22, "new", 22, 600, T["on"])
        nw.top = Emu(int((baseline(y + 62, 72.2, 76) - ASC * 22) * PX))
        mr = s.line(x + 30, y + 144, 23.4, [(t, T["on"] if b else T["on2"], 700 if b else 500) for t, b in more], 18, 500, T["on2"], w=440)
        png, dh = dots_png(f"w{j}", spec)
        dt = s.picture(png, x + 30, y + 270 - 28 - dh, 438, dh)
        s.b.add(box, "rise", dur=500, delay=0 if j else 200, trigger="after" if j == 0 else "with").add(wl, "rise", trigger="with", dur=500) \
             .add(wr, "rise", trigger="with", dur=500).add(bn, "rise", trigger="with", dur=500).add(nw, "rise", trigger="with", dur=500) \
             .add(mr, "rise", trigger="with", dur=500)
        s.b.add(dt, "wipe", dur=900, direction="l", trigger="with", delay=300)
    pic = s.picture(shot("run_week3", 640, 400), 1160, 325, 640, 400); shadow(pic, blur=60, dist=30, alpha=18)
    s.b.add(pic, "zoom", dur=700)
    kx = 1160
    for lab, fill, ring in [("new", T["lime"], None), ("updated", "FFFFFF", T["ink"]), ("unchanged", T["dotc"], None), ("set aside", T["bluelite"], None), ("merged repeat", None, T["on3"])]:
        d = s.oval(kx, 750, 12, fill=fill, line=ring, lw=2 if ring else 0)
        tl = s.line(kx + 20, 743 + 0, 16, lab, 16, 600, T["ink2"])
        s.b.add(d, "fade", dur=300).add(tl, "fade", trigger="with", dur=300)
        kx += 20 + measure(lab, 16, 600) + 22
    k2 = s.line(1160, 769, 16, "One dot = one row of the file", 16, 600, T["ink3"])
    s.b.add(k2, "fade", trigger="with")
    s.row(136, 749, 466, 43, "lring", radius=21.5)
    s.b.write()

    # 11 · production ---------------------------------------------------------
    s = D.slide(NOTES["s11"])
    s.eyebrow("Production")
    s.title("Tested. Deployed. Live.")
    term = s.rect(120, 329, 828, 409, fill=T["card"], radius=32)
    s.b.add(term, "rise", dur=600)
    for j in range(3):
        s.oval(144 + j * 22, 350, 13, fill=T["dotc"])
    s.rect(120, 383, 828, 1.5, fill=T["cardline"])
    tl = [("$ pytest -q", T["on2"]), (".........  100%", T["on2"]), ("9 passed in 1.15s", T["lime"]), ("", None), ("$ SET GLOBAL sql_require_primary_key=ON", T["on2"]),
          ("9 passed — Aiven rule on", T["lime"]), ("", None), ("$ curl /healthz", T["on2"]), ('{"status":"ok","database":true}', T["lime"])]
    for j, (t, c) in enumerate(tl):
        if not t:
            continue
        ln = s.line(150, 405 + j * 34, 34, t, 20, 600, c)
        s.b.add(ln, "fade", dur=250, delay=120)
    ck = icon_png("check", _check, 28)
    for j, lab in enumerate(["TLS to MySQL", "Security headers", "Rate-limited demo", "Health check", "404 / 500 pages", "Versioned assets"]):
        x, y = [120, 539][j % 2], 755 + (j // 2) * 66
        box = s.rect(x, y, 409, 56, fill=T["soft"], radius=16)
        ic = s.picture(ck, x + 16, y + 14, 28, 28)
        tx = s.line(x + 58, y + 15.5, 25, lab, 20, 600, T["ink"])
        s.b.add(box, "fade", dur=250, trigger="after" if j == 0 else "with").add(ic, "fade", trigger="with", dur=250).add(tx, "fade", trigger="with", dur=250)
    dep = s.rect(972, 329, 828, 615, fill=T["soft"], radius=28)
    s.b.add(dep, "rise", dur=600)
    for j, (ic, a, b2) in enumerate([("GH", "GitHub", "github.com/noirops/inlet"), ("R", "Render · web app", "uvicorn · /healthz"), ("A", "Aiven · MySQL 8", "TLS · primary keys everywhere")]):
        y = 365 + j * 132.5
        box = s.rect(1008, y, 756, 102, fill=T["paper"], radius=20)
        icb = s.rect(1034, y + 25, 52, 52, fill=T["card"], radius=14)
        ict = s.text(1034, y + 25, 52, 52, ic, px=17, weight=700, color="FFFFFF", align="c", anchor="m")
        top = y + 21.8
        ta = s.line(1106, top, 28.6, a, 26, 600, T["ink"], track=-.02)
        tb = s.line(1106, top + 34.6, 23.8, b2, 17, 500, T["ink2"])
        s.b.add(box, "rise", dur=450).add(icb, "rise", trigger="with", dur=450).add(ict, "rise", trigger="with", dur=450) \
             .add(ta, "rise", trigger="with", dur=450).add(tb, "rise", trigger="with", dur=450)
        if j < 2:
            s.vline(1061, y + 102, y + 132.5, T["ink3"], lw=2, dash=True)
    lw = measure(LIVE, 23, 600) + 24 + 10 + 12 + 24
    live = s.rect(1008, 756, lw, 57, fill=T["ink"], radius=28.5)
    lt = s.line(1054, 756, 57, LIVE, 23, 600, "FFFFFF")
    s.b.add(live, "zoom", dur=500).add(lt, "zoom", trigger="with", dur=500)
    s.row(1029, 776, 16, 16, "lfill")
    s.b.write()

    # 12 · thanks -------------------------------------------------------------
    s = D.slide(NOTES["s12"])
    s.eyebrow("Arpit Singh · Aryan Sharma · Amiya Kumar")
    ty = s.line(120, 306, 300.5, "Thank you", 220, 600, T["ink"], track=-.06, wsp=.07)
    q = s.line(120, 589, 52.8, "Questions?", 44, 600, T["ink3"], track=-.03)
    s.b.add(ty, "rise", dur=900).add(q, "fade", dur=600)
    nx = s.line(1200, 330, 17, "WHAT'S NEXT", 17, 600, T["ink3"], track=.12)
    s.b.add(nx, "fade", dur=400)
    for j, t in enumerate(["Excel & Google Sheets as sources", "AI matching, trained on confirmed aliases", "Ask your data in plain English"]):
        y = 365 + j * 75
        ln = s.rect(1200, y, 600, 1, fill=T["line"])
        en = s.line(1200, y + 20, 33.8, f"0{j + 1}", 26, 600, T["ink3"], track=-.015)
        tx = s.line(1200 + measure(f"0{j + 1}", 26, 600, -.015) + 18, y + 20, 33.8, t, 26, 600, T["ink"], track=-.015)
        s.b.add(ln, "wipe", dur=500, direction="l").add(en, "fade", trigger="with").add(tx, "fade", trigger="with")
    for x, w, lab in [(120, 288, LIVE), (422, 283, "github.com/noirops/inlet")]:
        w = measure(lab, 20, 600) + 43
        p = s.rect(x, 949, w, 51, radius=25.5, line=T["ink"], lw=1.5)
        pt = s.text(x, 949, w, 51, lab, px=20, align="c", anchor="m")
        s.b.add(p, "fade", dur=400).add(pt, "fade", trigger="with")
    tw = measure("Thank you", 220, 600, -.06, .07)
    s.row(120 + tw + 12, 306 + 300.5 - 62, 42, 42, "fill")
    s.b.write()

    D.save()
    print("wrote", OUT)


if __name__ == "__main__":
    build()
