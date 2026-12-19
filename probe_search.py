"""Read-only probe: can a real headless browser on a GitHub runner search the web with no API key?
Tries several engines with the same query and prints how many linkedin.com/posts or /jobs links each returns."""
import re, sys, time
from urllib.parse import quote_plus, unquote
from playwright.sync_api import sync_playwright

Q = '"we are hiring" "product manager" India site:linkedin.com/posts'
ENGINES = {
    "google": "https://www.google.com/search?q={q}&num=20&hl=en",
    "bing": "https://www.bing.com/search?q={q}&count=30&setlang=en",
    "ddg_html": "https://html.duckduckgo.com/html/?q={q}",
    "ddg_lite": "https://lite.duckduckgo.com/lite/?q={q}",
    "brave": "https://search.brave.com/search?q={q}&source=web",
    "startpage": "https://www.startpage.com/do/search?q={q}",
    "yahoo": "https://search.yahoo.com/search?p={q}&n=30",
    "ecosia": "https://www.ecosia.org/search?q={q}",
    "yandex": "https://yandex.com/search/?text={q}",
}
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
LI = re.compile(r"https?://[a-z.]*linkedin\.com/(?:posts|feed/update|jobs/view|pulse)/[^\s\"'<>&?#]+", re.I)

with sync_playwright() as p:
    b = p.chromium.launch(args=["--disable-blink-features=AutomationControlled", "--no-sandbox"])
    for name, url in ENGINES.items():
        ctx = b.new_context(user_agent=UA, locale="en-IN", viewport={"width": 1366, "height": 900})
        ctx.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>undefined})")
        pg = ctx.new_page()
        try:
            pg.goto(url.format(q=quote_plus(Q)), wait_until="domcontentloaded", timeout=30000)
            pg.wait_for_timeout(2500)
            html = pg.content()
            title = (pg.title() or "")[:60]
            blocked = bool(re.search(r"captcha|unusual traffic|verify you are|are you a robot|access denied|consent\.google", html, re.I))
            links = {unquote(m) for m in LI.findall(html)}
            print(f"PROBE {name:9} title={title!r:64} blocked={blocked} linkedin_links={len(links)} html={len(html)}")
            for l in list(links)[:2]:
                print("      ", l[:110])
        except Exception as e:
            print(f"PROBE {name:9} error {type(e).__name__}: {str(e)[:90]}")
        ctx.close()
        time.sleep(2)
    b.close()
