"""
main.py — the web app (FastAPI + Jinja2 templates).

Pages are rendered on the server; the engine in app/engine does the real work.
Run with:  .venv/bin/uvicorn app.main:app --reload --port 8000
"""
import csv
import io
import json
import re
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from decimal import Decimal
from urllib.parse import quote

import logging
import time
from collections import defaultdict, deque

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import db, watcher
from .config import BASE_DIR, IS_PROD, MAX_UPLOAD_MB, MYSQL, SAMPLES_DIR, WATCHER_ENABLED
from .engine import contract as ct
from .engine import extract as ex
from .engine import profile as pf
from .engine import runner, sqlgen

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("inlet")


@asynccontextmanager
async def lifespan(app):
    db.init_db()
    if WATCHER_ENABLED:
        watcher.start()
    log.info("Inlet started (%s), database %s:%s", "production" if IS_PROD else "development", MYSQL["host"], MYSQL["port"])
    yield
    watcher.stop()


app = FastAPI(title="Inlet", lifespan=lifespan, docs_url=None if IS_PROD else "/docs", redoc_url=None, openapi_url=None if IS_PROD else "/openapi.json")
app.add_middleware(GZipMiddleware, minimum_size=1024)


class VersionedStatic(StaticFiles):
    """Static files: versioned URLs (?v=…) are cached for a year, everything else revalidates."""
    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        if b"v=" in scope.get("query_string", b""):
            resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            resp.headers["Cache-Control"] = "no-cache"
        return resp


app.mount("/static", VersionedStatic(directory=BASE_DIR / "app" / "static"), name="static")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Content-Security-Policy": ("default-src 'self'; img-src 'self' data:; font-src 'self' data: https://fonts.gstatic.com; "
                                "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; script-src 'self' 'unsafe-inline'; "
                                "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"),
}
_hits = defaultdict(deque)          # simple per-IP rate limit for the public demo endpoint
DEMO_LIMIT, DEMO_WINDOW = 40, 10.0


@app.middleware("http")
async def harden(request: Request, call_next):
    if request.url.path == "/api/demo":
        ip = (request.headers.get("x-forwarded-for") or request.client.host or "?").split(",")[0].strip()
        now, q = time.monotonic(), _hits[ip]
        while q and now - q[0] > DEMO_WINDOW:
            q.popleft()
        if len(q) >= DEMO_LIMIT:
            return JSONResponse({"detail": "Too many requests, slow down a little."}, status_code=429)
        q.append(now)
    try:
        response = await call_next(request)
    except Exception:
        log.exception("Unhandled error on %s", request.url.path)
        response = Response("Something went wrong on our side. Please try again.", status_code=500, media_type="text/plain")
    for k, v in SECURITY_HEADERS.items():
        response.headers.setdefault(k, v)
    if IS_PROD:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response
templates = Jinja2Templates(directory=BASE_DIR / "app" / "templates")

TEAM = [{"name": "Arpit Singh", "initials": "AS"}, {"name": "Aryan Sharma", "initials": "AS"},
        {"name": "Amiya Kumar", "initials": "AK"}]
SAMPLES = [
    {"file": "orders_week1.csv", "domain": "E-commerce", "code": "EC", "title": "Orders — week 1",
     "story": "Start here.", "tags": ["title rows", "₹ amounts", "broken phone", "a repeat"]},
    {"file": "orders_week2.csv", "domain": "E-commerce", "code": "EC", "title": "Orders — week 2",
     "story": "Same file, next week.", "tags": ["renamed columns", "new date format", "overlaps week 1"]},
    {"file": "orders_week3_messy.csv", "domain": "E-commerce", "code": "EC", "title": "Orders — week 3",
     "story": "The messy one.", "tags": ["semicolons", "Windows encoding", "5 broken rows"]},
    {"file": "attendance_march.csv", "domain": "HR", "code": "HR", "title": "Biometric attendance",
     "story": "Another kind of file.", "tags": ["codes like 00123", "AM/PM times"]},
    {"file": "cse_marks.csv", "domain": "Education", "code": "ED", "title": "Student marks",
     "story": "And another.", "tags": ["'AB' for absent", "class average row"]},
]

