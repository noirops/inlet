"""
make_samples.py — generates realistic, deliberately messy CSV files for demos and tests.

    .venv/bin/python scripts/make_samples.py

The same seed always produces the same files.
"""
import random
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "samples"
OUT.mkdir(exist_ok=True)
rng = random.Random(2026)

FIRST = ["Aarav", "Vivaan", "Aditya", "Ananya", "Diya", "Ishaan", "Kavya", "Rohan", "Saanvi", "Arjun",
         "Meera", "Kabir", "Riya", "Vihaan", "Priya", "Aryan", "Nisha", "Karan", "Simran", "Rahul"]
LAST = ["Sharma", "Verma", "Gupta", "Singh", "Patel", "Reddy", "Nair", "Iyer", "Mehta", "Kapoor",
        "Chopra", "Joshi", "Malhotra", "Bansal", "Agarwal"]
CITIES = ["Jalandhar", "Ludhiana", "Delhi", "Mumbai", "Bengaluru", "Pune", "Chandigarh", "Jaipur", "Lucknow", "Kochi"]
PRODUCTS = [("Wireless Earbuds", 1299), ("Cotton Kurta", 899), ("Steel Water Bottle", 449),
            ("Laptop Backpack", 1799), ("Smart Watch", 3499), ("Gaming Laptop", 124999),
            ("Yoga Mat", 699), ("LED Desk Lamp", 999), ("Bluetooth Speaker", 2499), ("Notebook Set", 249)]
STATUSES = ["Delivered", "Shipped", "Processing", "Cancelled"]


def indian(n: float) -> str:
    whole, frac = f"{n:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    if head:
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups) + "," + tail
    return f"{whole}.{frac}"


def phone_variants(digits: str) -> str:
    style = rng.randint(0, 4)
    return [f"+91 {digits[:5]} {digits[5:]}", f"{digits[:5]}-{digits[5:]}", "0" + digits,
            digits, f"91{digits}"][style]


def csv_line(cells, sep=","):
    out = []
    for c in cells:
        c = str(c)
        if sep in c or '"' in c:
            c = '"' + c.replace('"', '""') + '"'
        out.append(c)
    return sep.join(out)


