"""
contract.py — the saved rules of a pipeline, and matching new files to them.

A contract is plain JSON stored in MySQL, e.g.
  {"columns": [{"name": "order_id", "source_header": "Order ID", "aliases": [],
                "type": "text", "required": true, "key": true, "max_length": 32}, ...]}

When a new file arrives its headers may have changed ("Mobile No" -> "Phone").
match_headers() pairs every contract column with the best header in the file:
  1. exact name or a remembered alias          -> 100%
  2. a known synonym (mobile = phone = contact) -> 95%
  3. similar spelling (difflib ratio)           -> the ratio
Confirmed pairings are saved as aliases, so the pipeline learns over time.
"""
import re
from difflib import SequenceMatcher

AUTO_ACCEPT = 0.85     # inbox runs accept a match at or above this score
SUGGEST = 0.6          # the review screen pre-selects matches at or above this

SYNONYMS = [
    {"phone", "mobile", "mobileno", "mobilenumber", "phoneno", "phonenumber", "contact",
     "contactno", "contactnumber", "cell", "whatsapp", "mob", "mobno", "cellno"},
    {"email", "emailid", "mail", "emailaddress", "mailid"},
    {"qty", "quantity", "units", "noofunits", "count"},
    {"amount", "amt", "totalamount", "netamount", "total", "ordervalue", "value"},
    {"price", "rate", "unitprice", "mrp", "sellingprice", "priceperunit"},
    {"customername", "custname", "customer", "clientname", "buyername", "buyer", "name"},
    {"employeeid", "empid", "empcode", "employeecode", "staffid", "empno", "employeeno"},
    {"employeename", "empname", "staffname", "name"},
    {"rollno", "rollnumber", "regno", "registrationno", "registrationnumber",
     "enrollmentno", "studentid", "regnumber"},
    {"studentname", "name", "fullname"},
    {"dob", "dateofbirth", "birthdate"},
    {"orderid", "orderno", "ordernumber", "orderref"},
    {"orderdate", "date", "dateoforder", "orderedon"},
    {"city", "town", "location"},
    {"pincode", "pin", "zipcode", "zip", "postalcode"},
    {"intime", "checkin", "punchin", "timein", "entrytime"},
    {"outtime", "checkout", "punchout", "timeout", "exittime"},
    {"product", "item", "productname", "itemname", "sku"},
    {"department", "dept", "branch"},
]


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def known_names(col: dict) -> set:
    names = {norm(col["name"]), norm(col.get("source_header", ""))}
    names |= {norm(a) for a in col.get("aliases", [])}
    return {n for n in names if n}


def score(col: dict, header: str):
    """How likely is `header` (from the new file) to be this contract column?"""
    h = norm(header)
    names = known_names(col)
    if h in names:
        aliases = {norm(a) for a in col.get("aliases", [])}
        return 1.0, "remembered" if h in aliases else "exact"
    for group in SYNONYMS:
        if h in group and names & group:
            return 0.95, "synonym"
    best = max(SequenceMatcher(None, h, n).ratio() for n in names)
    return round(best, 2), "similar spelling"


def match_headers(columns: list, headers: list) -> dict:
    """Returns {"mapping": {col_name: {"header", "score", "method"} | None},
                "new_headers": [headers not used by any column]}"""
    pairs = []
    for col in columns:
        for header in headers:
            s, method = score(col, header)
            if s >= SUGGEST:
                pairs.append((s, col["name"], header, method))
    pairs.sort(key=lambda p: -p[0])           # best matches claim headers first
    mapping = {c["name"]: None for c in columns}
    used = set()
    for s, name, header, method in pairs:
        if mapping[name] is None and header not in used:
            mapping[name] = {"header": header, "score": s, "method": method}
            used.add(header)
    return {"mapping": mapping, "new_headers": [h for h in headers if h not in used]}


def learn_aliases(contract: dict, chosen: dict) -> list:
    """Add confirmed header choices as aliases. Returns a list of change notes."""
    notes = []
    for col in contract["columns"]:
        header = chosen.get(col["name"])
        if header and norm(header) not in known_names(col):
            col.setdefault("aliases", []).append(header)
            notes.append(f"“{header}” → {col['name']}")
    return notes


def key_columns(contract: dict) -> list:
    return [c["name"] for c in contract["columns"] if c.get("key")]
