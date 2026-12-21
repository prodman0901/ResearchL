"""Resolve lnkd.in / linkedin.com post links in a headless browser, read each post page, keep live product openings (India/remote),
and (WRITE=yes) add them to Sheet1 through the normal path + email queue. Default is a read-only preview."""
import json, os, re, sys, time, random, unicodedata
from datetime import datetime, timezone
from playwright.sync_api import sync_playwright
from rssjobs import classify, extract, posts as lp, db as rdb, history
import roles
from roles import PHARMA_RE, too_senior

FOREIGN = re.compile(r"\b(united states|usa|u\.s\.|new york|san francisco|seattle|austin|boston|london|united kingdom|\buk\b|germany|berlin|france|paris|netherlands|amsterdam|dubai|uae|abu dhabi|saudi|singapore|canada|toronto|vancouver|australia|sydney|melbourne|ireland|dublin|spain|portugal|poland|brazil|mexico|japan|tokyo|hong kong|philippines|nigeria|south africa|europe|emea|apac|latam)\b", re.I)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
from india import INDIA_RE as INDIA          # every Indian city / state capital named in india.py; 'remote' alone is not enough here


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


def process(seen_posts, write, total=None):
    """seen_posts: dicts {src,url,title,text,author,profile}. Returns {src: (verdict, why)} and, when write, adds the apply-worthy ones."""
    total = total or len(seen_posts)
    result = {}
    keep, conn = [], rdb.connect(os.getenv("RSS_DB", "data/rssjobs.db"))
    for x in seen_posts:
        P = lp.parse(x["url"], x["text"], x["title"], x["author"], x["profile"], source="shared-post", query=x["src"])
        P["url_resolved"] = x["url"]
        rdb.store_post(conn, P, relevant=lp.relevant)                 # local cache only; the sheet gets just the roles you would apply to
        loc = bool(INDIA.search(f"{x['title']} {x['text']}"))
        rel = [j for j in P["jobs"] if lp.relevant(j) and roles.strict_pm_title(j["role"])]      # every post is read first: only real Product Manager titles go on
        pharma = bool(PHARMA_RE.search(f"{x['title']} {x['text'][:1500]} {P['company']} {x['author']}"))
        senior = too_senior(x["text"][:3000])
        forced = os.getenv("FORCE_ADD", "no") == "yes"                 # the user asked for these links: only a missing PM role still blocks
        lenient = os.getenv("LENIENT_ADD", "no") == "yes"              # links the user shares: info that is simply absent (city, experience, hiring words) never skips; only a clear mismatch does
        foreign = bool(FOREIGN.search(f"{x['title']} {x['text'][:1500]}")) and not INDIA.search(f"{x['title']} {x['text'][:1500]}")
        if lenient:
            ok = bool(rel) and not pharma and not senior and not foreign
        else:
            ok = bool(rel) and P["is_hiring"] and loc and not pharma and not senior
        verdict = "KEEP" if (rel and forced) or ok else "SKIP"
        why = "" if verdict == "KEEP" else ("not hiring" if not P["is_hiring"] else "no relevant PM role" if not rel else "pharma / life sciences" if pharma else "asks 7+ years" if senior else "outside India" if (lenient and foreign) else "no named Indian place")
        print(f"POST {verdict} {why} | {P['post_type']} | author={x['author'][:22]} ({P['author_type']}) | company={P['company'][:20]} | jobs={[(j['role'][:22], j['experience']) for j in P['jobs']][:5]} | relevant={len(rel)} | "
              f"app={P['application']['application_method']} {P['application']['application_email'][:30]} | tags={P['hashtags'][:50]} | {x['url'][:100]}")
        result[x["src"]] = (verdict, why)
        if verdict != "KEEP":
            conn.execute("UPDATE jobs SET relevant=0 WHERE post_id=?", (P["post_id"],))     # not apply-worthy: never exported to the history tabs
        if verdict == "KEEP": keep.append((x, P, rel))
    conn.commit()
    print(f"POST summary: {len(seen_posts)} read of {total}, {len(keep)} keep, {sum(len(r) for _, _, r in keep)} relevant jobs")
    if not write or not keep:
        return result
    import geo, tracker
    from tracker import LEGACY, reorder, to_row
    ws = tracker.open_sheet(); header = ws.row_values(1)
    have = set(ws.col_values(tracker.sheet_col(ws, "post_url")))
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    rows, flags = [], []
    for x, P, rel in keep:
        m = re.search(r"(?:activity|share|ugcPost)[-:](\d{18,19})", x["url"])
        posted = datetime.fromtimestamp((int(m.group(1)) >> 22) / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M") if m else ""
        for n, J in enumerate(rel):                                   # one sheet row per relevant job; the post URL stays the key
            url = x["url"] if len(rel) == 1 else f"{x['url']}#job{n + 1}"
            body = f"{J['role']} | {J.get('company') or P['company']} | {J.get('location', '')}\n{J.get('experience', '')}\n{x['text'][:4500]}"
            p = {"content": body, "postedAt": posted, "author": {"name": x["author"], "linkedinUrl": x["profile"]}, "linkedinUrl": url, "engagement": {}}
            rows.append(to_row("shared-post", p, now)); flags.append(url in have)
    TEXT, SRC, LINK = LEGACY.index("text"), LEGACY.index("source"), LEGACY.index("resume_link")
    rows = [r[:LINK] + [""] * (LINK - len(r)) + [""] + list(geo.locate(r[TEXT], r[SRC])) + ["", "", ""] for r in rows]
    rows = reorder(rows, header)
    fresh = [r for r, there in zip(rows, flags) if not there]
    if fresh: tracker.append_verified(ws, fresh)
    print(f"POST wrote {len(fresh)} new rows ({len(rows) - len(fresh)} already there)")
    history.export(ws.spreadsheet, conn)                              # durable record: only posts with at least one apply-worthy job
    if os.getenv("EMAILS", "no") != "yes":
        print("POST emails not queued (EMAILS!=yes): rows are in the sheet for you to review"); return result
    from mailer import send_applications
    tracker.sync_status(ws, send_applications(ws.spreadsheet, rows, header))
    return result


def main(links, write):
    os.environ.setdefault("LENIENT_ADD", "yes")                    # links you share are added unless clearly wrong
    process(read(links), write, len(links))


if __name__ == "__main__":
    main([a for a in sys.argv[1:] if a.startswith("http")], os.getenv("WRITE", "no") == "yes")
