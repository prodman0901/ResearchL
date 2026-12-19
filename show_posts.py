"""Read-only: LinkedIn post rows in Sheet1 added since a cutoff (UTC string 'YYYY-MM-DD HH:MM', default = midnight IST 19 Dec), newest last."""
import os, re, sys
import tracker

cut = (sys.argv[1] if len(sys.argv) > 1 else "2026-12-18 18:30")
ws = tracker.open_sheet()
rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]] if c in ix else ""
out = []
for r in rows[1:]:
    if not re.search(r"linkedin\.com/(posts|feed/update)/", g(r, "post_url")) or g(r, "scraped_at") < cut:
        continue
    out.append(r)
out.sort(key=lambda r: g(r, "scraped_at"))
print(f"SHOWPOSTS {len(out)} LinkedIn post rows since {cut} UTC")
for r in out:
    head = re.sub(r"\s+", " ", g(r, "text").split("\n")[0])[:70]
    print("SHOWPOSTS", g(r, "scraped_at"), "|", g(r, "source")[:14], "|", g(r, "author")[:20], "|", head, "|", g(r, "city")[:12], g(r, "country")[:8], "|", g(r, "reach_via")[:12], "|",
          (g(r, "emails") or g(r, "phones"))[:34], "| st:", g(r, "status")[:22], "|", re.sub(r"https://(www\.)?linkedin\.com", "", g(r, "post_url"))[:90])
