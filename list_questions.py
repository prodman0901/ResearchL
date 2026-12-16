import json, os, re, collections
import gspread
from google.oauth2.service_account import Credentials
import formfill, tg_questions as tq
sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
     scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
answers = tq.load_answers(sp)
log = sp.worksheet("apply_log").get_all_values()[1:]
latest = {}
for r in log:
    if len(r) > 5: latest[r[3]] = r
cnt, comps = collections.Counter(), collections.defaultdict(set)
for r in latest.values():
    if r[4] == "fallback" and "needs answers" in r[5]:
        for q in tq.questions_from_reason(r[5]):
            k = formfill.norm_q(q)
            if k: cnt[k] += 1; comps[k].add(r[1][:18])
print("LISTSTART distinct unanswered questions:", len(cnt), "| roles stopped by a question:", sum(1 for r in latest.values() if "needs answers" in r[5]), "| standing answers saved:", len(answers))
for k, n in cnt.most_common(70):
    print(f"Q| {n:>3} | {k[:110]} | {', '.join(sorted(comps[k])[:3])}")
pq = sp.worksheet("pending_questions").get_all_values()[1:] if "pending_questions" in [w.title for w in sp.worksheets()] else []
print("PENDING asked on Telegram:", len(pq), "| answered:", sum(1 for r in pq if len(r) > 4 and r[4] == "answered"))
