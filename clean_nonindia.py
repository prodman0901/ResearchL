"""Remove automatically added LinkedIn post rows (since a cutoff, UTC) that carry no Indian evidence, and cancel their queued emails. APPLY=yes deletes (copies go to tab removed_rows)."""
import os, sys
import tracker
from india import india_evidence, FOREIGN_RE
cut = sys.argv[1] if len(sys.argv) > 1 else "2026-12-21 22:00"
ws = tracker.open_sheet(); sp = ws.spreadsheet
rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]] if c in ix else ""
hit = []
for n, r in enumerate(rows[1:], start=2):
    if "linkedin.com/posts" not in g(r, "post_url") and "linkedin.com/feed" not in g(r, "post_url"): continue
    if g(r, "scraped_at") < cut or g(r, "keyword") != "shared-post": continue
    st = g(r, "status").lower()
    if not st.startswith(("to do", "queued")): continue
    t = g(r, "text")
    country = g(r, "country").strip()
    abroad = country not in ("", "India", "Remote") and "india" not in t.lower()[:800]
    if not india_evidence(t) or abroad or (FOREIGN_RE.search(t[:1500]) and "india" not in t.lower()):
        hit.append((n, r))
print(f"CLEAN {len(hit)} rows since {cut} have no Indian evidence (of {sum(1 for r in rows[1:] if g(r, 'scraped_at') >= cut)} added since)")
for n, r in hit: print("CLEAN |", g(r, "scraped_at")[:16], "|", g(r, "company")[:26], "|", g(r, "reach_via"), "|", g(r, "status")[:22])
if os.getenv("APPLY") == "yes" and hit:
    try: bk = sp.worksheet("removed_rows")
    except Exception: bk = sp.add_worksheet("removed_rows", 1000, len(h))
    bk.append_rows([r for _, r in hit], insert_data_option="INSERT_ROWS")
    urls = {g(r, "post_url") for _, r in hit}
    try:
        lg = sp.worksheet("sent_log"); lv = lg.get_all_values(); lh = lv[0]; pc, sc = lh.index("post_url"), lh.index("status")
        from gspread.utils import rowcol_to_a1
        cancel = [i for i, r in enumerate(lv[1:], start=2) if (r + [""] * 30)[pc] in urls and (r + [""] * 30)[sc] == "queued"]
        lg.batch_update([{"range": rowcol_to_a1(i, sc + 1), "values": [["cancelled"]]} for i in cancel])
        print("CLEAN cancelled queued emails:", len(cancel))
    except Exception as e:
        print("CLEAN could not cancel emails:", type(e).__name__)
    for n, _ in sorted(hit, reverse=True): ws.delete_rows(n)
    print("CLEAN deleted", len(hit))
