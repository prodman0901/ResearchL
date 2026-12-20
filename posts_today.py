"""Live 'today' views, rebuilt after every hunt: tab 'posts_today' = LinkedIn job posts in Sheet1 from the last 24 hours, tab 'dev_leads_today' = dev leads found in the last 24 hours
that came from LinkedIn posts. Newest first, one row per post."""
import re
from datetime import datetime, timedelta, timezone

PH = ["found_at_utc", "role", "company", "author", "city", "reach_via", "contact", "status", "post_url"]
DH = ["found", "company_or_name", "pitch", "email", "status", "signal", "link"]


def _tab(sp, name, head):
    try:
        ws = sp.worksheet(name)
    except Exception:
        ws = sp.add_worksheet(name, 500, len(head))
    return ws


def build(sp, hours=24):
    now = datetime.now(timezone.utc)
    cut = (now - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M")
    ws = sp.sheet1; rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
    g = lambda r, c: (r + [""] * len(h))[ix[c]] if c in ix else ""
    seen, out = set(), []
    for r in sorted((r for r in rows[1:] if re.search(r"linkedin\.com/(posts|feed/update)/", g(r, "post_url")) and g(r, "scraped_at") >= cut), key=lambda r: g(r, "scraped_at"), reverse=True):
        u = re.sub(r"#job\d+$", "", g(r, "post_url"))
        key = (u, g(r, "text")[:40])
        if key in seen: continue
        seen.add(key)
        role = re.sub(r"\s+", " ", g(r, "text").split("\n")[0].split("|")[0])[:60]
        out.append([g(r, "scraped_at"), role, g(r, "company"), g(r, "author"), g(r, "city"), g(r, "reach_via"), (g(r, "emails") or g(r, "phones"))[:50], g(r, "status")[:30], g(r, "post_url")])
    w = _tab(sp, "posts_today", PH); w.clear(); w.update(range_name="A1", values=[PH] + out, value_input_option="RAW")
    n_dev = 0
    try:
        d = sp.worksheet("dev_leads").get_all_values(); dh = d[0]; di = {c: i for i, c in enumerate(dh)}
        day = (now - timedelta(hours=hours)).strftime("%Y-%m-%d")
        dv = [[r[di["found"]], r[di["company"]] or r[di["name"]], r[di["pitch"]], r[di["email"]], r[di["status"]], r[di["signal"]][:100], r[di["lead_url"]]]
              for r in d[1:] if len(r) > di["found"] and r[di["found"]] >= day and "linkedin" in r[di["source"]].lower()]
        dv.sort(reverse=True)
        w2 = _tab(sp, "dev_leads_today", DH); w2.clear(); w2.update(range_name="A1", values=[DH] + dv, value_input_option="RAW"); n_dev = len(dv)
    except Exception as e:
        print("[warn] dev_leads_today:", str(e)[:100])
    print(f"TODAY posts_today: {len(out)} LinkedIn job posts, dev_leads_today: {n_dev}")
    return len(out), n_dev
