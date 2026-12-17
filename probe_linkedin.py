import json, os, collections
from urllib.parse import urlparse
import gspread
from google.oauth2.service_account import Credentials
from concurrent.futures import ThreadPoolExecutor
import li_apply
from apply_watch import cat
sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
     scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
latest = {}
for r in sp.worksheet("apply_log").get_all_values()[1:]:
    if len(r) > 5 and r[4] != "dry-run ok": latest[r[3]] = r
li = [r for r in latest.values() if cat(r[4], r[5]) == "no_link" and "linkedin.com" in r[3]][:80]
with ThreadPoolExecutor(8) as p: res = list(p.map(lambda r: li_apply.employer_url(r[3]), li))
ok = [(r, u) for r, u in zip(li, res) if u]
print("LIP tested:", len(li), "| employer link found:", len(ok))
print("LIP hosts:", collections.Counter(urlparse(u).netloc.replace("www.", "") for _, u in ok).most_common(10))
for r, u in ok[:12]: print("LIP|", r[1][:22], "|", u[:110])
