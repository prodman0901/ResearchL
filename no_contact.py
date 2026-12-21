"""Read-only: unique companies for India roles in Sheet1, split by whether we hold any contact (email / phone on any of their rows, or in company_contacts)."""
import re, collections, tracker
sp = tracker.open_sheet().spreadsheet
ws = sp.sheet1; rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
print("NOC columns:", h)
g = lambda r, c: (r + [""] * len(h))[ix[c]].strip() if c in ix else ""
norm = lambda s: re.sub(r"[^a-z0-9]", "", re.sub(r"\b(pvt|private|ltd|limited|inc|llp|technologies|technology|india|solutions)\b", "", s.lower()))
inda = [r for r in rows[1:] if g(r, "company") and re.search(r"india", g(r, "country"), re.I)]
comp_rows = collections.defaultdict(list)
for r in inda: comp_rows[norm(g(r, "company"))].append(r)
extra = set()
try:
    cc = sp.worksheet("company_contacts").get_all_values()
    for r in cc[1:]:
        if any("@" in x or re.search(r"\d{8,}", x) for x in r[1:]): extra.add(norm(r[0]))
except Exception as e:
    print("NOC company_contacts unreadable", type(e).__name__)
has, none, names = 0, 0, []
for k, rs in comp_rows.items():
    if not k: continue
    contact = any(g(r, "emails") or g(r, "phones") for r in rs) or k in extra
    if contact: has += 1
    else: none += 1; names.append(g(rs[0], "company"))
print(f"NOC India rows with a company: {len(inda)} | unique companies: {has + none} | with a contact: {has} | WITHOUT any contact: {none}")
by = collections.Counter(g(r, "reach_via") or "(blank)" for rs in comp_rows.values() for r in rs[:1])
print("NOC no-contact companies by how we can reach them:", dict(collections.Counter(g(rs[0], "reach_via") or "(blank)" for k, rs in comp_rows.items() if k and norm(g(rs[0], "company")) in {norm(n) for n in names})))
open_ = [n for n in names if not re.search(r"^(confidential|stealth)", n, re.I)]
print("NOC sample no-contact:", "; ".join(sorted(open_)[:40]))
