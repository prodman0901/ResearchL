"""Read-only: what auto-apply did today (IST day): counts by result, and the roles it actually applied to."""
import collections, re
from datetime import datetime, timedelta, timezone
import tracker
sp = tracker.open_sheet().spreadsheet
v = sp.worksheet("apply_log").get_all_values(); h = v[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]] if c in ix else ""
ist = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
cut = (ist.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d %H:%M")
rows = [r for r in v[1:] if g(r, "when") >= cut]
c = collections.Counter(g(r, "result") for r in rows)
print(f"APPLYTODAY IST day {ist.date()}: {len(rows)} attempts | {dict(c)}")
applied = [r for r in rows if g(r, "result") == "applied"]
print(f"APPLYTODAY applied {len(applied)}")
for r in applied:
    print("APPLYTODAY APPLIED |", g(r, "when")[11:16], "UTC |", g(r, "company")[:34], "|", g(r, "role")[:48], "|", re.sub(r"^https?://(www\.)?", "", g(r, "link"))[:60])
why = collections.Counter(re.sub(r"\d+", "#", g(r, "reason"))[:60] for r in rows if g(r, "result") != "applied")
print("APPLYTODAY not applied, top reasons:", dict(why.most_common(8)))
try:
    a = sp.worksheet("assisted_apply").get_all_values(); ah = a[0]
    print("APPLYTODAY assisted_apply rows added today:", sum(1 for r in a[1:] if (r + [""] * 9)[ah.index("added")] >= cut))
except Exception as e:
    print("APPLYTODAY [warn] assisted_apply:", str(e)[:60])
