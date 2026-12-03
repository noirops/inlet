# Inlet — CSV to MySQL Automated ETL Pipeline

**Team:** Arpit Singh, Aryan Sharma & Amiya Kumar · BCA (AI & ML), Lovely Professional University · 2026
**Stack:** Python 3.12 · MySQL 8.4 · FastAPI + Jinja2 · PyMySQL (hand-written SQL, no ORM)
**Live:** https://inlet-pdm0.onrender.com · slides at [/deck](https://inlet-pdm0.onrender.com/deck)

> Set up a data feed once. Every file after that is checked, cleaned, loaded without duplicates — and can be undone.

Businesses receive the same kind of CSV every week (seller-portal orders, biometric attendance,
department marks). Each time it is a little different: renamed columns, new date formats, ₹ amounts,
title rows, "Grand Total" rows, rows that overlap last week's file. Inlet saves the rules once (a
*data contract*) and applies them to every later file — by upload or automatically from a folder.

---

## 1. Run it

```bash
# one-time setup (macOS, Homebrew)
brew install mysql@8.4
brew services start mysql@8.4          # this project's MySQL runs on port 3307 (see .env.example)
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env                   # edit if your MySQL user/port differ

# create the app's MySQL user (once)
/opt/homebrew/opt/mysql@8.4/bin/mysql -h127.0.0.1 -P3307 -uroot -e "
  CREATE USER IF NOT EXISTS 'inlet'@'localhost' IDENTIFIED BY 'inlet_dev';
  CREATE USER IF NOT EXISTS 'inlet'@'127.0.0.1' IDENTIFIED BY 'inlet_dev';
  GRANT ALL ON inlet_meta.* TO 'inlet'@'localhost'; GRANT ALL ON inlet_data.* TO 'inlet'@'localhost';
  GRANT ALL ON inlet_meta.* TO 'inlet'@'127.0.0.1'; GRANT ALL ON inlet_data.* TO 'inlet'@'127.0.0.1';"

# start
./run.sh                               # then open http://localhost:8000
```

The app creates its databases and tables on first start (`app/schema.sql`).

| Command | What it does |
|---|---|
| `./run.sh` | Start the web app on http://localhost:8000 |
| `.venv/bin/pytest -q` | Run the 9 tests (cleaning rules + the full 3-week story on real MySQL) |
| `.venv/bin/python scripts/make_samples.py` | Re-generate the messy demo CSVs in `samples/` |
| `.venv/bin/python scripts/reset_demo.py` | Wipe all pipelines and data for a fresh demo |

Using MySQL in Docker instead? Set `INLET_DB_HOST`, `INLET_DB_PORT`, `INLET_DB_USER`, `INLET_DB_PASSWORD` in `.env`.

### Deploy (Render + Aiven MySQL)

