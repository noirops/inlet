"""
profile.py — look at a sample file and guess what each column is.

For every column we count how many values parse as each type and pick the
most specific type that fits at least 80% of the values. This is rule-based
on purpose: it is predictable, explainable and needs no internet or AI.
"""
import re
from collections import Counter

from . import clean

THRESHOLD = 0.8
PHONE_HINT = re.compile(r"phone|mobile|mob\b|contact|cell|whatsapp", re.I)
EMAIL_HINT = re.compile(r"e-?mail", re.I)
KEY_HINT = re.compile(r"(^|_)(id|no|code|number|roll|sku|uid)(_|$)")
SAMPLE_LIMIT = 2000

TYPE_LABELS = {
    "text": "Text", "integer": "Whole number", "decimal": "Decimal number",
    "date": "Date", "datetime": "Date & time", "time": "Time",
    "boolean": "Yes / No", "email": "Email", "phone": "Mobile number",
}


def to_identifier(header: str) -> str:
    """'Cust. Name (Full)' -> 'cust_name_full'. Safe for use as a MySQL column."""
    s = re.sub(r"[^a-z0-9]+", "_", header.lower()).strip("_")
    if not s:
        s = "column"
    if s[0].isdigit():
        s = "c_" + s
    return s[:60]


def share(values, parser) -> tuple:
    ok, bad = 0, []
    for v in values:
        result, err = parser(v)[:2]
        if err is None:
            ok += 1
        elif len(bad) < 3:
            bad.append(v)
    return (ok / len(values) if values else 0), bad


def date_formats_used(values, parser):
    counts = Counter()
    for v in values:
        r, err = parser(v)
        if r:
            counts[r[1]] += 1
    return [f for f, _ in counts.most_common()]


def infer_column(header: str, values: list) -> dict:
    """values = raw strings from the sample (nulls included)."""
    total = len(values)
    present = [v for v in values if not clean.is_null(v)][:SAMPLE_LIMIT]
    nulls = total - len([v for v in values if not clean.is_null(v)])
    info = {
        "header": header,
        "name": to_identifier(header),
        "null_pct": round(100 * nulls / total) if total else 0,
        "distinct": len(set(present)),
        # "nearly unique": an ID column where at most a few rows repeat (exported twice)
        "unique": nulls == 0 and total > 0 and len(set(present)) >= 0.95 * len(present),
        "samples": list(dict.fromkeys(present))[:4],
        "issues": [],
        "type": "text",
        "confidence": 100,
    }
    if not present:
        info["issues"].append("Empty in this file")
        info["max_length"] = 64
        return info

    lead_zero = [v for v in present if re.fullmatch(r"0\d+", v.strip())]
    sci = [v for v in present if clean.SCI_RE.match(v.strip())]
    if sci:
        info["issues"].append(f"{len(sci)} broken by Excel ({sci[0]})")

    candidates = []
    email_share, _ = share(present, clean.parse_email)
    phone_share, _ = share(present, clean.parse_phone)
    if email_share >= THRESHOLD or (EMAIL_HINT.search(header) and email_share >= 0.5):
        candidates.append(("email", email_share))
    if phone_share >= 0.95 or (PHONE_HINT.search(header) and phone_share >= 0.5):
        candidates.append(("phone", phone_share))

    lowered = {v.strip().lower() for v in present}
    if lowered <= (clean.TRUE_TOKENS | clean.FALSE_TOKENS) and len(lowered) <= 4:
        candidates.append(("boolean", 1.0))

    if not lead_zero:
        int_share, _ = share(present, clean.parse_integer)
        dec_share, _ = share(present, lambda v: clean.parse_decimal(v, 4))
        has_point = any("." in clean.number_text(v) for v in present)   # ₹1,299.00 is money, not a count
        if int_share >= THRESHOLD and not has_point:
            candidates.append(("integer", int_share))
        elif dec_share >= THRESHOLD:
            candidates.append(("decimal", dec_share))

    time_share, _ = share(present, clean.parse_time)
    date_share, _ = share(present, clean.parse_date)
    dt_share, _ = share(present, clean.parse_datetime)
    if time_share >= THRESHOLD:
        candidates.append(("time", time_share))
    if date_share >= THRESHOLD:
        candidates.append(("date", date_share))
    elif dt_share >= THRESHOLD:
        candidates.append(("datetime", dt_share))

    if candidates:
        kind, conf = candidates[0]
        info["type"], info["confidence"] = kind, round(conf * 100)
    if info["type"] in ("date", "datetime"):
        parser = clean.parse_date if info["type"] == "date" else clean.parse_datetime
        formats = date_formats_used(present, parser)
        info["formats"] = formats
        if len(formats) > 1:
            info["issues"].append("Mixed formats: " + ", ".join(pretty_format(f) for f in formats[:3]))
        if any(f.startswith("%d/%m") or f.startswith("%d-%m") or f.startswith("%d.%m") for f in formats):
            days = [clean.parse_date(v)[0] for v in present]
            if not any(d and d[0].day > 12 for d in days):
                info["issues"].append("03/04 read as DD/MM")
    if info["type"] == "decimal":
        decimals = [len(clean.number_text(v).split(".")[1]) for v in present
                    if "." in clean.number_text(v) and clean.DEC_RE.match(clean.number_text(v))]
        info["scale"] = min(max(decimals or [2]), 4) if decimals else 2
        info["scale"] = max(info["scale"], 2)
    if info["type"] == "text":
        longest = max(len(clean.clean_text(v)) for v in present)
        info["max_length"] = next((n for n in (32, 64, 128, 255) if n >= longest * 1.5), 2000)
        if lead_zero:
            info["issues"].append(f"Keeps leading zeros ({lead_zero[0]})")
    if info["confidence"] < 100 and info["type"] != "text":
        bad = round((100 - info["confidence"]) * len(present) / 100)
        info["issues"].append(f"{bad} won't fit → set aside")
    return info


def pretty_format(fmt: str) -> str:
    return (fmt.replace("%Y", "YYYY").replace("%y", "YY").replace("%m", "MM").replace("%d", "DD")
            .replace("%b", "Mon").replace("%B", "Month").replace("%H", "HH").replace("%I", "hh")
            .replace("%M", "mm").replace("%S", "ss").replace("%p", "AM/PM"))


def profile(extracted) -> list:
    columns = []
    used = set()
    for i, header in enumerate(extracted.headers):
        values = [cells[i] if i < len(cells) else "" for _, cells in extracted.rows]
        info = infer_column(header, values)
        base, n = info["name"], 2
        while info["name"] in used:
            info["name"] = f"{base}_{n}"
            n += 1
        used.add(info["name"])
        info["label"] = TYPE_LABELS[info["type"]]
        columns.append(info)
    # Suggest a unique key: the first id-like column whose values are all present and unique.
    for c in columns:
        c["suggest_key"] = False
    for c in columns:
        if c["unique"] and KEY_HINT.search(c["name"]) and c["type"] in ("text", "integer"):
            c["suggest_key"] = True
            break
    return columns
