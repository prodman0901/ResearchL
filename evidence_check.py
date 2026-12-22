"""Read-only: for LinkedIn post rows added since a cutoff, what Indian evidence matched (the matching words), so loose rules show up."""
import sys, tracker
from india import INDIA_RE, INDIA_SIGNAL_RE
cut = sys.argv[1] if len(sys.argv) > 1 else "2026-12-21 22:00"
ws = tracker.open_sheet(); rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]] if c in ix else ""
for r in rows[1:]:
    if g(r, "scraped_at") < cut or g(r, "keyword") != "shared-post": continue
    t = g(r, "text"); a = INDIA_RE.search(t); b = INDIA_SIGNAL_RE.search(t)
    print("EVID |", g(r, "scraped_at")[11:16], "|", g(r, "company")[:24], "|", g(r, "city")[:12], g(r, "country")[:8], "| city-rule:", repr(a.group(0)) if a else "-", "| signal:", repr(b.group(0)) if b else "-", "|", g(r, "status")[:14])
