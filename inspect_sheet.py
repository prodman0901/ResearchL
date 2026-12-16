import json, os, collections
import gspread
from google.oauth2.service_account import Credentials
sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
     scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
for w in sp.worksheets():
    v = w.get_all_values() if w.title.lower().startswith(("sheet1", "backup")) else []
    print(f"TAB idx={w.index} id={w.id} {w.title!r}: {w.row_count}x{w.col_count} rows={len(v)} hdr={[c[:10] for c in v[0][:4]] if v else ''} r2={[c[:10] for c in v[1][:4]] if len(v)>1 else ''} last={[c[:10] for c in v[-1][:4]] if v else ''}")
print("sheet1 property ->", sp.sheet1.title)
