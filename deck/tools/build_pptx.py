"""Builds deck/Inlet_Deck.pptx — 12 slides, same story and look as Inlet_Deck.html.

Design space is 1920x1080 px (1 px = 6350 EMU = 0.5 pt). One green shape named "!!row"
is the signature: Morph carries it from slide to slide (Keynote imports it as Magic Move).
Every slide builds itself (Fade / Float In / Wipe / Zoom); speaker notes on every slide.

    .venv/bin/python deck/tools/build_pptx.py [live-url]
"""
import math
import os
import re
import shutil
import sys
import zipfile

from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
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
FACE = {400: "Geist", 500: "Geist Medium", 600: "Geist SemiBold", "mono": "Geist Mono"}
TTF = {400: "Geist-Regular.ttf", 500: "Geist-Medium.ttf", 600: "Geist-SemiBold.ttf", "mono": "GeistMono-Regular.ttf"}
T = dict(bg="101010", recess="161514", lift="1D1A18", hover="252220", line="2A2826", line2="3D3A39",
         ink="EEEEEE", ink2="B8B3B0", ink3="8A8380", faint="5E5956", green="A0CA92", orange="EE6018", orange_ink="FF8A52")
_fonts = {}


def measure(text, px, weight=400):
    key = (weight, px)
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(os.path.join(DECK, "Fonts", TTF[weight]), px)
    return _fonts[key].getlength(text)


def rgb(h):
    return RGBColor.from_string(h)


class Deck:
    def __init__(self):
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = Emu(1920 * PX), Emu(1080 * PX)
        self.n = 0

    def slide(self, notes):
        s = self.prs.slides.add_slide(self.prs.slide_layouts[6])
        self.n += 1
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = rgb(T["bg"])
        s.notes_slide.notes_text_frame.text = notes
        if self.n > 1:
            set_transition(s, "morph", 1100)
        return Slide(s)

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


class Slide:
    def __init__(self, s):
        self.s = s
        self.b = Builds(s)

    def rect(self, x, y, w, h, fill=None, radius=0, line=None, lw=1.5, name=None):
        shp = self.s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,
                                      Emu(int(x * PX)), Emu(int(y * PX)), Emu(int(w * PX)), Emu(int(h * PX)))
        if radius:
            shp.adjustments[0] = min(0.5, radius / min(w, h))
        if fill:
            shp.fill.solid(); shp.fill.fore_color.rgb = rgb(fill)
        else:
            shp.fill.background()
        if line:
            shp.line.color.rgb = rgb(line); shp.line.width = Emu(int(lw * PX))
        else:
            shp.line.fill.background()
        shp.shadow.inherit = False
        st = shp._element.find(qn("p:style"))
        if st is not None:
            shp._element.remove(st)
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
        shp.shadow.inherit = False
        st = shp._element.find(qn("p:style"))
        if st is not None:
            shp._element.remove(st)
        if name:
            shp.name = name
        return shp

    def text(self, x, y, w, h, paras, px=26, weight=400, color=None, lh=1.15, align="l", anchor="t", name=None):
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
            p.line_spacing = lh
            for run in ([(para, None)] if isinstance(para, str) else para):
                txt, col = run[0], run[1]
                wt = run[2] if len(run) > 2 else weight
                r = p.add_run()
                r.text = txt
                r.font.size = Pt(px / 2)
                r.font.name = FACE[wt]
                r.font.color.rgb = rgb(col or color or T["ink"])
                rpr = r._r.get_or_add_rPr()
                for tag in ("a:ea", "a:cs"):
                    rpr.append(rpr.makeelement(qn(tag), {"typeface": FACE[wt]}))
        return tb

    def picture(self, path, x, y, w=None, h=None, name=None):
        pic = self.s.shapes.add_picture(path, Emu(int(x * PX)), Emu(int(y * PX)),
                                        Emu(int(w * PX)) if w else None, Emu(int(h * PX)) if h else None)
        if name:
            pic.name = name
        return pic

    # shared pieces ---------------------------------------------------------
    def eyebrow(self, label, dot="green", d=0):
        dt = self.oval(120, 103, 10, fill=T[dot] if dot in T else T["ink"])
        tx = self.text(144, 96, 900, 26, label.upper(), px=20, weight="mono", color=T["ink3"])
        self.b.add(dt, "fade", dur=500).add(tx, "fade", trigger="with", dur=500)

    def title(self, l1, l2=None, y=150, px=92):
        a = self.text(120, y, 1680, px * 1.25, l1, px=px, lh=1.0)
        self.b.add(a, "rise", dur=800)
        if l2:
            b = self.text(120, y + px * 1.04, 1680, px * 1.25, l2, px=px, color=T["ink3"], lh=1.0)
            self.b.add(b, "rise", dur=800, delay=120)
        return a

    def card(self, x, y, w, h, radius=16):
        return self.rect(x, y, w, h, fill=T["recess"], radius=radius, line=T["line"])

    def row(self, x, y, w, h, style="fill", radius=None):
        """The signature shape. Same name on every slide, so Morph moves it."""
        radius = min(w, h) / 2 if radius is None else radius
        if style == "fill":
            return self.rect(x, y, w, h, fill=T["green"], radius=radius, name="!!row")
        line = {"ring": T["green"], "warn": T["orange"], "bone": T["ink"]}[style]
        return self.rect(x, y, w, h, fill=None, radius=radius, line=line, lw=3, name="!!row")


