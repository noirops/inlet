"""Builds deck/Inlet_Deck.html: one offline file with fonts and screenshots inlined.

    .venv/bin/python deck/tools/build_html.py [live-url]
"""
import base64
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIVE = sys.argv[1] if len(sys.argv) > 1 else "inlet.onrender.com"
STAGES = [("E", "Extract", "real header, no titles or totals"), ("M", "Match", "renamed columns still fit"),
          ("T", "Transform", "₹, dates, phones cleaned"), ("V", "Validate", "bad rows set aside, with why"),
          ("S", "Stage", "temporary table, 1,000 a batch"), ("M", "Merge", "one transaction, all or nothing"),
          ("R", "Record", "counts, fingerprint, the SQL")]


def data_uri(path, mime):
    return f"data:{mime};base64," + base64.b64encode(Path(path).read_bytes()).decode()


def jpeg(name, width=1600):
    """Screenshots are 2880px PNGs; inline them as 1600px JPEGs to keep the file light."""
    out = ROOT / "_build" / f"{name}.jpg"
    out.parent.mkdir(exist_ok=True)
    subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "84", "--resampleWidth", str(width),
                    str(ROOT / "assets" / "shots" / f"{name}.png"), "--out", str(out)], check=True, capture_output=True)
    return data_uri(out, "image/jpeg")


html = (ROOT / "src" / "deck.html").read_text()
html = html.replace("{{FONT:geist}}", data_uri(ROOT / "assets/fonts/geist-latin-wght-normal.woff2", "font/woff2"))
html = html.replace("{{FONT:geistmono}}", data_uri(ROOT / "assets/fonts/geist-mono-latin-wght-normal.woff2", "font/woff2"))
html = html.replace("{{STAGES}}", "".join(
    f'<div class="node" style="--k:{i}"><div class="c">{n}</div><b>{t}</b><span>{d}</span></div>' for i, (n, t, d) in enumerate(STAGES)))
html = html.replace("{{LIVE_URL}}", LIVE)
for name in ("hero", "check_week2", "workbench", "run_week3"):
    html = html.replace("{{IMG:%s}}" % name, jpeg(name))
assert "{{" not in html, html[html.index("{{"):html.index("{{") + 40]
(ROOT / "Inlet_Deck.html").write_text(html)
print("wrote", ROOT / "Inlet_Deck.html", f"{len(html) / 1e6:.1f} MB")
