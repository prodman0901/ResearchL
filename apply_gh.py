"""Read-only: how Greenhouse applications are ending in apply_log (counts only)."""
import collections, re
from datetime import datetime, timedelta, timezone
import tracker
sp = tracker.open_sheet().spreadsheet
v = sp.worksheet("apply_log").get_all_values(); h = v[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]] if c in ix else ""
gh = [r for r in v[1:] if re.search(r"greenhouse", g(r, "link"), re.I)]
print(f"APPLYGH all-time greenhouse attempts: {len(gh)} | by result: {dict(collections.Counter(g(r,'result') for r in gh))}")
why = collections.Counter(re.sub(r"\s+", " ", re.sub(r"\d+", "#", g(r, "reason")).split("| page end")[0])[:70] for r in gh)
print("APPLYGH reasons:", dict(why.most_common(8)))
ist = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
cut = (ist.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d %H:%M")
td = [r for r in gh if g(r, "when") >= cut]
print(f"APPLYGH today: {len(td)} | {dict(collections.Counter(g(r,'result') for r in td))}")
print("APPLYGH first greenhouse 'applied' ever:", next((g(r, "when") for r in gh if g(r, "result") == "applied"), "none"), "| last:", next((g(r, "when") for r in reversed(gh) if g(r, "result") == "applied"), "none"))