KEYNOTE_SLACK = 1.03
WEIGHT_OF = {v: k for k, v in FACE.items()}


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
                    w += measure(r.text, int(round(px)), WEIGHT_OF.get(r.font.name, 400))
                widths.append(w)
                heights.append(max(1, math.ceil(w * KEYNOTE_SLACK / bw)) * size * max(p.line_spacing or 1.0, 1.2))
            label = f"slide {si} '{tf.text[:36]}'"
            if all(w <= bw for w in widths):
                tf.word_wrap = False
                if tf.paragraphs[0].alignment in (None, PP_ALIGN.LEFT) and x + max(widths) * KEYNOTE_SLACK > 1920 - 20:
                    out.append(f"{label}: runs off the edge")
            elif sum(heights) > bh * 1.05:
                out.append(f"{label}: needs ~{sum(heights):.0f}px, box is {bh:.0f}px")
    return out


MC_ROOT = (b'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
           b'xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main" '
           b'xmlns:p159="http://schemas.microsoft.com/office/powerpoint/2015/09/main" mc:Ignorable="p14 p159"')


def _patch(path):
    """Theme fonts -> Geist (no missing-font warnings); declare Morph namespaces on each slide for Keynote."""
    tmp = path + ".tmp"
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for it in zin.infolist():
            data = zin.read(it.filename)
            if it.filename.startswith("ppt/theme/"):
                data = re.sub(rb'(<a:latin typeface=")[^"]*(")', rb"\1Geist\2", data)
            if re.match(r"ppt/slides/slide\d+\.xml$", it.filename):
                data = re.sub(rb"<mc:AlternateContent xmlns:[^>]*>", b"<mc:AlternateContent>", data)
                data = data.replace(b"<p:sld ", b"<p:sld " + MC_ROOT + b" ", 1)
            zout.writestr(it, data)
    shutil.move(tmp, path)


def shot_jpg(name, width=1600):
    out = os.path.join(DECK, "_build", f"{name}_pptx.jpg")
    Image.open(os.path.join(DECK, "assets", "shots", f"{name}.png")).convert("RGB").resize(
        (width, int(width * 1800 / 2880)), Image.LANCZOS).save(out, quality=86)
    return out


def rounded_pic(src, dst, radius=28):
    im = Image.open(src).convert("RGBA")
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.width - 1, im.height - 1), radius=radius, fill=255)
    im.putalpha(mask)
    im.save(dst)
    return dst


NOTES = {}


def load_notes():
    """Speaker notes are shared with the HTML deck, so both say exactly the same thing."""
    html = open(os.path.join(DECK, "src", "deck.html"), encoding="utf-8").read()
    for sid, raw in re.findall(r'<section class="slide" id="(s\d+)"[^>]*data-notes="([^"]*)"', html):
        txt = re.sub(r"<b>(.*?)</b>", r"\1:", raw)
        NOTES[sid] = re.sub(r"<[^>]+>", "", txt).replace("&amp;", "&").replace("&#39;", "'")