# ─── E-commerce orders: one base set of orders, exported three times ───
orders = {}
start = date(2026, 3, 1)
for n in range(1001, 1141):
    first, last = rng.choice(FIRST), rng.choice(LAST)
    product, price = rng.choice(PRODUCTS)
    qty = rng.choice([1, 1, 1, 2, 2, 3])
    orders[n] = {
        "id": f"OD-{n}", "date": start + timedelta(days=(n - 1001) // 9),
        "name": f"{first} {last}", "phone": str(rng.randint(6, 9)) + "".join(str(rng.randint(0, 9)) for _ in range(9)),
        "email": f"{first.lower()}.{last.lower()}{rng.randint(1, 99)}@{rng.choice(['gmail.com', 'yahoo.in', 'outlook.com'])}",
        "city": rng.choice(CITIES), "product": product, "qty": qty, "price": price,
        "status": rng.choice(STATUSES[:3]),
    }

CHANGED_IN_WEEK2 = (1046, 1047, 1050, 1053, 1056, 1059)
for n in CHANGED_IN_WEEK2:
    orders[n]["status"] = "Shipped"                    # will be "Delivered" by next week's export

# Week 1: orders 1001-1060, report title on top, ₹ amounts, Grand Total row.
rows = ["ShopKart Seller Hub — Order Export (01 Mar 2026 to 07 Mar 2026)", "Generated on 08/03/2026 10:42", "",
        csv_line(["Order ID", "Order Date", "Customer Name", "Mobile No", "Email", "City", "Product", "Qty",
                  "Unit Price", "Total Amount", "Order Status"])]
total = 0
for n in range(1001, 1061):
    o = orders[n]
    name = o["name"] if n % 7 else "  " + o["name"].replace(" ", "   ") + " "
    phone = phone_variants(o["phone"])
    email = o["email"]
    city = o["city"] if n % 11 else "NA"
    if n == 1009:
        phone = "9.87654E+09"                           # Excel destroyed this number
    if n == 1023:
        email = "rahul.verma@gmail"                    # missing .com
    amount = o["qty"] * o["price"]
    total += amount
    line = csv_line([o["id"], o["date"].strftime("%d/%m/%Y"), name, phone, email, city, o["product"], o["qty"],
                     "₹" + indian(o["price"]), "₹" + indian(amount), o["status"]])
    rows.append(line)
    if n == 1015:
        rows.append(line)                              # the same order exported twice
rows += [csv_line(["", "", "", "", "", "", "", "", "Grand Total", "₹" + indian(total), ""]), ""]
(OUT / "orders_week1.csv").write_text("\n".join(rows), encoding="utf-8")

# Week 2: orders 1046-1110 (overlaps week 1), renamed columns, new column, ISO dates, Excel BOM.
for n in CHANGED_IN_WEEK2:
    orders[n]["status"] = "Delivered"                # status moved on since last week
rows = [csv_line(["Order ID", "Order Date", "Cust. Name", "Phone", "Email", "City", "Product", "Qty",
                  "Unit Price", "Amount (₹)", "Order Status", "Discount"])]
for n in range(1046, 1111):
    o = orders[n]
    amount = o["qty"] * o["price"]
    amt = f"Rs. {indian(amount)}" if n % 3 == 0 else f"{amount:.2f}"
    rows.append(csv_line([o["id"], o["date"].isoformat(), o["name"], o["phone"], o["email"], o["city"],
                          o["product"], o["qty"], f"{o['price']:.2f}", amt, o["status"], rng.choice(["0", "5%", "10%"])]))
(OUT / "orders_week2.csv").write_bytes(b"\xef\xbb\xbf" + "\r\n".join(rows).encode("utf-8"))

# Week 3: semicolons, Windows-1252 encoding, broken rows.
rows = [csv_line(["Order ID", "Order Date", "Customer Name", "Mobile No", "Email", "City", "Product", "Qty",
                  "Unit Price", "Total Amount", "Order Status"], ";")]
for n in range(1111, 1141):
    o = orders[n]
    name, oid, qty, d, email = o["name"], o["id"], str(o["qty"]), o["date"].strftime("%d/%m/%Y"), o["email"]
    if n == 1113: name = "André Fernandes"
    if n == 1117: qty = "two"
    if n in (1120, 1131): oid = ""
    if n == 1124: d = "31/02/2026"
    if n == 1128: email = "priya@@mail.com"
    if n == 1135: d = o["date"].strftime("%d-%b-%Y")
    amount = o["qty"] * o["price"]
    rows.append(csv_line([oid, d, name, o["phone"], email, o["city"], o["product"], qty,
                          f"Rs.{indian(o['price'])}", f"Rs.{indian(amount)}", o["status"]], ";"))
(OUT / "orders_week3_messy.csv").write_bytes("\r\n".join(rows).encode("cp1252"))

# ─── HR: biometric attendance ───
employees = [(f"{rng.randint(1, 999):05d}", f"{rng.choice(FIRST)} {rng.choice(LAST)}",
              rng.choice(["Sales", "Accounts", "Warehouse", "Support"])) for _ in range(8)]
rows = ["eSSL Biometric — Monthly Attendance Report, March 2026", "Branch: Phagwara", "",
        csv_line(["Emp Code", "Employee Name", "Department", "Date", "In Time", "Out Time", "Status", "Late"])]
for day in range(2, 14):
    d = date(2026, 3, day)
    if d.weekday() == 6:
        continue
    for code, name, dept in employees:
        r = rng.random()
        if r < 0.08:
            rows.append(csv_line([code, name, dept, d.strftime("%d-%m-%Y"), "--", "--", "A", "N"]))
            continue
        if r < 0.12:
            rows.append(csv_line([code, name, dept, d.strftime("%d-%m-%Y"), "--", "--", "L", "N"]))
            continue
        h, mnt = 9, rng.randint(0, 35)
        late = "Y" if mnt > 15 else "N"
        tin = f"{h:02d}:{mnt:02d}" if rng.random() < 0.6 else f"{h}:{mnt:02d} AM"
        oh, om = rng.choice([17, 18, 18, 19]), rng.randint(0, 59)
        tout = f"{oh}:{om:02d}" if rng.random() < 0.6 else f"{oh - 12}:{om:02d} PM"
        rows.append(csv_line([code, name, dept, d.strftime("%d-%m-%Y"), tin, tout, "P", late]))
(OUT / "attendance_march.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")

# ─── Education: student marks ───
rows = ["Department of Computer Science & Engineering", "Internal Marks — Semester 1 (2026)", "",
        csv_line(["Roll No", "Student Name", "Email", "Mobile", "DOB", "Python", "Maths", "DBMS", "Total", "Percentage"])]
sums = []
for i in range(40):
    first, last = rng.choice(FIRST), rng.choice(LAST)
    marks = [rng.randint(12, 30) for _ in range(3)]
    shown = [str(m) for m in marks]
    if i in (7, 22):
        shown[rng.randint(0, 2)] = "AB"                # absent
    total = sum(m for m, s in zip(marks, shown) if s != "AB")
    sums.append(total)
    dob = date(2007, 1, 1) + timedelta(days=rng.randint(0, 600))
    rows.append(csv_line([12601200 + i, f"{first} {last}", f"{first.lower()}.{12601200 + i}@lpu.in",
                          phone_variants(str(rng.randint(7, 9)) + "".join(str(rng.randint(0, 9)) for _ in range(9))),
                          dob.strftime("%d-%m-%Y"), *shown, total, f"{total / 90 * 100:.1f}%"]))
rows.append(csv_line(["Class Average", "", "", "", "", "", "", "", f"{sum(sums) / len(sums):.1f}", ""]))
(OUT / "cse_marks.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")

print("Wrote:", ", ".join(sorted(p.name for p in OUT.glob("*.csv"))))
