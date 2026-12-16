"""One-off: make the cleaned tab the real first tab 'Sheet1' (gspread's sheet1 = the FIRST tab, and the earlier backups
were inserted in front of it). Old/backup tabs are renamed, moved to the end and hidden (not deleted)."""
import json, os
import gspread
from google.oauth2.service_account import Credentials
sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
     scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
tabs = {w.id: w for w in sp.worksheets()}
clean = next(w for w in tabs.values() if w.title.startswith("backup_sheet1_"))       # holds the cleaned 12,025 rows
stale = tabs[0]                                                                     # the original Sheet1 (untouched since the move)
pre = next(w for w in tabs.values() if w.title.startswith("backup_before_clean_"))
assert stale.title == "Sheet1" and clean.id != 0
n = len(tabs)
def props(w, **kw):
    return {"updateSheetProperties": {"properties": dict(sheetId=w.id, **kw), "fields": ",".join(kw)}}
sp.batch_update({"requests": [
    props(stale, title="old_Sheet1_stale_1216"), props(clean, title="Sheet1"),
    props(clean, index=0),
    props(pre, title="backup_before_clean_1216", index=n - 1, hidden=True),
    props(stale, index=n - 1, hidden=True)]})
print("tabs now:", [(w.index, w.title, w.isSheetHidden if hasattr(w, "isSheetHidden") else "") for w in sp.worksheets()])
print("sheet1 ->", sp.sheet1.title, "rows", len(sp.sheet1.get_all_values()), "hdr", sp.sheet1.row_values(1)[:4])
