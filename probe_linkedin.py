import json, os, re, requests
import gspread
from google.oauth2.service_account import Credentials
import li_apply
from apply_watch import cat
sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
     scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
latest = {}
for r in sp.worksheet("apply_log").get_all_values()[1:]:
    if len(r) > 5 and r[4] != "dry-run ok": latest[r[3]] = r
li = [r for r in latest.values() if cat(r[4], r[5]) == "no_link" and "linkedin.com/jobs/view" in r[3]][:6]
for r in li:
    jid = li_apply.job_id(r[3])
    resp = requests.get(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{jid}", headers=li_apply.UA, timeout=20)
    t = resp.text
    marks = [m for m in ("applyUrl", "externalApply", "offsite", "Easy Apply", "apply-button", "sign-in-modal", "authwall") if m in t]
    print("LIP", jid, resp.status_code, len(t), marks, "|", r[1][:18], r[3][:70])
    m = re.search(r'.{80}applyUrl.{160}', t, re.S)
    if m: print("LIP ctx:", m.group(0).replace("\n", " ")[:260])
