"""Read-only: open public LinkedIn post URLs in a headless browser from a runner and report what the page shows (no login)."""
import re, sys, time, random
from playwright.sync_api import sync_playwright

URLS = sys.argv[1:]
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?:\+?91[\s-]?)?[6-9]\d{9}")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox", "--disable-blink-features=AutomationControlled"])
    for u in URLS:
        ctx = b.new_context(user_agent=UA, locale="en-IN")
        pg = ctx.new_page()
        try:
            r = pg.goto(u, wait_until="domcontentloaded", timeout=30000)
            pg.wait_for_timeout(2500)
            html = pg.content()
            meta = lambda n: (re.search(r'<meta[^>]+(?:property|name)="%s"[^>]+content="([^"]*)"' % n, html) or [None, ""])[1]
            wall = bool(re.search(r"authwall|Sign in to view|join to view|checkpoint/challenge", pg.url + html[:20000], re.I))
            body = re.sub(r"\s+", " ", pg.inner_text("body"))[:3000] if not wall else ""
            desc = meta("og:description") or meta("description")
            text = (desc + " " + body)
            print(f"VERIFY status={r.status if r else None} wall={wall} url={u[:90]}")
            print("   title:", (pg.title() or "")[:120])
            print("   text :", re.sub(r"\s+", " ", desc or body)[:420])
            print("   emails:", sorted(set(EMAIL.findall(text)))[:4], "phones:", sorted(set(PHONE.findall(text)))[:3])
        except Exception as e:
            print(f"VERIFY error {type(e).__name__}: {str(e)[:100]} url={u[:90]}")
        ctx.close()
        time.sleep(random.uniform(3, 6))
    b.close()