# ============================================================================
def build():
    load_notes()
    os.makedirs(os.path.join(DECK, "_build"), exist_ok=True)
    D = Deck()

    # 1 · title ---------------------------------------------------------------
    s = D.slide(NOTES["s1"])
    flow = s.picture(os.path.join(DECK, "assets", "flow_3d.png"), 0, 610, 1920, 470)
    logo = s.rect(120, 96, 44, 44, fill=T["ink"], radius=10)
    for bx in (134, 141, 148):
        s.rect(bx, 107, 3.2, 22 if bx < 148 else 16, fill=T["bg"], radius=1.6).top = Emu(int((107 if bx < 148 else 113) * PX))
    dot = s.oval(146, 101, 7, fill=T["orange"])
    word = s.text(180, 99, 300, 40, "Inlet", px=30, weight=500)
    team = s.text(1200, 100, 600, 100, [[("Arpit Singh  ", T["ink2"]), ("interface · algorithms", T["faint"], "mono")],
                                        [("Shubh Srivastava  ", T["ink2"]), ("engine · deployment", T["faint"], "mono")],
                                        [("BCA (AI & ML) · LPU · 2026", T["faint"], "mono")]], px=20, align="r", lh=1.5)
    h1 = s.text(120, 230, 1680, 170, "Messy files in.", px=150, lh=1.0)
    h2 = s.text(120, 377, 1680, 170, "Clean MySQL out.", px=150, color=T["ink3"], lh=1.0)
    sub = s.text(120, 560, 1600, 40, "CSV to MySQL Automated ETL Pipeline · Python · SQL · MySQL", px=30, color=T["ink2"])
    cw = measure("Clean MySQL out.", 150)
    s.row(120 + cw + 16, 377 + 26, 12, 130, "fill", radius=6)
    s.b.add(flow, "fade", dur=1200).add(logo, "fade", trigger="with").add(word, "fade", trigger="with").add(dot, "fade", trigger="with")
    s.b.add(h1, "rise", dur=800).add(h2, "rise", dur=800, delay=150).add(sub, "fade", dur=600).add(team, "fade", dur=700)
    s.b.write()

    # 2 · problem -------------------------------------------------------------
    s = D.slide(NOTES["s2"])
    s.eyebrow("The problem", "orange")
    s.title("The first import is easy.", "The tenth one is the problem.")
    c = s.card(120, 400, 1000, 440)
    s.b.add(c, "zoom", dur=700)
    lines = [("ShopKart Seller Hub — Orders, March 2026", "junk"), ("", None), ("Order ID,Order Date,Customer Name,Mobile No,Amount", "junk"),
             ("OD-1001,03/04/2026,Ananya Reddy,+91 98765 43210,", "rupee"), ("OD-1009,04/03/2026,Kavya Singh,", "sci"),
             ("OD-1015,05/03/2026,Rohan Verma,98123-45678,₹899.00", None), ("OD-1015,05/03/2026,Rohan Verma,98123-45678,₹899.00", "junk"),
             (",,,", "total")]
    paras = []
    for i, (ln, kind) in enumerate(lines, 1):
        runs = [(f"{i}  ", T["faint"], "mono")]
        if kind == "rupee":
            runs += [(ln, T["ink2"], "mono"), ('"₹1,23,456.00"', T["orange_ink"], "mono")]
        elif kind == "sci":
            runs += [(ln, T["ink2"], "mono"), ("9.87654E+09", T["orange_ink"], "mono"), (',"₹1,798.00"', T["ink2"], "mono")]
        elif kind == "total":
            runs += [(ln, T["ink2"], "mono"), ("Grand Total", T["orange_ink"], "mono"), (',"₹1,26,153.00"', T["ink2"], "mono")]
        else:
            runs += [(ln or " ", T["orange_ink"] if kind == "junk" else T["ink2"], "mono")]
        paras.append(runs)
    for i, runs in enumerate(paras):
        ln = s.text(150, 428 + i * 50, 960, 40, [runs], px=21, anchor="m", lh=1.0)
        s.b.add(ln, "fade", dur=500, trigger="after" if i == 0 else "with")
    rx = 150 + measure("4  ", 21, "mono") + measure("OD-1001,03/04/2026,Ananya Reddy,+91 98765 43210,", 21, "mono")
    s.row(rx - 8, 428 + 3 * 50 + 2, measure('"₹1,23,456.00"', 21, "mono") + 16, 36, "warn", radius=8)
    issues = ["Report title above the header", "₹ amounts with Indian commas", "Phone number broken by Excel", "03/04 — March or April?",
              "Column renamed this week", "Same order exported twice", "A “Grand Total” row"]
    for i, t in enumerate(issues):
        y = 400 + i * 64
        box = s.rect(1160, y, 640, 54, fill="1A1513", radius=10, line="5A2E1A")
        tx = s.text(1184, y, 600, 54, [[(f"0{i + 1}   ", T["orange_ink"], "mono"), (t, T["ink"])]], px=24, anchor="m")
        s.b.add(box, "rise", dur=500, delay=0 if i else 200).add(tx, "rise", trigger="with", dur=500)
    s.b.write()

    # 3 · why -----------------------------------------------------------------
    s = D.slide(NOTES["s3"])
    s.eyebrow("Why we chose it", "ink")
    s.title("Five titles were datasets.", "One was an engine.")
    titles = [("Python · Pandas · MySQL", "Student Data Management Pipeline"), ("Python · SQL · MySQL", "CSV to MySQL Automated ETL Pipeline"),
              ("Python · Pandas · Excel", "Employee Attendance Data Processing"), ("Python · SQL · Power BI", "E-commerce Sales Data Analysis"),
              ("Python · REST API · MySQL", "Weather Data Collection & Storage"), ("Python · MongoDB · Pandas", "Hospital Patient Data Processing")]
    for i, (stack, name) in enumerate(titles):
        x, y = 120 + (i % 3) * 568, 400 + (i // 3) * 210
        pick = i == 1
        box = s.rect(x, y, 544, 186, fill="141A12" if pick else T["recess"], radius=16, line="4A5F44" if pick else T["line"])
        tx = s.text(x + 28, y + 28, 480, 140, [[(stack, T["ink3"], "mono")], [(name, T["ink"] if pick else T["faint"])]], px=27, lh=1.35)
        tag = s.text(x + 400, y + 26, 120, 26, "ENGINE" if pick else "DATASET", px=15, weight="mono", color=T["green"] if pick else T["faint"], align="r")
        s.b.add(box, "rise", dur=600, delay=0 if i else 200).add(tx, "rise", trigger="with", dur=600).add(tag, "fade", trigger="with")
        if pick:
            s.row(x - 8, y - 8, 560, 202, "ring", radius=22)
    dom = s.text(120, 860, 1600, 60, [[("The others became our demo data    ", T["ink2"]), ("marks.csv   ·   attendance.csv   ·   orders.csv", T["ink"], "mono")]], px=26)
    s.b.add(dom, "fade", dur=700, delay=400)
    s.b.write()

    # 4 · idea ----------------------------------------------------------------
    s = D.slide(NOTES["s4"])
    s.eyebrow("The idea", "green")
    s.title("Teach it once.", "Every file after that loads itself.")
    steps = [("1", "Teach", "Show it one sample. It works out every column."), ("2", "Drop", "Upload next week's file, or copy it into a folder."),
             ("3", "Check or undo", "See what changed. One click takes it back.")]
    for i, (n, h, p) in enumerate(steps):
        x = 120 + i * 568
        box = s.card(x, 400, 544, 460)
        ring = s.oval(x + 36, 436, 64, line=T["line2"], lw=1.5)
        num = s.text(x + 36, 436, 64, 64, n, px=24, weight=500, align="c", anchor="m")
        hh = s.text(x + 36, 530, 470, 60, h, px=44)
        pp = s.text(x + 36, 594, 470, 80, p, px=25, color=T["ink3"], lh=1.35)
        vz = s.rect(x + 36, 690, 472, 140, fill=T["bg"], radius=12, line=T["line"])
        s.b.add(box, "rise", dur=600, delay=0 if i else 250).add(ring, "fade", trigger="with").add(num, "fade", trigger="with") \
             .add(hh, "rise", trigger="with").add(pp, "rise", trigger="with").add(vz, "fade", trigger="with")
        if i == 0:
            s.row(x + 28, 428, 80, 80, "ring")
            for j, (a, b2) in enumerate([("Order Date", "date"), ("Mobile No", "phone"), ("Amount", "₹ number")]):
                chip = s.rect(x + 76, 706 + j * 38, 392, 32, fill=T["lift"], radius=8)
                ct = s.text(x + 92, 706 + j * 38, 360, 32, [[(a, T["ink"]), ("   " + b2, T["green"], "mono")]], px=17, anchor="m")
                s.b.add(chip, "rise", dur=400).add(ct, "rise", trigger="with", dur=400)
        elif i == 1:
            fold = s.rect(x + 196, 724, 150, 92, fill=T["lift"], radius=12, line=T["line2"])
            f2 = s.rect(x + 244, 702, 52, 62, fill=T["hover"], radius=8, line="6F8F64")
            ft = s.text(x + 244, 702, 52, 62, "csv", px=14, weight="mono", color=T["green"], align="c", anchor="m")
            s.b.add(fold, "fade", dur=400).add(f2, "rise", dur=700).add(ft, "rise", trigger="with", dur=700)
        else:
            ar = s.oval(x + 160, 728, 64, line=T["ink2"], lw=2)
            at = s.text(x + 160, 728, 64, 64, "↺", px=30, align="c", anchor="m")
            nm = s.text(x + 250, 722, 200, 76, "58", px=64, anchor="m")
            s.b.add(ar, "zoom", dur=500).add(at, "zoom", trigger="with", dur=500).add(nm, "fade", dur=500)
    s.b.write()

    # 5 · architecture --------------------------------------------------------
    s = D.slide(NOTES["s5"])
    s.eyebrow("Architecture", "ink")
    s.title("One Python process.", "Two MySQL databases.")
    arch = s.picture(os.path.join(DECK, "assets", "architecture.png"), 100, 280, 1720, 1720 * 1460 / 3440)
    s.b.add(arch, "wipe", dur=1200, direction="l")
    s.row(1046, 316, 332, 232, "bone", radius=20)
    s.b.write()

    # 6 · seven stages --------------------------------------------------------
    s = D.slide(NOTES["s6"])
    s.eyebrow("How a file flows", "green")
    s.title("Seven stages.", "Every file, every time.")
    stages = [("E", "Extract", "real header, no\ntitles or totals"), ("M", "Match", "renamed columns\nstill fit"), ("T", "Transform", "₹, dates, phones\ncleaned"),
              ("V", "Validate", "bad rows set\naside, with why"), ("S", "Stage", "temporary table,\n1,000 a batch"), ("M", "Merge", "one transaction,\nall or nothing"),
              ("R", "Record", "counts, fingerprint,\nthe SQL")]
    track = s.rect(180, 460, 1560, 2, fill=T["green"])
    s.b.add(track, "wipe", dur=1800, direction="l")
    for i, (n, t, d) in enumerate(stages):
        cx = 120 + 60 + i * 260
        c = s.oval(cx - 60 + 60 - 60, 400, 120, fill=T["bg"], line=T["green"], lw=2)
        c.left = Emu(int((cx - 60 + 60 - 60) * PX))
        tn = s.text(cx - 60, 400, 120, 120, n, px=46, align="c", anchor="m")
        tt = s.text(cx - 120, 538, 240, 40, t, px=28, align="c")
        td = s.text(cx - 120, 582, 240, 70, d.split("\n"), px=19, color=T["ink3"], align="c", lh=1.3)
        s.b.add(c, "zoom", dur=400, delay=0 if i else 150).add(tn, "zoom", trigger="with", dur=400).add(tt, "fade", trigger="with").add(td, "fade", trigger="with")
    for j, (a, b2) in enumerate([("₹1,23,456.50", "123456.50"), ("03/04/2026", "2026-04-03")]):
        x = 120 + j * 852
        box = s.card(x, 760, 828, 96)
        fa = s.text(x + 28, 760, 300, 96, a, px=30, weight="mono", color=T["orange_ink"], anchor="m")
        ln = s.rect(x + 300, 807, 300, 2, fill=T["green"])
        to = s.text(x + 520, 760, 280, 96, b2, px=30, weight="mono", color=T["green"], align="r", anchor="m")
        s.b.add(box, "rise", dur=500).add(fa, "rise", trigger="with", dur=500).add(ln, "wipe", dur=900, direction="l").add(to, "fade", dur=500)
    s.row(120 + 60 + 2 * 260 - 60, 676, 120, 14, "fill")
    s.b.write()

    # 7 · algorithms ----------------------------------------------------------
    s = D.slide(NOTES["s7"])
    s.eyebrow("The algorithms", "green")
    s.title("Rules, not guesswork.")
    for i, (h, lead) in enumerate([("Type detection", "Pick the most specific type that fits ≥ 80% of values."),
                                   ("Column matching", "Renamed columns still find their place.")]):
        x = 120 + i * 856
        box = s.card(x, 290, 824, 640)
        hh = s.text(x + 40, 330, 740, 56, h, px=42)
        ll = s.text(x + 40, 392, 740, 36, lead, px=23, color=T["ink3"])
        s.b.add(box, "rise", dur=600, delay=0 if i == 0 else 150).add(hh, "rise", trigger="with").add(ll, "rise", trigger="with")
    bars = [("Order Date", 1.0, "date 100%"), ("Mobile No", 0.98, "phone 98%"), ("Amount", 1.0, "₹ decimal"), ("Qty", 1.0, "integer"), ("Emp Code", 1.0, "text · 00123")]
    for j, (name, w, lab) in enumerate(bars):
        y = 466 + j * 58
        n = s.text(160, y, 190, 36, name, px=23, anchor="m")
        tr = s.rect(360, y + 11, 340, 14, fill=T["hover"], radius=7)
        fl = s.rect(360, y + 11, 340 * w, 14, fill=T["green"] if j < 4 else T["ink2"], radius=7)
        lb = s.text(710, y, 190, 36, lab, px=19, weight="mono", color=T["ink2"], align="r", anchor="m")
        s.b.add(n, "fade", dur=300).add(tr, "fade", trigger="with").add(fl, "wipe", trigger="with", dur=900, direction="l").add(lb, "fade", trigger="with")
    note = s.text(160, 772, 740, 80, "Codes with leading zeros stay text. Ambiguous 03/04 is read day-first, and flagged.", px=21, color=T["ink3"], lh=1.35)
    s.b.add(note, "fade", dur=500)
    for j, (r, sc) in enumerate([("Exact name", "100%"), ("Remembered alias", "100%"), ("Synonym · mobile = phone", "95%"), ("Similar spelling · difflib", "ratio")]):
        y = 460 + j * 70
        box = s.rect(1016, y, 744, 58, fill=None, radius=12, line=T["line"])
        t1 = s.text(1040, y, 500, 58, r, px=24, anchor="m")
        t2 = s.text(1600, y, 140, 58, sc, px=20, weight="mono", color=T["green"], align="r", anchor="m")
        s.b.add(box, "rise", dur=400).add(t1, "rise", trigger="with", dur=400).add(t2, "rise", trigger="with", dur=400)
    c1 = s.rect(1016, 772, 130, 60, fill=T["lift"], radius=12, line=T["line2"])
    c1t = s.text(1016, 772, 130, 60, "Phone", px=26, weight="mono", align="c", anchor="m")
    wire = s.rect(1146, 801, 120, 2, fill=T["green"])
    c2 = s.rect(1266, 772, 190, 60, fill=T["lift"], radius=12, line="4A5F44")
    c2t = s.text(1266, 772, 190, 60, "mobile_no", px=26, weight="mono", color=T["green"], align="c", anchor="m")
    sv = s.text(1478, 772, 280, 60, ["saved as an alias", "→ rules v2"], px=20, color=T["ink3"], lh=1.3, anchor="m")
    s.b.add(c1, "fade", dur=400).add(c1t, "fade", trigger="with").add(wire, "wipe", dur=700, direction="l").add(c2, "fade", dur=400).add(c2t, "fade", trigger="with").add(sv, "fade", dur=400)
    s.row(1004, 760, 464, 84, "ring", radius=18)
    s.b.write()

    # 8 · reliability ---------------------------------------------------------
    s = D.slide(NOTES["s8"])
    s.eyebrow("Reliability", "green")
    s.title("Never twice.", "Always reversible.")
    cols = [(120, 500), (648, 680), (1356, 444)]
    heads = ["Fingerprints", "One transaction", "Proof"]
    for (x, w), h in zip(cols, heads):
        box = s.card(x, 400, w, 560)
        hh = s.text(x + 34, 432, w - 68, 46, h, px=34)
        s.b.add(box, "rise", dur=600, delay=0 if x == 120 else 150).add(hh, "rise", trigger="with")
    r1 = s.rect(154, 520, 432, 56, fill=T["lift"], radius=10, line=T["line2"])
    r1t = s.text(176, 520, 400, 56, "OD-1046 · Shipped", px=21, weight="mono", color=T["ink2"], anchor="m")
    fp = s.text(154, 606, 432, 70, ["_row_key = sha256(key)", "UNIQUE index → one row"], px=20, weight="mono", color=T["green"], lh=1.45)
    sm = s.text(154, 700, 432, 120, "A changed row gets a new _row_hash, so it's updated, never duplicated.", px=21, color=T["ink3"], lh=1.4)
    s.b.add(r1, "zoom", dur=500).add(r1t, "zoom", trigger="with", dur=500).add(fp, "fade", dur=500).add(sm, "fade", trigger="with")
    sql = ["CREATE TEMPORARY TABLE staging", "INSERT rows · 1,000 per batch", "copy old versions → __history", "UPDATE … JOIN where changed",
           "INSERT … SELECT where new", "COMMIT"]
    for j, q in enumerate(sql):
        y = 500 + j * 70
        box = s.rect(682, y, 612, 58, fill=T["lift"], radius=10, line=T["line2"])
        tx = s.text(700, y, 580, 58, [[(f"{j + 1}   ", T["ink3"], "mono"), (q, T["ink"], "mono")]], px=19, anchor="m")
        s.b.add(box, "rise", dur=350).add(tx, "rise", trigger="with", dur=350)
        if j == 5:
            s.row(676, y - 6, 624, 70, "ring", radius=14)
    for j, (k, v) in enumerate([("Week 1 loaded again", "0 new · 58 same"), ("Undo week 3", "−25 rows"), ("Old values restored", "6 orders")]):
        y = 500 + j * 146
        box = s.rect(1390, y, 376, 128, fill=T["lift"], radius=12, line=T["line"])
        tx = s.text(1412, y + 18, 340, 100, [[(k, T["ink3"])], [(v, T["ink"])]], px=21, lh=1.2)
        tx.text_frame.paragraphs[1].runs[0].font.size = Pt(20)
        s.b.add(box, "rise", dur=450).add(tx, "rise", trigger="with", dur=450)
    s.b.write()

    # 9 · interface -----------------------------------------------------------
    s = D.slide(NOTES["s9"])
    s.eyebrow("Interface", "green")
    s.title("Built to explain itself.")
    pa = s.picture(rounded_pic(shot_jpg("hero", 1400), os.path.join(DECK, "_build", "hero_r.png")), 120, 320, 700, 700 * 0.625)
    pc = s.picture(rounded_pic(shot_jpg("check_week2", 1400), os.path.join(DECK, "_build", "check_r.png")), 1140, 330, 660, 660 * 0.625)
    pb = s.picture(rounded_pic(shot_jpg("workbench", 1600), os.path.join(DECK, "_build", "wb_r.png")), 600, 290, 760, 760 * 0.625)
    s.b.add(pa, "fade", dur=700).add(pc, "fade", trigger="with", dur=700).add(pb, "zoom", dur=800)
    s.row(590, 280, 780, 495, "ring", radius=22)
    for j, (x, y, lab) in enumerate([(140, 700, "3D pipeline · drag it"), (620, 712, "live engine · turn the dial"), (None, 690, "column-matching wires")]):
        w = measure(lab, 16, "mono") + 28
        x = 1800 - w - 20 if x is None else x
        pill = s.rect(x, y, w, 36, fill="141313", radius=18, line=T["line2"])
        pt = s.text(x, y, w, 36, lab, px=16, weight="mono", align="c", anchor="m")
        s.b.add(pill, "fade", dur=400).add(pt, "fade", trigger="with")
    for j, col in enumerate([T["bg"], T["lift"], T["ink"], T["green"], T["orange"]]):
        sw = s.rect(120 + j * 54, 930, 40, 40, fill=col, radius=10, line=T["line2"])
        s.b.add(sw, "fade", dur=300)
    swt = s.text(400, 930, 900, 40, "one token file · both surfaces · WCAG AA", px=17, weight="mono", color=T["ink3"], anchor="m")
    s.b.add(swt, "fade", trigger="with")
    s.b.write()

    # 10 · results ------------------------------------------------------------
    s = D.slide(NOTES["s10"])
    s.eyebrow("Real output", "green")
    s.title("Real files.", "Real numbers.")
    rows = [("Week 1", "upload · 61 rows", [("58", "new", "green"), ("2", "set aside", "orange_ink"), ("1", "merged", "ink")]),
            ("Week 1 again", "same file", [("0", "new", "ink"), ("58", "unchanged", "ink")]),
            ("Week 2", "inbox · renamed cols", [("50", "new", "green"), ("6", "updated", "ink"), ("9", "unchanged", "ink")]),
            ("Week 3", "Windows-1252 · “;”", [("25", "new", "green"), ("5", "set aside", "orange_ink")])]
    for j, (w, sub2, nums) in enumerate(rows):
        y = 400 + j * 132
        box = s.card(120, y, 900, 116)
        wt = s.text(148, y + 20, 240, 80, [[(w, T["ink"])], [(sub2, T["ink3"], "mono")]], px=27, lh=1.25)
        wt.text_frame.paragraphs[1].runs[0].font.size = Pt(8)
        s.b.add(box, "rise", dur=500, delay=0 if j else 200).add(wt, "rise", trigger="with", dur=500)
        for k, (v, lab, col) in enumerate(nums):
            x = 420 + k * 180
            nt = s.text(x, y + 14, 170, 90, [[(v, T[col])], [(lab, T["ink3"])]], px=42, lh=1.05)
            nt.text_frame.paragraphs[1].runs[0].font.size = Pt(9)
            s.b.add(nt, "zoom", trigger="with", dur=500)
            if j == 2 and k == 1:
                s.row(x - 14, y + 6, 150, 104, "ring", radius=14)
    pic = s.picture(rounded_pic(shot_jpg("run_week3", 1600), os.path.join(DECK, "_build", "run_r.png")), 1060, 400, 740, 740 * 0.625)
    s.b.add(pic, "zoom", dur=700)
    s.b.write()

    # 11 · production ---------------------------------------------------------
    s = D.slide(NOTES["s11"])
    s.eyebrow("Production", "green")
    s.title("Tested.", "Deployed. Live.")
    term = s.rect(120, 400, 820, 360, fill="0B0B0B", radius=16, line=T["line2"])
    for j in range(3):
        s.oval(146 + j * 22, 420, 13, fill=T["hover"])
    tl = [("$ pytest -q", T["ink2"]), ("9 passed in 1.15s", T["green"]), (" ", T["ink2"]), ("$ SET GLOBAL sql_require_primary_key=ON", T["ink2"]),
          ("9 passed — Aiven rule on", T["green"]), (" ", T["ink2"]), ("$ curl /healthz", T["ink2"]), ('{"status":"ok","database":true}', T["green"])]
    tt = s.text(148, 462, 780, 290, [[(t, c, "mono")] for t, c in tl], px=21, lh=1.4)
    s.b.add(term, "rise", dur=600).add(tt, "wipe", dur=1400, direction="u")
    for j, lab in enumerate(["TLS to MySQL", "Security headers", "Rate-limited demo", "Health check", "404 / 500 pages", "Versioned assets"]):
        x, y = 120 + (j % 2) * 418, 790 + (j // 2) * 62
        box = s.rect(x, y, 402, 50, fill=None, radius=10, line=T["line"])
        tx = s.text(x + 18, y, 380, 50, [[("✓  ", T["green"]), (lab, T["ink"])]], px=21, anchor="m")
        s.b.add(box, "fade", dur=250).add(tx, "fade", trigger="with", dur=250)
    dep = s.card(980, 400, 820, 576)
    s.b.add(dep, "rise", dur=600)
    for j, (ic, a, b2) in enumerate([("GH", "GitHub", "github.com/noirops/inlet"), ("R", "Render · web app", "uvicorn · /healthz"), ("A", "Aiven · MySQL 8", "TLS · primary keys everywhere")]):
        y = 436 + j * 150
        box = s.rect(1016, y, 748, 104, fill=T["lift"], radius=14, line=T["line2"])
        icb = s.rect(1040, y + 26, 52, 52, fill=T["bg"], radius=12, line=T["line2"])
        ict = s.text(1040, y + 26, 52, 52, ic, px=18, weight="mono", align="c", anchor="m")
        tx = s.text(1116, y + 18, 620, 72, [[(a, T["ink"])], [(b2, T["ink3"], "mono")]], px=27, lh=1.3)
        tx.text_frame.paragraphs[1].runs[0].font.size = Pt(8.5)
        s.b.add(box, "rise", dur=450).add(icb, "rise", trigger="with", dur=450).add(ict, "rise", trigger="with", dur=450).add(tx, "rise", trigger="with", dur=450)
    lw = measure(LIVE, 24, "mono") + 76
    live = s.rect(1016, 890, lw, 56, fill=None, radius=28, line="5C7A53")
    lt = s.text(1056, 890, lw - 50, 56, LIVE, px=24, weight="mono", color=T["green"], anchor="m")
    s.b.add(live, "zoom", dur=500).add(lt, "zoom", trigger="with", dur=500)
    s.row(1034, 909, 18, 18, "fill")
    s.b.write()

    # 12 · thanks -------------------------------------------------------------
    s = D.slide(NOTES["s12"])
    ty = s.text(120, 300, 1100, 220, "Thank you", px=200, lh=0.9)
    q = s.text(120, 540, 600, 60, "Questions?", px=44, color=T["ink3"])
    s.b.add(ty, "rise", dur=900).add(q, "fade", dur=600)
    nx = s.text(1300, 300, 500, 40, "WHAT'S NEXT", px=18, weight="mono", color=T["ink3"])
    s.b.add(nx, "fade", dur=400)
    for j, t in enumerate(["Excel & Google Sheets as sources", "AI matching, trained on confirmed aliases", "Ask your data in plain English"]):
        y = 350 + j * 72
        ln = s.rect(1300, y, 500, 1.5, fill=T["line"])
        tx = s.text(1300, y + 16, 500, 44, t, px=24, color=T["ink2"])
        s.b.add(ln, "wipe", dur=500, direction="l").add(tx, "fade", trigger="with")
    links = s.text(120, 960, 1300, 36, f"{LIVE}      github.com/noirops/inlet", px=22, weight="mono", color=T["ink2"])
    s.b.add(links, "fade", dur=500)
    tw = measure("Thank you", 200)
    s.row(120 + tw + 12, 300 + 200 * 0.66, 36, 36, "fill")
    s.b.write()

    D.save()
    print("wrote", OUT)


if __name__ == "__main__":
    build()
