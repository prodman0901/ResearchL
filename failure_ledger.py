"""Failure ledger: one row per role that has not been applied to, with WHY (category + exact reason), attempts and last try.
Tab 'apply_failures' (sorted: India first, then by attempts). Run after every pass (learner.yml) or on demand."""
import json, os, collections
import gspread
from google.oauth2.service_account import Credentials
from apply_watch import cat

H = ["country", "company", "role", "link", "category", "reason", "attempts", "last_attempt", "sheet_status"]
sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
     scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
rows = sp.sheet1.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
by_link = {}
for r in rows[1:]:
    r = r + [""] * len(h)
    for l in (r[ix["apply_links"]].split(",")[0].strip(), r[ix["post_url"]].strip()):
        if l: by_link[l] = r
log = [r for r in sp.worksheet("apply_log").get_all_values()[1:] if len(r) > 5 and r[4] != "dry-run ok"]
att, last, applied = collections.Counter(), {}, set()
for r in log:
    att[r[3]] += 1; last[r[3]] = r
    if r[4] == "applied": applied.add(r[3])
out = []
for link, r in last.items():
    if link in applied: continue
    row = by_link.get(link)
    out.append([(row[ix["country"]] if row else "") or "?", r[1], r[2][:70], link, cat(r[4], r[5]), r[5][:160], att[link], r[0], (row[ix["status"]] if row else "")])
rank = lambda c: 0 if c[0] == "India" else 1 if c[0] in ("", "?", "Remote") else 2
out.sort(key=lambda o: (rank(o), -o[6]))
try:
    t = sp.worksheet("apply_failures"); t.clear()
except Exception:
    t = sp.add_worksheet("apply_failures", len(out) + 100, len(H))
t.update(range_name="A1", values=[H] + out[:9000], value_input_option="RAW")
c = collections.Counter(o[4] for o in out)
print("LEDGER roles not applied:", len(out), dict(c), "| India:", sum(1 for o in out if o[0] == "India"))
