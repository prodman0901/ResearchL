"""Reverse-engineer LinkedIn hiring posts we already hold: the post URL slug is the post's opening words / hashtags
(e.g. /posts/pooja-singh-683842118_hiring-productmanager-fibe-share-7538...). Count the slug patterns of posts that were real India PM openings,
and write the best ones to the tab 'post_slug_patterns' so the hunt can search for them directly (site:linkedin.com/posts inurl:<pattern>)."""
import collections, re, sys
import tracker
from roles import ROLE_RE, PHARMA_RE

ws = tracker.open_sheet(); sp = ws.spreadsheet
rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]]
SLUG = re.compile(r"linkedin\.com/posts/(?:[^_/]+_)?([a-z0-9\-%]+?)-(?:activity|share|ugcPost)-\d", re.I)
CITY = re.compile(r"india|bengaluru|bangalore|mumbai|delhi|gurgaon|gurugram|noida|hyderabad|pune|chennai|kolkata|jaipur|ahmedabad", re.I)
slugs, bi, uni, tri = [], collections.Counter(), collections.Counter(), collections.Counter()
for r in rows[1:]:
    u = g(r, "post_url")
    m = SLUG.search(u)
    if not m: continue
    text = g(r, "text")
    if not ROLE_RE.search(text[:300]) or PHARMA_RE.search(text[:800]): continue
    if not CITY.search(f"{text[:800]} {g(r, 'city')} {g(r, 'country')}"): continue
    toks = [t for t in m.group(1).lower().split("-") if t and t not in ("the", "and", "for", "to", "a", "at", "in", "of", "we", "our")]
    slugs.append(m.group(1).lower()); uni.update(set(toks))
    bi.update({"-".join(toks[i:i + 2]) for i in range(len(toks) - 1)})
    tri.update({"-".join(toks[i:i + 3]) for i in range(len(toks) - 2)})
print(f"SLUG {len(slugs)} India PM-role posts with a readable slug (of {len(rows) - 1} rows)")
print("SLUG top words:", uni.most_common(40))
print("SLUG top 2-word patterns:", bi.most_common(30))
print("SLUG top 3-word patterns:", tri.most_common(20))
print("SLUG samples:")
for s in slugs[:25]: print("SLUG   ", s[:90])
out = [["pattern", "kind", "count"]] + [[k, "2", c] for k, c in bi.most_common(60) if c >= 2] + [[k, "3", c] for k, c in tri.most_common(40) if c >= 2] + [[k, "1", c] for k, c in uni.most_common(60) if c >= 3]
try:
    t = sp.worksheet("post_slug_patterns"); t.clear()
except Exception:
    t = sp.add_worksheet("post_slug_patterns", 300, 3)
t.update(range_name="A1", values=out, value_input_option="RAW")
print("SLUG wrote", len(out) - 1, "patterns to post_slug_patterns")
