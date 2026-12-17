"""Tab 'manual_queue': the roles worth applying to BY HAND, best first, with the form link and that role's own resume.
Order: India first, then remote, then rest; within a region by effort (captcha only < one unanswered question < portal login), then fit score."""
import json, os, re
import gspread
from google.oauth2.service_account import Credentials
from apply_watch import cat

sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
     scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
rows = sp.sheet1.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * 40)[ix[c]]
by_link = {}
for r in rows[1:]:
    for l in (g(r, "apply_links").split(",")[0].strip(), g(r, "post_url").strip()):
        if l: by_link[l] = r
latest, applied = {}, set()
for r in sp.worksheet("apply_log").get_all_values()[1:]:
    if len(r) > 5 and r[4] != "dry-run ok":
        latest[r[3]] = r
        if r[4] == "applied": applied.add(r[3])
EFFORT = {"captcha": (1, "captcha + Submit only (about 2 min)"), "not_confirmed": (1, "check email for a code, then Submit (about 3 min)"),
          "questions": (2, "answer 1 to 3 questions (about 5 min)"), "no_form": (3, "company portal or login (10 to 15 min)"),
          "no_link": (4, "find the role on the company site first (10 min)"), "other": (3, "retry by hand (5 min)")}
out = []
for link, r in latest.items():
    if link in applied: continue
    c = cat(r[4], r[5]); row = by_link.get(link)
    if not row or c not in EFFORT: continue
    st = g(row, "status")
    if st.startswith(("Applied", "Emailed", "Follow", "Replied", "Queued", "Opted", "Not interested")): continue
    ctry = g(row, "country") or "?"
    region = 0 if ctry == "India" else 1 if ctry in ("?", "Remote", "") else 2
    try: fit = float(g(row, "fit_score") or 0)
    except ValueError: fit = 0
    out.append((region, EFFORT[c][0], -fit, [ctry, r[1], r[2][:70], int(fit), g(row, "pay_lpa"), EFFORT[c][1], r[5][:90], link, g(row, "resume_link")]))
out.sort(key=lambda x: x[:3])
H = ["#", "country", "company", "role", "fit", "pay_lpa", "what is left", "why it stopped", "form link", "resume link"]
data = [[i + 1] + o[3] for i, o in enumerate(out[:400])]
try:
    t = sp.worksheet("manual_queue"); t.clear()
except Exception:
    t = sp.add_worksheet("manual_queue", 500, len(H))
t.update(range_name="A1", values=[H] + data, value_input_option="RAW")
import collections
print("MQ roles queued:", len(data), "of", len(out), "| India:", sum(1 for o in out if o[0] == 0), "| captcha-only India:", sum(1 for o in out if o[0] == 0 and o[1] == 1))
print("MQ by effort:", collections.Counter(o[3][5] for o in out).most_common())
for d in data[:10]: print("MQ|", d[0], "|", d[1], "|", d[2][:22], "|", d[3][:34], "|", d[6])