# The fixed rules used by the live demo on the home page (runs the real engine).
DEMO_CONTRACT = {"columns": [
    {"name": "order_id", "source_header": "Order ID", "aliases": [], "type": "text", "required": True, "key": True, "max_length": 32},
    {"name": "order_date", "source_header": "Order Date", "aliases": [], "type": "date", "required": False, "key": False, "formats": ["%d/%m/%Y"]},
    {"name": "customer_name", "source_header": "Customer Name", "aliases": [], "type": "text", "required": False, "key": False, "max_length": 64},
    {"name": "mobile_no", "source_header": "Mobile No", "aliases": [], "type": "phone", "required": False, "key": False},
    {"name": "city", "source_header": "City", "aliases": [], "type": "text", "required": False, "key": False, "max_length": 32},
    {"name": "amount", "source_header": "Amount", "aliases": [], "type": "decimal", "required": False, "key": False, "scale": 2},
]}


# ───────────────────────── template helpers ─────────────────────────
def indian(n) -> str:
    """1234567 -> 12,34,567 (Indian digit grouping)."""
    if n is None:
        return "—"
    if isinstance(n, (float, Decimal)) and n != int(n):
        whole, frac = f"{n:.2f}".split(".")
        return indian(int(whole)) + "." + frac
    s = str(int(n))
    sign = "-" if s.startswith("-") else ""
    s = s.lstrip("-")
    if len(s) <= 3:
        return sign + s
    head, tail = s[:-3], s[-3:]
    head = re.sub(r"(\d)(?=(\d{2})+$)", r"\1,", head)
    return f"{sign}{head},{tail}"


def ago(value) -> str:
    if not value:
        return "never"
    seconds = (datetime.now() - value).total_seconds()
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)} h ago"
    return value.strftime("%d %b %Y")


def cell(value, kind=None) -> str:
    if value is None:
        return "—"
    if kind == "boolean":
        return "Yes" if value else "No"
    if isinstance(value, timedelta):                 # MySQL TIME comes back as a timedelta
        minutes = int(value.total_seconds()) // 60
        return f"{minutes // 60:02d}:{minutes % 60:02d}"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, Decimal):
        return indian(value)
    return str(value)


templates.env.filters.update(num=indian, ago=ago, cell=cell, fmt=pf.pretty_format)
def asset_version() -> int:
    """Changes whenever a CSS/JS file changes, so browsers never use a stale copy."""
    return max(int(f.stat().st_mtime) for f in (BASE_DIR / "app" / "static").iterdir())


def db_label() -> str:
    """Short label for the sidebar. Locally it shows host:port; in production it never shows the
    database hostname, only where it runs and that the link is encrypted."""
    host = MYSQL.get("host") or ""
    if not IS_PROD:
        return f"{host}:{MYSQL['port']}"
    where = "Aiven" if host.endswith(".aivencloud.com") else "Cloud"
    return f"{where} · TLS" if MYSQL.get("ssl") else where


templates.env.globals.update(team=TEAM, type_labels=pf.TYPE_LABELS, db_host=db_label(), v=asset_version)


def render(request: Request, name: str, status_code: int = 200, **ctx):
    ctx["db_ok"] = db.ping()
    ctx["msg"] = request.query_params.get("msg")
    ctx["path"] = request.url.path
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)


def need_pipeline(pid: int):
    p = runner.get_pipeline(pid)
    if not p:
        raise HTTPException(404, "That pipeline doesn't exist (it may have been deleted).")
    return p


def need_upload(token: str):
    try:
        return runner.read_upload(token)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(404, str(e))


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 404 and "text/html" in request.headers.get("accept", ""):
        return render(request, "404.html", status_code=404, detail=exc.detail if exc.detail != "Not Found" else "")
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


def go(url: str, msg: str = None):
    if msg:
        url += ("&" if "?" in url else "?") + "msg=" + quote(msg)
    return RedirectResponse(url, status_code=303)


async def read_file(upload: UploadFile, sample: str):
    if sample:
        path = SAMPLES_DIR / sample
        if not re.fullmatch(r"[a-z0-9_]+\.csv", sample) or not path.exists():
            raise ValueError("Unknown sample file.")
        return path.read_bytes(), sample
    if not upload or not upload.filename:
        raise ValueError("Choose a CSV file first.")
    data = await upload.read()
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        raise ValueError(f"The file is larger than {MAX_UPLOAD_MB} MB.")
    if not data.strip():
        raise ValueError("The file is empty.")
    return data, upload.filename


def recent_runs(limit=8, pipeline_id=None, status=None):
    where, args = [], []
    if pipeline_id:
        where.append("r.pipeline_id = %s")
        args.append(pipeline_id)
    if status:
        where.append("r.status = %s")
        args.append(status)
    sql = ("SELECT r.*, p.name AS pipeline_name FROM runs r JOIN pipelines p ON p.id = r.pipeline_id "
           + ("WHERE " + " AND ".join(where) if where else "") + " ORDER BY r.id DESC LIMIT %s")
    return db.query(sql, args + [limit])


