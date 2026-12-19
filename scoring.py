"""Fit score for every job listing in the sheet: does the company have 300+ people, and can the role pay 35+ LPA?

Columns written (main sheet):  company_size  (estimated employees)   pay_lpa  (e.g. '35-50 stated' or '~30-45 est.')   fit_score (0-100)

- Pay: read from the listing when it states one (LPA / lakh / CTC / a yearly amount in a currency). Otherwise estimated by the model
  from the company, title, seniority and place, and labelled 'est.'.
- Company size: estimated by the model from the company name (it knows established companies; for a company it does not know it says
  so and the size stays blank). Cached per company in the 'company_info' tab, so each company is asked about once.
- These are estimates. The columns are labelled so a guess is never mistaken for a fact. Score 100 = a large company that states
  or very likely pays 35+ LPA.

  python scoring.py --sheet      fill the three columns for rows that have none (sizes first, then pay and score)
"""
import re, argparse, json, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor

MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
USAGE = {"in": 0, "out": 0}
USD_INR, EUR_INR, GBP_INR = 88, 96, 112
TARGET_SIZE, TARGET_LPA = 300, 35


# ---------- pay stated in the listing ----------
_NUM = r"(\d{1,3}(?:,\d{2,3})*(?:\.\d+)?|\d+(?:\.\d+)?)"
_LPA = re.compile(_NUM + r"\s*(?:-|to|–)\s*" + _NUM + r"\s*(?:lpa|lakhs?|lacs?|l\b|lakh per annum|lac per annum)|" + _NUM + r"\s*(?:lpa|lakhs?\s*(?:per annum|pa|p\.a\.)|lacs?\s*(?:per annum|pa)|l\s*pa)\b", re.I)
_RS = re.compile(r"(?:₹|rs\.?|inr)\s*" + _NUM + r"\s*(?:-|to|–)?\s*(?:" + _NUM + r")?\s*(lpa|lakhs?|lacs?|l\b|cr(?:ore)?s?)?", re.I)
_CCY = re.compile(r"(\$|usd|us\$|£|gbp|€|eur)\s?" + _NUM + r"\s*(k|m)?\s*(?:-|to|–)?\s*(?:(?:\$|usd|£|€)?\s?" + _NUM + r"\s*(k|m)?)?\s*(?:/|per)?\s*(yr|year|annum|pa|p\.a\.|annually)?", re.I)


def _f(x):
    return float(str(x).replace(",", ""))


def parse_pay(text):
    """(low, high) in LPA if the text states a yearly pay, else None."""
    t = (text or "")[:4000].replace("−", "-")
    m = re.search(_NUM + r"\s*(?:-|to|–)\s*" + _NUM + r"\s*(?:lpa|lakhs?|lacs?)\b", t, re.I)
    if m:
        lo, hi = _f(m.group(1)), _f(m.group(2))
        if 3 <= lo <= hi <= 500:
            return lo, hi
    m = re.search(_NUM + r"\s*\+?\s*(?:lpa|lakhs?\s*(?:per annum|pa|p\.a\.)|lacs?\s*(?:per annum|pa))", t, re.I) or re.search(r"(?:ctc|salary|compensation)[^.\n]{0,25}?" + _NUM + r"\s*(?:lakhs?|lacs?|lpa)", t, re.I)
    if m:
        v = _f(m.group(1))
        if 3 <= v <= 500:
            return v, v
    m = re.search(r"(?:₹|rs\.?|inr)\s*" + _NUM + r"\s*(?:-|to|–)\s*(?:₹|rs\.?|inr)?\s*" + _NUM + r"\s*(lpa|lakhs?|lacs?|cr(?:ore)?s?)\b", t, re.I)
    if m:
        k = 100 if m.group(3).lower().startswith("cr") else 1
        lo, hi = _f(m.group(1)) * k, _f(m.group(2)) * k
        if 3 <= lo <= hi <= 1000:
            return lo, hi
    m = re.search(r"(?:₹|rs\.?|inr)\s*" + _NUM + r"\s*(?:lakhs?|lacs?|lpa)\b", t, re.I)
    if m and 3 <= _f(m.group(1)) <= 500:
        return _f(m.group(1)), _f(m.group(1))
    for m in _CCY.finditer(t):                      # yearly pay in a foreign currency (needs a yearly marker or a clear 5-6 digit amount)
        fx = {"$": USD_INR, "usd": USD_INR, "us$": USD_INR, "£": GBP_INR, "gbp": GBP_INR, "€": EUR_INR, "eur": EUR_INR}[m.group(1).lower()]
        def val(n, u):
            v = _f(n) * (1000 if (u or "").lower() == "k" else 1_000_000 if (u or "").lower() == "m" else 1)
            return v
        lo = val(m.group(2), m.group(3)); hi = val(m.group(4), m.group(5)) if m.group(4) else lo
        yearly = bool(m.group(6)) or lo >= 30000
        if yearly and 20000 <= lo <= hi <= 2_000_000:
            return round(lo * fx / 1e5, 1), round(hi * fx / 1e5, 1)
    return None


