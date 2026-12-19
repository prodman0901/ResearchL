import re, sys
import tracker
ws = tracker.open_sheet(); sp = ws.spreadsheet
rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]]
have = {re.sub(r"#job\d+$", "", g(r, "post_url")) for r in rows[1:]}
print("DIAG Sheet1 rows", len(rows) - 1)
for tab in ("posts_history", "post_jobs", "post_inbox", "sent_log"):
    try:
        w = sp.worksheet(tab); v = w.get_all_values()
        print("DIAG tab", tab, "rows", len(v) - 1, "header", v[0][:8])
        if tab == "posts_history":
            miss = [r for r in v[1:] if r[1] not in have]
            print("DIAG posts_history rows missing from Sheet1:", len(miss), "of", len(v) - 1)
            for r in v[1:]: print("DIAG   hist", r[11], "|", r[2][:20], "|", r[4][:18], "| in Sheet1:", r[1] in have, "|", r[1][-70:])
    except Exception as e:
        print("DIAG tab", tab, "error", str(e)[:80])
