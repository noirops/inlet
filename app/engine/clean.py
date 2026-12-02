"""
clean.py — turn messy text cells into clean, typed values.

Every parser takes the raw text of one cell and returns a tuple:
    (value, error)
`error` is None when parsing worked, otherwise a short human-readable reason.
Nothing here touches the database — these are plain, testable Python functions.
"""
import re
from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

# Text that people type when a value is missing.
NULL_TOKENS = {
    "", "na", "n/a", "n.a.", "nil", "null", "none", "-", "--", "—", "#n/a",
    "not available", "nan", "not applicable",
}

# Accepted date formats, in priority order. Day-first comes before month-first
# because Indian files write 03/04/2026 to mean 3 April.
DATE_FORMATS = [
    "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y",
    "%d-%b-%Y", "%d %b %Y", "%d-%b-%y", "%d %B %Y", "%d-%B-%Y",
    "%b %d, %Y", "%B %d, %Y", "%Y/%m/%d", "%d/%m/%y", "%d-%m-%y",
    "%m/%d/%Y", "%m-%d-%Y",
]
TIME_FORMATS = ["%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M:%S %p", "%I:%M%p", "%I.%M %p"]
DATETIME_FORMATS = (
    [f"{d} {t}" for d in DATE_FORMATS for t in TIME_FORMATS]
    + ["%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"]
)

TRUE_TOKENS = {"true", "yes", "y", "t"}
FALSE_TOKENS = {"false", "no", "n", "f"}

CURRENCY_RE = re.compile(r"(₹|rs\.?|inr|\$)", re.IGNORECASE)
SCI_RE = re.compile(r"^-?\d+(\.\d+)?e[+-]?\d+$", re.IGNORECASE)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.IGNORECASE)
INT_RE = re.compile(r"^-?\d+$")
DEC_RE = re.compile(r"^-?\d+(\.\d+)?$")


def is_null(raw) -> bool:
    return raw is None or raw.strip().lower() in NULL_TOKENS


def clean_text(raw: str) -> str:
    """Trim and collapse repeated spaces: '  Arpit   Singh ' -> 'Arpit Singh'."""
    return re.sub(r"\s+", " ", raw).strip()


def number_text(raw: str) -> str:
    """Strip currency, grouping commas (Indian 1,23,456 or Western 123,456),
    spaces and percent signs. '(1,200.50)' becomes '-1200.50'."""
    s = raw.strip()
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative, s = True, s[1:-1]
    s = CURRENCY_RE.sub("", s)
    s = s.replace(",", "").replace(" ", "").replace(" ", "").rstrip("%")
    if s.startswith("-"):
        negative, s = not negative, s[1:]
    return ("-" + s) if negative and s else s


def parse_integer(raw):
    s = number_text(raw)
    if SCI_RE.match(s):
        return None, f"'{raw}' is in scientific notation (Excel may have changed it)"
    if INT_RE.match(s):
        return int(s), None
    if re.match(r"^-?\d+\.0+$", s):          # Excel likes to write 12 as 12.0
        return int(s.split(".")[0]), None
    return None, f"'{raw}' is not a whole number"


def parse_decimal(raw, scale=2):
    s = number_text(raw)
    if not (DEC_RE.match(s) or SCI_RE.match(s)):
        return None, f"'{raw}' is not a number"
    try:
        value = Decimal(s).quantize(Decimal(1).scaleb(-scale), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return None, f"'{raw}' is not a number"
    if abs(value) >= Decimal(10) ** (15 - scale):
        return None, f"'{raw}' is too large"
    return value, None


def try_formats(raw: str, formats):
    """Return (parsed datetime, format that worked) or (None, None)."""
    s = clean_text(raw)
    for fmt in formats:
        try:
            return datetime.strptime(s, fmt), fmt
        except ValueError:
            continue
    return None, None


def parse_date(raw, formats=None):
    """Try the contract's known formats first, then every format we know.
    Returns ((date, format_used), error)."""
    for fmt_list in (formats or [], DATE_FORMATS):
        dt, fmt = try_formats(raw, fmt_list)
        if dt:
            if not 1900 <= dt.year <= 2100:
                return None, f"'{raw}' has an unlikely year"
            return (dt.date(), fmt), None
    return None, f"'{raw}' isn't a real date"


def parse_datetime(raw, formats=None):
    for fmt_list in (formats or [], DATETIME_FORMATS):
        dt, fmt = try_formats(raw, fmt_list)
        if dt:
            return (dt, fmt), None
    return None, f"'{raw}' isn't a real date-time"


def parse_time(raw):
    dt, _ = try_formats(raw.upper(), TIME_FORMATS)
    if dt:
        return dt.time(), None
    return None, f"'{raw}' is not a time"


def parse_boolean(raw):
    s = raw.strip().lower()
    if s in TRUE_TOKENS or s == "1":
        return True, None
    if s in FALSE_TOKENS or s == "0":
        return False, None
    return None, f"'{raw}' is not yes/no"


def parse_email(raw):
    s = raw.strip().lower()
    if EMAIL_RE.match(s):
        return s, None
    return None, f"'{raw}' isn't a valid email"


def parse_phone(raw):
    """Indian mobile numbers -> 10 digits. Accepts +91, 0091, 0 prefixes,
    spaces and dashes. Rejects Excel's '9.87654E+09' (digits are lost)."""
    s = raw.strip()
    if SCI_RE.match(s):
        return None, f"'{raw}' — Excel turned it into scientific notation"
    digits = re.sub(r"\D", "", s)
    if len(digits) == 14 and digits.startswith("0091"):
        digits = digits[4:]
    elif len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if re.fullmatch(r"[6-9]\d{9}", digits):
        return digits, None
    return None, f"'{raw}' isn't a 10-digit mobile"


def parse_value(raw: str, col: dict):
    """Parse one cell according to a contract column. Returns (value, error, meta)
    where meta is the date format used (so we can notice format changes)."""
    kind = col["type"]
    if kind == "integer":
        v, e = parse_integer(raw)
    elif kind == "decimal":
        v, e = parse_decimal(raw, col.get("scale") or 2)
    elif kind == "date":
        r, e = parse_date(raw, col.get("formats"))
        if r:
            return r[0], None, r[1]
        v = None
    elif kind == "datetime":
        r, e = parse_datetime(raw, col.get("formats"))
        if r:
            return r[0], None, r[1]
        v = None
    elif kind == "time":
        v, e = parse_time(raw)
    elif kind == "boolean":
        v, e = parse_boolean(raw)
    elif kind == "email":
        v, e = parse_email(raw)
    elif kind == "phone":
        v, e = parse_phone(raw)
    else:  # text
        v, e = clean_text(raw), None
        limit = col.get("max_length")
        if limit and len(v) > limit:
            v, e = None, f"text is {len(v)} characters, the limit is {limit}"
    return v, e, None


def canonical(value) -> str:
    """A stable text form of a typed value, used for fingerprints.
    '₹1,200' and 'Rs. 1200.00' both become '1200.00', so a format change
    in the file never creates a duplicate row."""
    if value is None:
        return "\x00"
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, bool):
        return "1" if value else "0"
    return str(value)
