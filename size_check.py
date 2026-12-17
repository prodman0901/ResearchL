import json, os, re, collections
import gspread
from google.oauth2.service_account import Credentials
sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
     scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
rows = sp.sheet1.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]]
def rng(s):
    nums = [int(x.replace(",", "")) for x in re.findall(r"\d[\d,]*", s or "")]
    if not nums: return None
    return (nums[0], nums[1]) if len(nums) > 1 else (nums[0], nums[0])
sizes = collections.Counter(); inrange = []; unknown = 0
for r in rows[1:]:
    s = g(r, "company_size")
    v = rng(s)
    if not v: unknown += 1; continue
    lo, hi = v
    mid = (lo + hi) / 2
    if 50 <= mid <= 100 or (lo >= 50 and hi <= 100):
        inrange.append(r)
    sizes["<50" if hi < 50 else "50-100" if (50 <= mid <= 100) else "100-300" if mid <= 300 else "300+"] += 1
comp = collections.Counter(g(r, "company") for r in inrange)
op = [r for r in inrange if (g(r, "status") or "To do").startswith("To do")]
print("SZ roles with a size value:", len(rows) - 1 - unknown, "| no size yet:", unknown)
print("SZ by size band (roles):", dict(sizes))
print("SZ roles at 50-100 employee companies:", len(inrange), "| companies:", len(comp), "| open:", len(op), "| India:", sum(1 for r in inrange if g(r, "country") == "India"), "| with email:", sum(1 for r in inrange if g(r, "emails").strip()))
print("SZ example size strings:", collections.Counter(g(r, "company_size") for r in inrange).most_common(5))
for c, n in comp.most_common(25): print("SZ|", n, "|", c)
