"""Read-only: dev emails sent today (IST day): first emails and follow-ups, per sending account (masked), and how many leads are still queued. No message text."""
import collections
from datetime import datetime, timedelta, timezone
import mailer, tracker
ws = tracker.open_sheet().spreadsheet.worksheet("dev_leads")
rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]] if c in ix else ""
ist = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
day = (ist.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=5, minutes=30))
today = lambda ts: bool(ts) and (mailer.parse_ts(ts) or day - timedelta(1)) >= day
mask = lambda u: (u.split("@")[0][:3] + "***@" + u.split("@")[-1]) if "@" in u else (u or "?")
first = collections.Counter(); fu = collections.Counter()
for r in rows[1:]:
    if today(g(r, "first_sent")): first[mask(g(r, "sender").lower())] += 1
    for c in mailer.FU_COLS:
        if c in ix and today(g(r, c)): fu[mask(g(r, "sender").lower())] += 1
print(f"DEVTODAY IST day {ist.date()}: first emails {sum(first.values())} (limit 100) | follow-ups {sum(fu.values())}")
print("DEVTODAY first by account:", dict(first)); print("DEVTODAY follow-ups by account:", dict(fu))
q = [r for r in rows[1:] if g(r, "status") == "queued" and "@" in g(r, "email")]
print(f"DEVTODAY leads still queued with an email: {len(q)}")
print("DEVTODAY queued by pitch:", dict(collections.Counter(g(r, "pitch") for r in q).most_common(8)))