def table_count(table):
    return db.query_one(f"SELECT COUNT(*) AS n FROM {sqlgen.table_ref(table)}")["n"]


# ───────────────────────── pages ─────────────────────────
@app.get("/")
def home(request: Request):
    return templates.TemplateResponse(request, "home.html", {})


@app.post("/api/demo")
async def demo(request: Request):
    """Runs the real Extract → Match → Transform → Validate stages on the text the
    home-page demo sends. Nothing is written to MySQL."""
    data = (await request.body())[:20000]
    extracted = ex.extract(data)
    match = ct.match_headers(DEMO_CONTRACT["columns"], extracted.headers)
    chosen = {n: m["header"] for n, m in match["mapping"].items() if m}
    t = runner.transform(DEMO_CONTRACT, extracted, chosen, "demo.csv", 0)
    names = [c["name"] for c in DEMO_CONTRACT["columns"]]
    def plain(v):          # show the stored value itself: 124999.00, 2026-03-04, 9876543210
        return "—" if v is None else (v.isoformat() if hasattr(v, "isoformat") else str(v))
    rows = [{"line": rec[-2], "values": [plain(v) for v in rec[:len(names)]]} for rec in t["good"]]
    return JSONResponse({
        "columns": names,
        "rows": sorted(rows, key=lambda r: r["line"]),
        "bad": [{"line": line, "errors": errs} for line, raw, errs in t["bad"]],
        "duplicates": t["duplicates_in_file"],
        "notes": extracted.notes,
        "matched": [{"column": n, "header": m["header"], "method": m["method"]}
                    for n, m in match["mapping"].items() if m and m["method"] != "exact"],
    })


@app.get("/app")
def dashboard(request: Request):
    pipelines = runner.list_pipelines()
    for p in pipelines:
        p["rows"] = table_count(p["target_table"])
    totals = db.query_one(
        "SELECT COUNT(*) AS files, "
        "COALESCE(SUM(CASE WHEN status <> 'undone' THEN quarantined END), 0) AS quarantined FROM runs")
    spark = [r["n"] for r in reversed(db.query(
        "SELECT inserted + updated AS n FROM runs WHERE status IN ('success','partial') ORDER BY id DESC LIMIT 16"))]
    auto_runs = db.query_one("SELECT COUNT(*) AS n FROM runs WHERE trigger_type = 'inbox'")["n"]
    return render(request, "dashboard.html", pipelines=pipelines, runs=recent_runs(8), totals=totals,
                  rows_total=sum(p["rows"] for p in pipelines), spark=spark, auto_runs=auto_runs,
                  first_pid=pipelines[-1]["id"] if pipelines else None)


@app.get("/pipelines")
def pipelines_page(request: Request):
    pipelines = runner.list_pipelines()
    for p in pipelines:
        p["rows"] = table_count(p["target_table"])
    return render(request, "pipelines.html", pipelines=pipelines)


@app.get("/new")
def new_step1(request: Request, error: str = None):
    return render(request, "new_upload.html", samples=SAMPLES, error=error)


@app.post("/new")
async def new_step1_post(request: Request, file: UploadFile = File(None), sample: str = Form("")):
    try:
        data, name = await read_file(file, sample)
    except ValueError as e:
        return render(request, "new_upload.html", samples=SAMPLES, error=str(e))
    return go(f"/new/review?token={runner.save_upload(data, name)}")


@app.get("/new/review")
def new_step2(request: Request, token: str, error: str = None):
    data, filename = need_upload(token)
    extracted = ex.extract(data)
    if not extracted.headers:
        return render(request, "new_upload.html", samples=SAMPLES, error="No columns were found in that file.")
    columns = pf.profile(extracted)
    for c in columns:
        c["meta"] = json.dumps({k: c.get(k) for k in ("header", "max_length", "scale", "formats")})
    stem = re.sub(r"[_\-]+", " ", filename.rsplit(".", 1)[0]).strip()
    stem = re.sub(r"\b(week|wk)\s*\d+\b|\bmessy\b|\b\d+\b", "", stem, flags=re.I).strip() or "My pipeline"
    return render(request, "new_review.html", token=token, filename=filename, extracted=extracted,
                  columns=columns, suggested_name=stem.title(), error=error,
                  preview=extracted.rows[:6])


