import json, os, re, collections
from urllib.parse import urlparse
import gspread
from google.oauth2.service_account import Credentials
sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
     scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
rows = sp.sheet1.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * 40)[ix[c]]
res = [r for r in rows[1:] if g(r, "resume_link").startswith("http")]
print("A. rows with a tailored resume:", len(res))
st = collections.Counter(g(r, "status").split(":")[0][:22] for r in res); print("   status:", st.most_common(8))
todo = [r for r in res if not g(r, "status") or g(r, "status").startswith("To do") or g(r, "status").startswith("Applied") is False and False]
open_ = [r for r in res if (g(r, "status") or "To do").startswith("To do")]
print("B. still open (not emailed / applied / replied):", len(open_))
def kind(r):
    link = next((l for l in re.split(r"[,\s]+", g(r, "apply_links")) if l.startswith("http")), "") or g(r, "post_url")
    host = urlparse(link).netloc.lower()
    if re.search(r"linkedin|lnkd", host): return "LinkedIn"
    if re.search(r"naukri|indeed|glassdoor|iimjobs|instahyre|shine|cutshort|hirist|weworkremotely|remoteok|remotive|adzuna|jooble|ycombinator", host): return "Other job board"
    if re.search(r"greenhouse|lever\.co|ashbyhq|smartrecruiters|workable|recruitee|keka|freshteam|myworkdayjobs", host): return "Direct ATS"
    return "Company site"
k = collections.Counter(kind(r) for r in open_); print("C. link type of open roles:", dict(k))
log = sp.worksheet("apply_log").get_all_values()[1:]
latest = {}
for r in log:
    if len(r) > 5: latest[r[3]] = r
print("D. distinct links attempted so far:", len(latest))
def cat(r):
    res_, why = r[4], r[5].lower()
    if res_ == "applied": return "7 APPLIED"
    if res_ == "dry-run ok": return "6 form fully fillable (dry run)"
    if "role not found" in why or "job-board link" in why: return "E1 no employer link / role not on company career board"
    if "no application form" in why or "no resume upload" in why or "could not fill email" in why: return "E2 no reachable form (custom portal / not a form)"
    if "cloudflare" in why or "captcha" in why: return "E3 captcha / bot challenge"
    if "needs answers" in why: return "E4 form asks questions not yet answered"
    if "not accepted" in why or "security code" in why or "code entered" in why: return "E5 submit not confirmed"
    return "E6 other / error"
c = collections.Counter(cat(r) for r in latest.values())
for k_, v in sorted(c.items()): print(f"   {k_}: {v}")
na = [r for r in latest.values() if r[4] == "applied"]
print("F. applied total (log):", len(na), "| by company:", collections.Counter(r[1] for r in na).most_common(10))
need = collections.Counter()
for r in latest.values():
    if "needs answers" in r[5].lower():
        need[re.sub(r"[^a-z ]", "", r[5].lower().split("needs answers:")[-1].split("<")[0])[:45].strip()] += 1
print("G. top unanswered questions:", need.most_common(12))
