"""Throttled resolver: LinkedIn job link -> the employer's own apply URL, cached in tab 'li_employer_links' (job id | employer url | checked).
One request every ~4 s, backs off on 429, stops after repeated rate limits; reruns continue where it stopped. India roles first."""
import json, os, re, time
from datetime import datetime, timezone
import gspread
from google.oauth2.service_account import Credentials
import li_apply
from apply_watch import cat

sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
     scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
try:
    tab = sp.worksheet("li_employer_links")
except Exception:
    tab = sp.add_worksheet("li_employer_links", 6000, 3); tab.update(range_name="A1", values=[["job_id", "employer_url", "checked"]])
done = {r[0] for r in tab.get_all_values()[1:] if r}
rows = sp.sheet1.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
todo = []
for r in rows[1:]:
    r = r + [""] * len(h)
    st = r[ix["status"]]
    if st and not st.startswith("To do"): continue
    for l in (r[ix["apply_links"]].split(",")[0].strip(), r[ix["post_url"]].strip()):
        jid = li_apply.job_id(l) if "linkedin.com/jobs" in l else ""
        if jid and jid not in done:
            todo.append((0 if r[ix["country"]] == "India" else 1 if r[ix["country"]] in ("", "Remote") else 2, jid, l)); break
todo.sort()
seen, queue = set(), []
for _, jid, l in todo:
    if jid not in seen: seen.add(jid); queue.append((jid, l))
budget = float(os.getenv("LI_BUDGET_MIN", "40")) * 60
t0, found, checked, limited, buf = time.time(), 0, 0, 0, []
print("LI pending LinkedIn roles:", len(queue))
for jid, l in queue:
    if time.time() - t0 > budget or limited >= 6: break
    u = li_apply.employer_url(l)
    if u is None:
        limited += 1; time.sleep(30 * limited); continue
    limited = 0; checked += 1
    found += bool(u)
    buf.append([jid, u, datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")])
    if len(buf) >= 25:
        tab.append_rows(buf, value_input_option="RAW"); buf = []
    time.sleep(4)
if buf: tab.append_rows(buf, value_input_option="RAW")
print(f"LI checked {checked}, employer links found {found}, rate-limit stops {limited}")