@app.post("/new/create")
async def new_step3(request: Request):
    form = await request.form()
    token = form.get("token")
    name = (form.get("name") or "").strip()[:100]
    columns, seen = [], set()
    i = 0
    while f"meta_{i}" in form:
        meta = json.loads(form[f"meta_{i}"])
        if form.get(f"inc_{i}"):
            col_name = pf.to_identifier(form.get(f"name_{i}") or meta["header"])
            if col_name in seen:
                return go(f"/new/review?token={token}&error=" + quote(f"Two columns are both named '{col_name}'. Rename one."))
            seen.add(col_name)
            kind = form.get(f"type_{i}") if form.get(f"type_{i}") in pf.TYPE_LABELS else "text"
            columns.append({
                "name": col_name, "source_header": meta["header"], "aliases": [], "type": kind,
                "required": bool(form.get(f"req_{i}")) or bool(form.get(f"key_{i}")),
                "key": bool(form.get(f"key_{i}")),
                "max_length": meta.get("max_length") or (255 if kind == "text" else None),
                "scale": meta.get("scale") or (2 if kind == "decimal" else None),
                "formats": meta.get("formats") or [],
            })
        i += 1
    if not name:
        return go(f"/new/review?token={token}&error=" + quote("Give the pipeline a name."))
    if not columns:
        return go(f"/new/review?token={token}&error=" + quote("Keep at least one column."))
    pid = runner.create_pipeline(name, (form.get("description") or "").strip()[:255], columns)
    return go(f"/pipelines/{pid}/check?token={token}&first=1",
              "MySQL table created. One last check.")


@app.get("/pipelines/{pid}")
def pipeline_page(request: Request, pid: int):
    p = need_pipeline(pid)
    versions = db.query("SELECT version, change_note, created_at FROM contracts WHERE pipeline_id = %s "
                        "ORDER BY version DESC", (pid,))
    return render(request, "pipeline.html", p=p, rows=table_count(p["target_table"]),
                  runs=recent_runs(10, pipeline_id=pid), versions=versions,
                  ddl=sqlgen.create_table_sql(p["target_table"], p["contract"]["columns"], p["name"]),
                  undoable=runner.latest_undoable(pid))


@app.get("/pipelines/{pid}/load")
def load_step1(request: Request, pid: int, error: str = None):
    return render(request, "load_upload.html", p=need_pipeline(pid), samples=SAMPLES, error=error)


@app.post("/pipelines/{pid}/load")
async def load_step1_post(request: Request, pid: int, file: UploadFile = File(None), sample: str = Form("")):
    try:
        data, name = await read_file(file, sample)
    except ValueError as e:
        return render(request, "load_upload.html", p=need_pipeline(pid), samples=SAMPLES, error=str(e))
    return go(f"/pipelines/{pid}/check?token={runner.save_upload(data, name)}")


def chosen_from_form(form, p):
    return {c["name"]: (form.get(f"map_{c['name']}") or None) for c in p["contract"]["columns"]}


@app.get("/pipelines/{pid}/check")
def check_page(request: Request, pid: int, token: str, first: int = 0):
    p = need_pipeline(pid)
    data, filename = need_upload(token)
    result = runner.check(p, data)
    return render(request, "check.html", p=p, token=token, filename=filename, r=result, first=first)


@app.post("/pipelines/{pid}/check")
async def recheck(request: Request, pid: int):
    form = await request.form()
    p = need_pipeline(pid)
    data, filename = need_upload(form.get("token", ""))
    result = runner.check(p, data, chosen_from_form(form, p))
    return render(request, "check.html", p=p, token=form["token"], filename=filename, r=result,
                  first=int(form.get("first") or 0), rechecked=True)


@app.post("/pipelines/{pid}/execute")
async def execute(request: Request, pid: int):
    form = await request.form()
    p = need_pipeline(pid)
    need_upload(form.get("token", ""))
    run_id = runner.execute_run(pid, form["token"], chosen_from_form(form, p))
    return go(f"/runs/{run_id}")


@app.get("/pipelines/{pid}/data")
def data_page(request: Request, pid: int, run: int = None):
    p = need_pipeline(pid)
    where, args = ("WHERE `_run_id` = %s", [run]) if run else ("", [])
    rows = db.query(f"SELECT * FROM {sqlgen.table_ref(p['target_table'])} {where} ORDER BY `_id` DESC LIMIT 200", args)
    return render(request, "data.html", p=p, rows=rows, total=table_count(p["target_table"]),
                  columns=[(c["name"], c["type"]) for c in p["contract"]["columns"]], run=run)


