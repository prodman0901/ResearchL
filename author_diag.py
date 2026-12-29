import collections, re, tracker
v = tracker.open_sheet().get_all_values(); h = v[0]; rows = [dict(zip(h, r + [""]*len(h))) for r in v[1:]]
for col in ("author", "author_url", "reach_via", "contact_found", "emails", "source"):
    ne = [r[col] for r in rows if r[col].strip()]
    print(f"AUTH {col}: non-empty {len(ne)} of {len(rows)}")
    shape = collections.Counter(re.sub(r"[A-Za-z]+", "a", re.sub(r"\d+", "9", x))[:18] for x in ne)
    print("AUTH   shapes:", dict(shape.most_common(5)))
print("AUTH source values:", dict(collections.Counter(r["source"][:20] for r in rows).most_common(8)))
print("AUTH rows with a LinkedIn post url:", sum(1 for r in rows if "linkedin.com" in r["post_url"]), "| with author_url:", sum(1 for r in rows if r["author_url"].strip()))
