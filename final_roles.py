"""Builds the tab 'final_product_roles': only open product roles (Product Manager / Senior PM / PM-2, product owner, AI product),
right level, no 5+ years minimum, not a known tiny company. Sorted India first, then remote/blank, then the rest, by fit score.
Rewritten from Sheet1 every run; Sheet1 itself is not touched."""
import json, os, re
import gspread
from google.oauth2.service_account import Credentials
from roles import wrong_level, too_senior, excluded

PRODUCT = re.compile(r"product manage|product\W+(?:\w+\W+){0,3}manager|product owner|\bPM-?2\b|\bGPM\b", re.I)
sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
     scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
rows = sp.sheet1.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]] if c in ix else ""
out = []
for r in rows[1:]:
    st = g(r, "status")
    if st and not st.startswith("To do"):
        continue                                           # applied, emailed, replied: not for applying again
    title = g(r, "text")[:160] if g(r, "source") == "LinkedIn post" else g(r, "text").split("|")[0]
    if not PRODUCT.search(title) or wrong_level(title) or excluded(title):
        continue
    if too_senior(g(r, "text")[:8000]):
        continue
    sz = re.search(r"\d+", g(r, "company_size") or "")
    if sz and 0 < int(sz.group(0)) < int(os.getenv("MIN_COMPANY_SIZE", "50")):
        continue
    if not (g(r, "apply_links") or g(r, "post_url")):
        continue
    out.append(r)

def region(r):
    c = (g(r, "country") or "").strip().lower()
    return 0 if c in ("india", "in") else 1 if not c or "remote" in c else 2
def fit(r):
    try: return -float(g(r, "fit_score") or 0)
    except ValueError: return 0
out.sort(key=lambda r: (region(r), fit(r)))
try:
    t = sp.worksheet("final_product_roles"); t.clear()
except gspread.WorksheetNotFound:
    t = sp.add_worksheet("final_product_roles", len(out) + 200, len(h))
t.resize(rows=len(out) + 50, cols=len(h))
t.update(range_name="A1", values=[h] + [(r + [""] * len(h))[:len(h)] for r in out], value_input_option="RAW")
t.freeze(rows=1)
print(f"final_product_roles: {len(out)} open product roles (of {len(rows)-1}); India {sum(1 for r in out if region(r)==0)}")
