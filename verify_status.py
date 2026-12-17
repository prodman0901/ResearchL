import json, os, collections
import gspread
from google.oauth2.service_account import Credentials
sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
     scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
rows = sp.sheet1.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * 40)[ix[c]]
st = collections.Counter(g(r, "status").split(" (")[0][:26] for r in rows[1:])
log = [r for r in sp.worksheet("apply_log").get_all_values()[1:] if len(r) > 5 and r[4] == "applied"]
by_link = {}
for r in rows[1:]:
    for l in (g(r, "apply_links").split(",")[0].strip(), g(r, "post_url").strip()):
        if l: by_link.setdefault(l, []).append(r)
ok = bad = missing = 0; bad_ex = []
for r in log:
    rs = by_link.get(r[3])
    if not rs: missing += 1; continue
    if any(g(x, "status").startswith("Applied") for x in rs): ok += 1
    else: bad += 1; bad_ex.append((r[1], r[2][:40], [g(x, "status")[:30] for x in rs][:2]))
print("VS sheet rows marked Applied (auto):", sum(v for k, v in st.items() if k.startswith("Applied")))
print("VS applied rows in apply_log:", len(log), "| distinct links:", len({r[3] for r in log}))
print("VS log applied -> sheet status Applied:", ok, "| NOT marked:", bad, "| link not found in sheet:", missing)
for b in bad_ex[:8]: print("VS notmarked|", b)
print("VS status mix top:", st.most_common(10))