@app.post("/pipelines/{pid}/delete")
def delete(pid: int):
    need_pipeline(pid)
    runner.delete_pipeline(pid)
    return go("/pipelines", "Pipeline deleted.")


@app.get("/runs")
def runs_page(request: Request, status: str = None):
    counts = {r["status"]: r["n"] for r in db.query("SELECT status, COUNT(*) AS n FROM runs GROUP BY status")}
    return render(request, "runs.html", runs=recent_runs(200, status=status), status=status, counts=counts)


@app.get("/runs/{rid}")
def run_page(request: Request, rid: int):
    run = db.query_one("SELECT r.*, p.name AS pipeline_name, p.target_table FROM runs r "
                       "JOIN pipelines p ON p.id = r.pipeline_id WHERE r.id = %s", (rid,))
    if not run:
        raise HTTPException(404, "That run doesn't exist.")
    quarantine = db.query("SELECT * FROM quarantine WHERE run_id = %s ORDER BY source_line LIMIT 100", (rid,))
    for qrow in quarantine:
        qrow["errors"] = db.loads(qrow["errors"], [])
        qrow["raw_row"] = db.loads(qrow["raw_row"], [])
    return render(request, "run.html", run=run, notes=db.loads(run["notes"], []),
                  steps=db.loads(run["sql_log"], []), quarantine=quarantine,
                  undoable=runner.latest_undoable(run["pipeline_id"]) == rid)


@app.post("/runs/{rid}/undo")
def undo(rid: int):
    return go(f"/runs/{rid}", runner.undo_run(rid))


