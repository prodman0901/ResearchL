"""Monitoring: per-feed failures, volumes and quality, printed every run and written to the sheet tab 'feed_health'."""
import time


def report(c, spreadsheet=None):
    rows = c.execute("SELECT f.name, f.url, f.fail_streak, f.last_error, f.last_ok, "
                     "(SELECT COUNT(*) FROM entries e WHERE e.feed=f.name), "
                     "(SELECT COALESCE(SUM(fetched),0) FROM runs r WHERE r.feed=f.name AND r.ts>?), "
                     "(SELECT COALESCE(SUM(kept),0) FROM runs r WHERE r.feed=f.name AND r.ts>?) FROM feeds f ORDER BY f.name",
                     (time.time() - 7 * 86400,) * 2).fetchall()
    out = [["feed", "status", "fail_streak", "last_ok", "last_error", "entries_total", "fetched_7d", "kept_7d", "yield_%"]]
    for name, url, fails, err, ok, total, f7, k7 in rows:
        status = "DOWN" if fails >= 3 else "failing" if fails else "ok"
        out.append([name, status, fails, time.strftime("%Y-%m-%d %H:%M", time.gmtime(ok)) if ok else "", err or "", total, f7, k7, round(100 * k7 / f7) if f7 else 0])
    for r in out[1:]:
        print(f"FEED {r[0][:34]:34} {r[1]:8} fetched7d={r[6]} kept7d={r[7]} {r[4][:60]}")
    if spreadsheet is not None:
        try:
            try:
                ws = spreadsheet.worksheet("feed_health"); ws.clear()
            except Exception:
                ws = spreadsheet.add_worksheet("feed_health", 100, 10)
            ws.update(range_name="A1", values=out, value_input_option="RAW")
        except Exception as e:
            print(f"[warn] feed_health tab: {str(e)[:100]}")
    return out
