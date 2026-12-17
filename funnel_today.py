"""Today's funnel (IST day) across both channels: auto-apply and email."""
import json, os, re, collections
from datetime import datetime, timezone, timedelta
import gspread
from google.oauth2.service_account import Credentials
import resume_scope
from apply_watch import cat

IST = timedelta(hours=5, minutes=30)
sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
     scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
now = datetime.now(timezone.utc)
day0_ist = (now + IST).replace(hour=0, minute=0, second=0, microsecond=0)
since = (day0_ist - IST).strftime("%Y-%m-%d %H:%M")                       # IST midnight, expressed in UTC like the logs
print("FT window: IST day starting", day0_ist.strftime("%Y-%m-%d"), "(UTC >=", since, ")")

rows = sp.sheet1.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * 40)[ix[c]]
new = [r for r in rows[1:] if g(r, "scraped_at") >= since]
pm = [r for r in new if g(r, "role_type") in resume_scope.PM_TYPES]
print(f"FT 1 roles found today: {len(new)}")
print(f"FT 2 product roles: {len(pm)}")
res = [r for r in pm if g(r, "resume_link").startswith("http")]
print(f"FT 3 product roles that already have a tailored resume: {len(res)}")
em = [r for r in pm if g(r, "emails").strip()]
print(f"FT 4 product roles with a public contact email (email channel): {len(em)}")
ap = [r for r in pm if g(r, "apply_links").strip() or g(r, "post_url").startswith("http")]
print(f"FT 5 product roles with an apply link (auto-apply channel): {len(ap)}")

# ---- email channel (sent_log) ----
sl = sp.worksheet("sent_log").get_all_values(); sh = sl[0]; si = {c: i for i, c in enumerate(sh)}
def sv(r, c): return (r + [""] * 30)[si[c]] if c in si else ""
first_today = [r for r in sl[1:] if sv(r, "first_sent") >= since]
print(f"FT E1 first emails sent today: {len(first_today)}")
fu = 0
for c in ("followup1_sent", "followup2_sent", "followup3_sent", "followup4_sent", "followup5_sent", "followup6_sent", "followup7_sent"):
    fu += sum(1 for r in sl[1:] if sv(r, c) >= since)
print(f"FT E2 follow-ups sent today: {fu}")
st = collections.Counter(sv(r, "status").split(" ")[0] for r in sl[1:])
print("FT E3 queue now:", {k: v for k, v in st.items() if k in ("queued", "skipped", "suppressed", "bounced", "replied", "opted_out", "no_roles_now")})
rp = sum(1 for r in sl[1:] if sv(r, "reply_at") >= since)
print(f"FT E4 replies classified today: {rp}")

# ---- apply channel (apply_log) ----
al = [r for r in sp.worksheet("apply_log").get_all_values()[1:] if len(r) > 5 and r[0] >= since and r[4] != "dry-run ok"]
latest = {}
for r in al: latest[r[3]] = r
c = collections.Counter(cat(r[4], r[5]) for r in latest.values())
print(f"FT A1 roles attempted today: {len(latest)}")
for k, lab in (("no_link", "no employer link / role not on company career page"), ("no_form", "no reachable form"), ("captcha", "captcha / bot challenge"),
               ("questions", "form asks unanswered questions"), ("not_confirmed", "submit not confirmed"), ("other", "other / error")):
    print(f"FT A2 dropped - {lab}: {c[k]}")
print(f"FT A3 APPLIED today: {c['applied']}")
print("FT A4 applied today:", sorted({r[1] for r in latest.values() if r[4] == 'applied'})[:25])

open_ = [r for r in rows[1:] if g(r, "resume_link").startswith("http") and (g(r, "status") or "To do").startswith("To do")]
print(f"FT B open roles with a resume still waiting: {len(open_)}")