# ---------- the score ----------
def score(size, lo, hi, stated):
    """0-100: up to 50 for company size, up to 50 for pay. Unknowns score a neutral 15 so they neither win nor vanish."""
    if size is None:
        s = 15
    else:
        s = 50 if size >= 1000 else 45 if size >= TARGET_SIZE else 20 if size >= 100 else 5
    if lo is None:
        p = 15
    else:
        p = 50 if lo >= TARGET_LPA else 35 if hi >= TARGET_LPA else 20 if hi >= 28 else 8
        if not stated:
            p = round(p * 0.85)
    return s + p


# ---------- the model ----------
def _chat(system, user):
    from openai import OpenAI
    r = OpenAI(api_key=os.environ["OPENAI_API_KEY"]).chat.completions.create(
        model=MODEL, temperature=0, response_format={"type": "json_object"},
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    u = getattr(r, "usage", None)
    if u:
        USAGE["in"] += u.prompt_tokens; USAGE["out"] += u.completion_tokens
    return json.loads(r.choices[0].message.content)


SIZE_SYS = """For each company name, estimate its current total number of employees worldwide (an integer) if you recognise the company.
If you do not recognise it or are not reasonably sure, use null. Never guess for obscure or tiny companies.
Return JSON {"sizes": {"<name exactly as given>": <integer or null>, ...}}."""

PAY_SYS = """For each job listing estimate the typical total yearly pay (fixed + variable, CTC) in INR lakh per annum (LPA) for THAT role at THAT company
in the listed location (convert other currencies at about 1 USD = 88 INR). Use company size and seniority: in India a Product Manager at a
large or well-funded company is roughly 25-45 LPA, a Senior PM 40-70, a Group/Lead PM or Director 60-120+, early-stage startups pay less;
big technology companies pay well above these. Give a realistic range. If you cannot judge, use null.
Return JSON {"pay": {"<id>": [low, high] or null, ...}}."""


def board_size(name, role_count=0):
    """Employees without a model: a company's open jobs on its public Greenhouse/Lever/Ashby board are about 10% of its headcount
    (about 8-12%), so jobs x 10. With no public board, a company with many roles in our sheet is large. None = unknown."""
    try:
        import sources
        _, a, t = sources.find_board(name)
        if a:
            d = sources.get_json(sources.BOARD_URLS[a].format(t))
            n = len(d.get("jobs", [])) if isinstance(d, dict) else len(d) if isinstance(d, list) else 0
            if n:
                return int(min(max(n * 10, 20), 20000))
    except Exception:
        pass
    return 1000 if role_count >= 12 else None


def pay_free(title, size, location):
    """Typical INR LPA range by level, company size and place, from the usual Indian PM pay bands (stated pay always wins: see parse_pay)."""
    loc = (location or "").lower()
    if loc and not re.search(r"india|bengaluru|bangalore|mumbai|delhi|gurugram|gurgaon|noida|hyderabad|pune|chennai|kolkata|ahmedabad|remote", loc):
        return None                                   # other countries: leave neutral rather than guess
    senior = bool(re.search(r"senior|sr\.?|lead|staff|principal|group", title or "", re.I))
    big = (size or 0) >= 1000; mid = (size or 0) >= 300; small = 0 < (size or 0) < 100
    if senior:
        return (40, 70) if big else (35, 60) if mid else (25, 40) if small else (30, 50)
    return (28, 45) if big else (25, 40) if mid else (15, 28) if small else (20, 32)


def company_sizes(sp, names, ask=None):
    """{lowercase name: employees or None}; cached in the company_info tab."""
    counts = {}
    for n in names:
        counts[n] = counts.get(n, 0) + 1
    use_model = bool(ask or os.environ.get("OPENAI_API_KEY"))
    ask = ask or _chat
    try:
        tab = sp.worksheet("company_info")
    except Exception:
        tab = sp.add_worksheet("company_info", 5000, 3)
        tab.update(range_name="A1", values=[["company", "employees_est", "checked"]])
    known = {}
    for r in tab.get_all_values()[1:]:
        if r and r[0]:
            known[r[0].lower()] = int(r[1]) if len(r) > 1 and r[1].strip().isdigit() else None
    todo = [n for n in dict.fromkeys(names) if n.lower() not in known]
    new = []
    for i in range(0, len(todo) if use_model else 0, 40):
        chunk = todo[i:i + 40]
        try:
            got = ask(SIZE_SYS, "\n".join(chunk)).get("sizes", {})
        except Exception as e:
            print(f"[warn] size lookup: {e}", file=sys.stderr)
            if re.search(r"insufficient_quota|no credits|billing", str(e)):
                break
            continue
        for n in chunk:
            v = got.get(n)
            v = int(v) if isinstance(v, (int, float)) and v > 0 else None
            known[n.lower()] = v
            new.append([n, v if v else "", time.strftime("%Y-%m-%d")])
    left = [n for n in todo if n.lower() not in known]
    if left:                                          # no model (or no credit): public job-board counts
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(8) as ex:
            got = list(ex.map(lambda n: board_size(n, counts.get(n, 0)), left[:400]))
        for n, v in zip(left[:400], got):
            known[n.lower()] = v
            new.append([n, v if v else "", time.strftime("%Y-%m-%d"), "board-count"])
    if new:
        tab.append_rows(new, value_input_option="RAW", insert_data_option="INSERT_ROWS")
    print(f"company sizes: {len(todo)} looked up, {sum(1 for n in todo if known.get(n.lower()))} recognised")
    return known


def estimate_pay(items, ask=None):
    """items: [(id, company, size, title, location)] -> {id: (lo, hi)}."""
    use_model = bool(ask or os.environ.get("OPENAI_API_KEY"))
    ask = ask or _chat
    out = {}
    for i in range(0, len(items) if use_model else 0, 20):
        chunk = items[i:i + 20]
        user = "\n".join(f'{id}: {t} at {c} (about {s if s else "unknown"} employees) | {loc or "location not stated"}' for id, c, s, t, loc in chunk)
        try:
            got = ask(PAY_SYS, user).get("pay", {})
        except Exception as e:
            print(f"[warn] pay estimate: {e}", file=sys.stderr)
            if re.search(r"insufficient_quota|no credits|billing", str(e)):
                break
            continue
        for id, *_ in chunk:
            v = got.get(str(id))
            if isinstance(v, list) and len(v) == 2 and all(isinstance(x, (int, float)) for x in v) and 3 <= v[0] <= v[1] <= 1000:
                out[id] = (float(v[0]), float(v[1]))
    for id, c, size, title, loc in items:             # whatever the model did not answer: the pay bands
        if id not in out:
            v = pay_free(title, size, loc)
            if v:
                out[id] = (float(v[0]), float(v[1]))
    return out


def fmt(lo, hi, stated):
    r = f"{lo:g}" if lo == hi else f"{lo:g}-{hi:g}"
    return f"{r} stated" if stated else f"~{r} est."


def run_sheet(budget_min=150, workers=4, sizes_only=False):
    import tracker
    from gspread.utils import rowcol_to_a1
    ws = tracker.open_sheet()
    sp = ws.spreadsheet
    rows = ws.get_all_values()
    head = rows[0]
    col = {h: i for i, h in enumerate(head)}
    c_size, c_pay, c_fit, c_co = col["company_size"], col["pay_lpa"], col["fit_score"], col["company"]
    deadline = time.time() + budget_min * 60
    rows = [r + [""] * (len(head) - len(r)) for r in rows[1:]]
    # 1) company size for every company in the sheet
    sizes = company_sizes(sp, [r[c_co].strip() for r in rows if r[c_co].strip()])
    data = []
    for n, r in enumerate(rows, start=2):
        co = r[c_co].strip().lower()
        if co and not r[c_size].strip() and sizes.get(co):
            data.append({"range": rowcol_to_a1(n, c_size + 1), "values": [[sizes[co]]]}); r[c_size] = str(sizes[co])
    for i in range(0, len(data), 500):
        ws.batch_update(data[i:i + 500], value_input_option="RAW")
    print(f"company_size written for {len(data)} rows")
    if sizes_only:
        return
    # 2) pay (stated, else estimated) and the score, PM roles first
    todo = [(n, r) for n, r in enumerate(rows, start=2) if not r[c_fit].strip() and r[col["text"]].strip()]
    todo.sort(key=lambda x: x[1][col["role_type"]] not in ("PM", "Senior/Lead PM"))
    print(f"{len(todo)} rows to score")
    for s in range(0, len(todo), 200):
        if time.time() > deadline:
            print("time budget used up; the next run continues"); break
        chunk, upd, need = todo[s:s + 200], {}, []
        for n, r in chunk:
            p = parse_pay(r[col["text"]])
            if p:
                upd[n] = (p[0], p[1], True)
            else:
                first = r[col["text"]].split("\n")[0].split("|")
                need.append((n, r[c_co] or "unknown company", int(r[c_size]) if r[c_size].strip().isdigit() else None,
                             first[0].strip()[:100], first[-1].strip()[:60] if len(first) > 2 else ""))
        batches = [need[i:i + 100] for i in range(0, len(need), 100)]
        with ThreadPoolExecutor(workers) as ex:
            for got in ex.map(estimate_pay, batches):
                for n, (lo, hi) in got.items():
                    upd[n] = (lo, hi, False)
        data = []
        for n, r in chunk:
            size = int(r[c_size]) if r[c_size].strip().isdigit() else None
            lo, hi, stated = upd.get(n, (None, None, False))
            data.append({"range": f"{rowcol_to_a1(n, c_fit + 1)}", "values": [[score(size, lo, hi, stated)]]})
            data.append({"range": f"{rowcol_to_a1(n, c_pay + 1)}", "values": [[fmt(lo, hi, stated) if lo is not None else ""]]})
        for i in range(0, len(data), 500):
            ws.batch_update(data[i:i + 500], value_input_option="RAW")
        usd = (USAGE["in"] * 0.15 + USAGE["out"] * 0.60) / 1e6
        print(f"scored {min(s + 200, len(todo))}/{len(todo)} (OpenAI ~${usd:.2f})", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--sheet", action="store_true"); ap.add_argument("--budget-min", type=int, default=150)
    ap.add_argument("--sizes-only", action="store_true")
    a = ap.parse_args()
    if a.sheet:
        run_sheet(a.budget_min, sizes_only=a.sizes_only)
