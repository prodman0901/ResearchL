"""Read-only: job emails sent today (IST day): first emails and follow-ups, per sending account (masked), and how many are still queued. No message text."""
import collections
from datetime import datetime, timedelta, timezone
import mailer, tracker
rows = tracker.open_sheet().spreadsheet.worksheet(mailer.LOG_TAB).get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]] if c in ix else ""
ist = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
day = (ist.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=5, minutes=30))
today = lambda ts: bool(ts) and (mailer.parse_ts(ts) or day - timedelta(1)) >= day
mask = lambda u: (u.split("@")[0][:3] + "***@" + u.split("@")[-1]) if "@" in u else (u or "?")
first = collections.Counter(); fu = collections.Counter()
for r in rows[1:]:
    if today(g(r, "first_sent")): first[mask(g(r, "sender").lower())] += 1
    for c in ("followup1_sent", "followup2_sent", "followup3_sent", "followup4_sent", "followup5_sent", "followup6_sent", "followup7_sent"):
        if today(g(r, c)): fu[mask(g(r, "sender").lower())] += 1
print(f"JOBTODAY IST day {ist.date()}: first emails {sum(first.values())} | follow-ups {sum(fu.values())}")
print("JOBTODAY first by account:", dict(first)); print("JOBTODAY follow-ups by account:", dict(fu))
print("JOBTODAY still queued:", sum(1 for r in rows[1:] if g(r, "status") == "queued"))
print("JOBTODAY skipped as bad address today (all time in sheet):", sum(1 for r in rows[1:] if g(r, "status").startswith("skipped (bad address")))
