import json, os, collections
import gspread
from google.oauth2.service_account import Credentials
sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
     scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
log = [r for r in sp.worksheet("apply_log").get_all_values()[1:] if len(r) > 5 and r[4] == "applied"]
print("applied rows:", len(log), "distinct links:", len({r[3] for r in log}))
c = collections.Counter(r[3] for r in log)
for l, n in c.most_common(12):
    if n > 1:
        ws = [r[0] for r in log if r[3] == l]
        print(" DUP", n, "x", log[[r[3] for r in log].index(l)][1], l[:90], ws)
by = collections.Counter((r[1].lower(), r[2][:40]) for r in log)
print("same company+role applied more than once:", [(k, v) for k, v in by.items() if v > 1][:12])
