"""Resolve lnkd.in / linkedin.com post links in a headless browser, read each post page, keep live product openings (India/remote),
and (WRITE=yes) add them to Sheet1 through the normal path + email queue. Default is a read-only preview."""
import json, os, re, sys, time, random, unicodedata
from datetime import datetime, timezone
from playwright.sync_api import sync_playwright
from rssjobs import classify, extract, posts as lp, db as rdb, history
import roles

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
INDIA = re.compile(r"india|bengaluru|bangalore|mumbai|delhi|gurgaon|gurugram|noida|hyderabad|pune|chennai|kolkata|jaipur|ahmedabad|kochi|indore|chandigarh", re.I)   # a named Indian place; 'remote' alone is not enough here


def read(links):
    out = []
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--no-sandbox", "--disable-blink-features=AutomationControlled"])
        for u in links:
            ctx = b.new_context(user_agent=UA, locale="en-IN"); pg = ctx.new_page()
            try:
                pg.goto(u, wait_until="domcontentloaded", timeout=35000); pg.wait_for_timeout(3000)
                final = pg.url.split("?")[0]
                html = pg.content()
                if re.search(r"authwall|Sign in to view|join to view|checkpoint", pg.url + html[:20000], re.I):
                    print(f"POST wall {u}"); continue
                meta = lambda n: (re.search(r'<meta[^>]+(?:property|name)="%s"[^>]+content="([^"]*)"' % n, html) or [None, ""])[1]
                import html as H
                text = re.sub(r"\s+", " ", H.unescape(meta("og:description") or meta("description") or ""))
                try:
                    body = re.sub(r"\s+", " ", pg.inner_text("article")[:4000]) if pg.query_selector("article") else ""
                except Exception:
                    body = ""
                if len(body) > len(text): text = body
                title = re.sub(r"\s+", " ", H.unescape(pg.title() or ""))
                text, title = unicodedata.normalize("NFKC", text), unicodedata.normalize("NFKC", title)     # bold-font Unicode letters -> plain
                m = re.match(r"\s*(.{3,45}?)\s+\d+\s?(?:h|d|w|mo|yr)\b", text)                         # the post text starts with 'Author Name 3d'
                author = m.group(1).strip() if m else ""
                if not author:
                    m = re.search(r"\|\s*([^|]+?) posted on the topic", title)
                    author = m.group(1).strip() if m else ""
                prof = re.search(r'linkedin\.com/in/' + re.escape((re.search(r"/posts/([^_/]+)_", final) or [0, "x"])[1]), html)
                out.append({"src": u, "url": final, "title": title, "text": text, "author": author,
                            "profile": f"https://www.linkedin.com/in/{re.search(r'/posts/([^_/]+)_', final).group(1)}" if prof and re.search(r'/posts/([^_/]+)_', final) else ""})
            except Exception as e:
                print(f"POST error {type(e).__name__} {u}: {str(e)[:80]}")
            finally:
                ctx.close()
            time.sleep(random.uniform(2, 4))
        b.close()
    return out


def main(links, write):
    posts = read(links)
    keep = []
    for x in posts:
        rec = {"title": x["title"], "text": x["text"], "kind": "feed", "link": x["url"]}
        ok, why = classify.is_job(rec)
        lm = INDIA.search(f"{x['title']} {x['text']}"); loc = bool(lm)
        e = extract.extract(rec) if ok else {}
        emails = sorted(set(EMAIL.findall(x["text"]))); phones = sorted(set(PHONE.findall(x["text"])))
        print(f"POST {'KEEP' if ok and loc else 'SKIP'} {why or ('' if loc else 'no India/remote')} | {x['author'][:24]} | {e.get('role', '')[:44]} | {e.get('company', '')[:20]} | {e.get('location', '')[:20]} | {e.get('exp', '')[:12]} | emails={emails[:2]} phones={phones[:1]} | place={lm.group(0) if lm else None} | {x['url'][:110]}")
        print("      text:", x["text"][:260])
        if ok and loc: keep.append(x)
    print(f"POST summary: {len(posts)} opened of {len(links)}, {len(keep)} keep")
    if not write or not keep:
        return
    import gspread, geo, tracker
    from tracker import LEGACY, reorder, to_row
    ws = tracker.open_sheet(); header = ws.row_values(1)
    have = set(ws.col_values(tracker.sheet_col(ws, "post_url")))
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    rows, flags = [], []
    for x, P, rel in keep:
      for n, J in enumerate(rel):
        m = re.search(r"(?:activity|share|ugcPost)[-:](\d{18,19})", x["url"])
        posted = datetime.fromtimestamp((int(m.group(1)) >> 22) / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M") if m else ""
        url = x["url"] if len(rel) == 1 else f"{x['url']}#job{n + 1}"            # one sheet row per relevant job; the post URL stays the key
        body = f"{J['role']} | {J.get('company') or P['company']} | {J.get('location', '')}\n{J.get('experience', '')}\n{x['text'][:4500]}"
        p = {"content": body, "postedAt": posted, "author": {"name": x["author"], "linkedinUrl": x["profile"]}, "linkedinUrl": url, "engagement": {}}
        rows.append(to_row("shared-post", p, now)); flags.append(url in have)
    TEXT, SRC, LINK = LEGACY.index("text"), LEGACY.index("source"), LEGACY.index("resume_link")
    rows = [r[:LINK] + [""] * (LINK - len(r)) + [""] + list(geo.locate(r[TEXT], r[SRC])) + ["", "", ""] for r in rows]
    rows = reorder(rows, header)
    fresh = [r for r, there in zip(rows, flags) if not there]
    if fresh: ws.append_rows(fresh, value_input_option="RAW")
    print(f"POST wrote {len(fresh)} new rows ({len(rows) - len(fresh)} already there); offering {len(rows)} to the email queue")
    history.export(ws.spreadsheet, conn)                  # durable copy of every post and job in the Sheet
    if os.getenv("EMAILS", "no") != "yes":
        print("POST emails not queued (EMAILS!=yes): rows are in the sheet for you to review"); return
    from mailer import send_applications
    tracker.sync_status(ws, send_applications(ws.spreadsheet, rows, header))


if __name__ == "__main__":
    main([a for a in sys.argv[1:] if a.startswith("http")], os.getenv("WRITE", "no") == "yes")
