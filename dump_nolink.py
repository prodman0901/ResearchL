"""Companies whose roles dropped out of auto-apply because there was no employer link / the role is not on the company's career page.
Writes tab 'no_link_companies' (company | roles | example role | example link | host) and prints the biggest."""
import json, os, re, collections
from urllib.parse import urlparse
import gspread
from google.oauth2.service_account import Credentials
from apply_watch import cat
sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
     scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
latest = {}
for r in sp.worksheet("apply_log").get_all_values()[1:]:
    if len(r) > 5 and r[4] != "dry-run ok": latest[r[3]] = r
rows = [r for r in latest.values() if cat(r[4], r[5]) == "no_link"]
by = collections.defaultdict(list)
for r in rows: by[r[1].strip().title() or "(unknown)"].append(r)
out = []
for comp, rs in sorted(by.items(), key=lambda kv: -len(kv[1])):
    r0 = rs[0]
    out.append([comp, len(rs), r0[2][:80], r0[3], urlparse(r0[3]).netloc.replace("www.", "")])
try:
    t = sp.worksheet("no_link_companies"); t.clear()
except Exception:
    t = sp.add_worksheet("no_link_companies", len(out) + 50, 5)
t.update(range_name="A1", values=[["company", "roles dropped", "example role", "example link", "host"]] + out, value_input_option="RAW")
print("DUMP total roles:", len(rows), "| companies:", len(out))
hosts = collections.Counter(o[4] for o in out for _ in range(o[1]))
print("DUMP by listing site:", hosts.most_common(8))
for o in out[:60]:
    print("DUMP|", o[1], "|", o[0], "|", o[2][:45])