1. **Database:** create a free MySQL service on [Aiven](https://aiven.io). When it shows *Running*, copy the
   **Service URI** and the **CA certificate** from its Overview page.
2. **App:** on [Render](https://render.com) choose *New → Blueprint*, point it at this repository and it reads
   `render.yaml`. Paste the two secrets when asked:
   `INLET_DATABASE_URL` = the Service URI, `INLET_DB_SSL_CA` = the CA certificate text.
3. Render builds, starts `uvicorn`, and checks `/healthz` (returns 200 only when MySQL answers). The app creates
   its databases and tables on first start.

Production behaviour (`INLET_ENV=production`): verified TLS to MySQL, security headers (CSP, HSTS, nosniff,
frame-deny), gzip, long-lived caching for versioned static files, API docs disabled, a per-IP rate limit on the
public demo endpoint, 404/500 pages instead of stack traces, upload size limit, uploads deleted after 24 h, and
start-up retries while the database wakes up. Every table has a primary key (Aiven requires it).

Notes: Render's free plan sleeps after 15 minutes idle — open the site a minute before presenting. Its disk is
temporary, so the inbox-folder automation is a local feature; on Render, load files with the upload button.

---

## 2. The 7-minute demo (viva script)

Run `scripts/reset_demo.py` first so run numbers start at #1.
`http://localhost:8000/` is the home page; the app itself is at `/app`.

0. **Home page** — the hero shows the idea in one moving picture (messy cells → Inlet ring → clean
   rows → MySQL; drag it to rotate). Scroll to **Make it messy** and turn the knob from 0 to 10: the
   left window is the raw CSV, the right is what the *real engine* returns (`POST /api/demo` runs
   extract → match → transform → validate, without saving). Hover a clean row to light up its source line.
1. **Create a pipeline** — *Open Inlet* → *New pipeline* → sample **Orders — week 1**.
   Show what Inlet found on its own: title rows and the Grand Total row removed, ₹ amounts detected as
   decimals, a phone number Excel turned into `9.87654E+09`, ambiguous dates read as DD/MM.
   Name it *Weekly orders* → **Create table** → the column-matching wires and the dry run → **Load into MySQL**.
   Result: **58 new, 2 set aside, 1 repeated row merged**. Open *Show the SQL*.
2. **Idempotency** — load week 1 again. Inlet warns it was already loaded; load anyway →
   **0 inserted, 0 updated, 58 unchanged**. Nothing duplicated.
3. **Schema drift + automation** — open the pipeline page, copy the inbox folder path, and in Finder
   copy `samples/orders_week2.csv` into it. Within ~5 seconds the dashboard refreshes by itself:
   renamed columns (*Phone*, *Cust. Name*, *Amount (₹)*) were matched by synonym and **learned**
   (rules version 2), new date format handled, 50 new orders inserted, **6 updated** (status changed),
   9 unchanged.
4. **Quarantine** — load **Orders — week 3 (messy)**: semicolons + Windows encoding are detected;
   5 broken rows (quantity "two", missing IDs, 31/02/2026, bad email) are set aside with reasons,
   25 good rows load. **Download rows to fix (.csv)**.
5. **Undo** — on that run, **Undo run** → the 25 rows disappear. (Undoing week 2 also restores the
   6 orders it changed back to their old status, from the `__history` table.)
6. **Lineage** — *Browse table*: every row shows the file and line it came from.
7. **Same engine, other domains** — create pipelines from *Biometric attendance* (tick Unique key on
   both `emp_code` and `date`; leading zeros like `00123` are kept; 24h and AM/PM times both parse)
   and *Student marks* (`AB` for absent is flagged before loading).

---

## 3. How it works

```
file (upload, or dropped in data/inbox/<pipeline>/)
  → EXTRACT    detect encoding + separator, find the real header, drop titles/blank/total rows
  → MATCH      pair contract columns with file headers: exact → remembered → synonym → similar spelling
  → TRANSFORM  clean by type: ₹1,23,456.50 → 123456.50 · +91 98765-43210 → 9876543210 · 03/04/2026 → 2026-04-03
  → VALIDATE   required / type / length rules → bad rows to quarantine with reasons
  → STAGE      bulk insert valid rows into a TEMPORARY table (1,000 per batch)
  → MERGE      ONE transaction: copy old versions to __history, UPDATE changed rows, INSERT new rows
  → RECORD     run log: counts, notes, file SHA-256, the SQL executed
```

**Idempotent loads.** Each row gets `_row_key` = SHA-256 of its unique-key values (or of the whole row if
no key is chosen) with a `UNIQUE` index, and `_row_hash` = SHA-256 of all values. New key → INSERT;
same key, different hash → UPDATE; same hash → untouched. Values are fingerprinted *after* cleaning, so
`₹1,299.00` and `1299` are the same value and a format change never creates a duplicate.

**Undo.** Before a run updates rows, their old versions are copied to `<table>__history`. Undo deletes
rows stamped with that run's `_run_id` and re-inserts the saved versions. Only the newest run can be
undone (like Ctrl+Z), which keeps history consistent.

**Safe SQL.** Every value is sent as a `%s` parameter. Table/column names can't be parameters in MySQL,
so `sqlgen.q()` only accepts `[a-z_][a-z0-9_]*` and wraps names in backticks.

### Databases

* `inlet_meta` — the app's own state: `pipelines`, `contracts` (versioned JSON rules), `runs`,
  `quarantine`, and the view `pipeline_stats`.
* `inlet_data` — one table per pipeline (plus `<table>__history`). Every row carries lineage columns:
  `_row_key, _row_hash, _run_id, _source_file, _source_line, _loaded_at`.

### Code map

| File | Role |
|---|---|
| `app/engine/extract.py` | E — encoding, delimiter, header/footer detection |
| `app/engine/profile.py` | Guess column types from a sample (rule-based, with confidence %) |
| `app/engine/clean.py` | T — parsers for numbers, ₹, dates, times, phones, emails, yes/no |
| `app/engine/contract.py` | Match renamed headers; learn aliases |
| `app/engine/sqlgen.py` | All SQL text: CREATE TABLE, staging, merge, undo |
| `app/engine/runner.py` | L — check (dry run), execute in one transaction, quarantine, undo, inbox |
| `app/watcher.py` | Automation — background thread polling inbox folders every 4 s |
| `app/main.py` | Web routes (FastAPI): `/` home, `/app` dashboard, `/api/demo` live demo |
| `app/templates/home.html`, `static/home.css`, `static/home.js` | Home page: 3D canvas hero, mess dial, animated scenes |
| `app/templates/`, `static/style.css`, `static/app.js` | App UI, column-matching wires, run bar, spotlight tour |
| `app/schema.sql` | Meta tables + view |
| `tests/test_engine.py` | Unit tests + full end-to-end story |

### Design

Home page and app follow Liveblocks and Ponder: pure black canvas, Geist 500 two-tone headlines
(white line, grey line), pill buttons, soft grainy blue glows, labelled live cursors, tabbed animated
scenes, hairline bento grids and a FAQ. Motion ideas (3D point clouds, a hardware knob, construction-line
lettering) come from recent.design. Rule: one visual and one idea per section, as little text as
possible. Help is interactive, not written: a spotlight tour on each screen (replay with *Show me
around*) and pulsing hint dots that explain a control on hover. Everything is plain CSS and canvas —
no front-end libraries.

**Design tokens.** `app/static/tokens.css` is the single source for colour, type, radii, spacing and
motion on both `/` and `/app`: warm obsidian surfaces (`#101010` / `#161514` / `#1d1a18`), an ink ramp
that passes WCAG AA (`#eeeeee`, `#b8b3b0`, `#8a8380`), and two data signals only — green `#a0ca92`
(clean / loaded) and orange `#ee6018` (needs attention). Every interactive element shares one
`:focus-visible` ring, animations use only `transform`/`opacity`, and `prefers-reduced-motion` is
honoured in CSS and JS. Static files are versioned (`?v=…`) so browsers never show a stale copy.

### Deliberately not included (future work)

Excel/Google Sheets sources, email ingestion, alerts, multi-user login, other databases, and AI-assisted
column matching trained on the aliases users confirm. AI is kept out of the loading path on purpose:
the same file must always produce the same result.