@app.get("/runs/{rid}/quarantine.csv")
def quarantine_csv(rid: int):
    rows = db.query("SELECT source_line, raw_row, errors FROM quarantine WHERE run_id = %s ORDER BY source_line", (rid,))
    headers = []
    for r in rows:
        r["raw_row"] = dict(db.loads(r["raw_row"], []))
        headers += [h for h in r["raw_row"] if h not in headers]
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(headers + ["problems (delete this column before re-uploading)", "original line"])
    for r in rows:
        w.writerow([r["raw_row"].get(h, "") for h in headers] + ["; ".join(db.loads(r["errors"], [])), r["source_line"]])
    return Response("﻿" + out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="run{rid}_rows_to_fix.csv"'})


@app.get("/samples")
def samples_page(request: Request):
    return render(request, "samples.html", samples=SAMPLES)


@app.get("/samples/{name}")
def sample_download(name: str):
    if not re.fullmatch(r"[a-z0-9_]+\.csv", name) or not (SAMPLES_DIR / name).exists():
        return Response("Not found", status_code=404)
    return FileResponse(SAMPLES_DIR / name, filename=name, media_type="text/csv")


REEL_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Inlet — launch reel</title>
<meta name="description" content="Inlet: messy files in, clean MySQL out. The 50-second launch reel.">
<style>
  html,body{margin:0;height:100%;background:#0b0b0a;color:#eeeeee;font:500 15px/1.4 Geist,Inter,system-ui,sans-serif}
  main{min-height:100%;display:grid;place-items:center;padding:24px;box-sizing:border-box}
  .wrap{width:min(1600px,100%)}
  video{display:block;width:100%;aspect-ratio:1920/804;background:#000;border-radius:14px}
  .bar{display:flex;justify-content:space-between;align-items:center;margin-top:14px;color:#8a8380}
  a{color:#eeeeee;text-decoration:none;border:1px solid #3d3a39;border-radius:999px;padding:9px 16px}
  a:hover{border-color:#8a8380}
</style></head><body><main><div class="wrap">
<video controls playsinline preload="metadata" poster="/static/reel/poster.jpg?v={v}">
  <source src="/static/reel/inlet_reel.mp4?v={v}" type="video/mp4"></video>
<div class="bar"><span>Inlet · launch reel · 50 s</span><a href="/">Open Inlet →</a></div>
</div></main></body></html>"""


@app.get("/reel")
def reel():
    """The 50-second launch reel (promo/inlet-reel), served from the site."""
    if not (BASE_DIR / "app" / "static" / "reel" / "inlet_reel.mp4").exists():
        raise HTTPException(404, "The reel hasn't been added yet.")
    return HTMLResponse(REEL_PAGE.replace("{v}", str(asset_version())))


@app.get("/presentation")
def presentation():
    """The class presentation (CSV_to_MySQL_ETL_Pipeline6.pptx rebuilt as one offline HTML file, deck6/)."""
    path = BASE_DIR / "deck6" / "index.html"
    if not path.exists():
        raise HTTPException(404, "The presentation hasn't been built yet.")
    return FileResponse(path, media_type="text/html")


@app.get("/presentation.pptx")
def presentation_pptx():
    """The same class presentation as a PowerPoint file, for download."""
    path = BASE_DIR / "deck6" / "CSV_to_MySQL_ETL_Pipeline6.pptx"
    if not path.exists():
        raise HTTPException(404, "The PowerPoint file isn't available.")
    return FileResponse(path, filename="CSV_to_MySQL_ETL_Pipeline.pptx",
                        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation")


@app.get("/deck")
def deck():
    """The presentation (one offline HTML file), served from the site as well."""
    path = BASE_DIR / "deck" / "Inlet_Deck.html"
    if not path.exists():
        raise HTTPException(404, "The deck hasn't been built yet.")
    return FileResponse(path, media_type="text/html")


@app.get("/guide")
def guide(request: Request):
    return render(request, "guide.html")


DELIMS = {",": "Comma", ";": "Semicolon", "\t": "Tab", "|": "Pipe"}


@app.get("/api/samples/{name}/inspect")
def inspect_sample(name: str):
    """Everything the inspector drawer shows about a sample file (extract + profile, no writes)."""
    meta = next((s for s in SAMPLES if s["file"] == name), None)
    if not meta:
        raise HTTPException(404, "Unknown sample file.")
    data = (SAMPLES_DIR / name).read_bytes()
    e = ex.extract(data)
    cols = pf.profile(e)
    return {
        "kind": "sample", "title": meta["title"], "file": name, "domain": meta["domain"],
        "spec": [["File", name], ["Size", f"{len(data) / 1024:.1f} KB"], ["Rows", str(len(e.rows))],
                 ["Columns", str(len(e.headers))], ["Encoding", e.encoding], ["Separator", DELIMS.get(e.delimiter, e.delimiter)]],
        "notes": e.notes,
        "anomalies": [f"{c['header']}: {i}" for c in cols for i in c["issues"]],
        "types": [[c["header"], pf.TYPE_LABELS[c["type"]], c["confidence"]] for c in cols],
        "headers": e.headers, "preview": [cells[:len(e.headers)] for _, cells in e.rows[:5]],
    }


@app.get("/api/runs/{rid}/inspect")
def inspect_run(rid: int):
    run = db.query_one("SELECT r.*, p.name AS pipeline_name FROM runs r JOIN pipelines p ON p.id = r.pipeline_id WHERE r.id = %s", (rid,))
    if not run:
        raise HTTPException(404, "That run doesn't exist.")
    aside = db.query("SELECT source_line, errors FROM quarantine WHERE run_id = %s ORDER BY source_line LIMIT 6", (rid,))
    label = {"success": "Loaded", "partial": "Partly loaded", "failed": "Failed", "blocked": "Needs review",
             "skipped": "Skipped", "undone": "Undone", "running": "Running"}
    return {
        "kind": "run", "id": rid, "title": run["file_name"], "status": run["status"], "status_label": label.get(run["status"], run["status"]),
        "pipeline_id": run["pipeline_id"], "message": run["message"],
        "spec": [["Pipeline", run["pipeline_name"]], ["Run", f"#{rid}"], ["Trigger", "Inbox folder" if run["trigger_type"] == "inbox" else "Upload"],
                 ["When", run["started_at"].strftime("%d %b %Y, %H:%M")], ["Rules", f"v{run['contract_version']}" if run["contract_version"] else "—"],
                 ["Read", str(run["rows_read"])]],
        "counts": [["New", run["inserted"]], ["Updated", run["updated"]], ["Unchanged", run["unchanged"]], ["Set aside", run["quarantined"]]],
        "notes": db.loads(run["notes"], []),
        "aside": [[q["source_line"], "; ".join(db.loads(q["errors"], []))] for q in aside],
    }


@app.get("/healthz")
def healthz():
    """Used by Render's health check: 200 when the app and MySQL both answer."""
    ok = db.ping()
    return JSONResponse({"status": "ok" if ok else "degraded", "database": ok}, status_code=200 if ok else 503)


@app.get("/api/latest-run")
def latest_run():
    r = db.query_one("SELECT COALESCE(MAX(id), 0) AS id FROM runs")
    return JSONResponse({"id": r["id"]})
