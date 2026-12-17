"""Remove roles whose posting asks for 5+ years as the minimum (3-6 years is fine). Only open rows (no status or 'To do...'): anything applied to,
emailed or replied to stays. Removed rows are saved to tab 'removed_5plus_years' first. Dry run by default; `apply` rewrites sheet1."""
import json, os, re, sys, collections
import gspread
from google.oauth2.service_account import Credentials
from roles import too_senior, year_mentions, wrong_level

apply = len(sys.argv) > 1 and sys.argv[1] == "apply"
MODE = os.getenv("REMOVE_MODE", "level")             # level = wrong seniority by title; years = also 5+ years
sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
     scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
ws = sp.sheet1
rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]]
keep, drop = [], []
for r in rows[1:]:
    r = (r + [""] * len(h))[:len(h)]
    st = g(r, "status")
    open_ = (not st) or st.startswith("To do")
    title = g(r, "text").split("|")[0] if g(r, "source") != "LinkedIn post" else g(r, "text")[:160]
    sz = re.search(r"\d+", g(r, "company_size") or "")
    small = bool(sz) and 0 < int(sz.group(0)) < int(os.getenv("MIN_COMPANY_SIZE", "50"))     # a KNOWN size below the minimum; unknown sizes stay
    if open_ and ((MODE == "size" and small) or (MODE != "size" and (wrong_level(title) or (MODE == "years" and too_senior(g(r, "text")[:8000]))))):
        drop.append(r)
    else:
        keep.append(r)
print("RM rows:", len(rows) - 1, "| to remove (open rows):", len(drop), "| kept:", len(keep))
print("RM by source:", collections.Counter(g(r, "source") for r in drop).most_common(6))
for r in drop[:8]:
    print("RM|", g(r, "company")[:20], "|", g(r, "text").split("|")[0][:45], "|", title[:60])
if not apply or not drop:
    sys.exit(0)
try:
    t = sp.worksheet("removed_small_company" if MODE == "size" else "removed_wrong_level" if MODE == "level" else "removed_5plus_years")
except Exception:
    t = sp.add_worksheet("removed_small_company" if MODE == "size" else "removed_wrong_level" if MODE == "level" else "removed_5plus_years", len(drop) + 200, len(h)); t.update(range_name="A1", values=[h])
t.append_rows(drop, value_input_option="RAW")
ws.update(range_name="A1", values=[h] + keep, value_input_option="RAW")
n = len(keep) + 1
ws.batch_clear([f"A{n + 1}:AA{max(ws.row_count, n + 1)}"])
print("RM done: removed", len(drop), "rows (saved in tab removed_5plus_years); sheet now", len(keep), "roles")
