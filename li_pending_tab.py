"""Writes tab 'li_pending' (job_id | linkedin_url | company | country) for tools/li_resolve_local.py: open roles whose employer link is not known yet, India first."""
import json, os
import gspread
from google.oauth2.service_account import Credentials
import li_apply
sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
     scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
try:
    have = {r[0] for r in sp.worksheet("li_employer_links").get_all_values()[1:] if r}
except Exception:
    have = set()
rows = sp.sheet1.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
out, seen = [], set()
for r in rows[1:]:
    r = r + [""] * len(h)
    if (r[ix["status"]] or "To do") and not (r[ix["status"]] or "To do").startswith("To do"): continue
    if not r[ix["resume_link"]].startswith("http"): continue
    for l in (r[ix["apply_links"]].split(",")[0].strip(), r[ix["post_url"]].strip()):
        if "linkedin.com/jobs" in l:
            jid = li_apply.job_id(l)
            if jid and jid not in have and jid not in seen:
                seen.add(jid); c = r[ix["country"]]
                out.append((0 if c == "India" else 1 if c in ("", "Remote") else 2, [jid, l, r[ix["company"]], c]))
            break
out.sort(key=lambda x: x[0])
data = [x[1] for x in out][:4000]
try:
    t = sp.worksheet("li_pending"); t.clear()
except Exception:
    t = sp.add_worksheet("li_pending", len(data) + 50, 4)
t.update(range_name="A1", values=[["job_id", "linkedin_url", "company", "country"]] + data, value_input_option="RAW")
print("PENDING rows:", len(data), "| India:", sum(1 for d in data if d[3] == "India"))
