import json, os, collections
import gspread
from google.oauth2.service_account import Credentials
sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
     scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
for w in sp.worksheets():
    print(f"TAB {w.title!r}: {w.row_count}x{w.col_count}")
ws = sp.sheet1
rows = ws.get_all_values(); h = rows[0]; print("HEADER", h); print("ROWS", len(rows) - 1)
ix = {c: i for i, c in enumerate(h)}
for c in ("role_type", "source", "company", "status", "reach_via", "country", "city", "contact_found"):
    cnt = collections.Counter((r[ix[c]] if len(r) > ix[c] else "") for r in rows[1:])
    print(c, "blank:", cnt.get("", 0), "top:", cnt.most_common(8))
for k in (1, 2, 3, 500, 1500, len(rows) - 1):
    r = rows[k]; print(k, [x[:22] for x in r[:12]])
print("sorted by fit_score desc? first 10:", [r[ix["fit_score"]] for r in rows[1:11]])
print("sorted by scraped_at? first/last:", rows[1][ix["scraped_at"]], rows[-1][ix["scraped_at"]])
print("format: ", ws.get("A1:C2", value_render_option="FORMATTED_VALUE"))
