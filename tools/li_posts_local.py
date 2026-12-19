"""Run this on YOUR computer, in YOUR own browser. It reads LinkedIn's post search the way you would (scrolling a few pages) and saves
the posts it sees to a CSV that you import into the sheet tab 'post_inbox'. GitHub's servers are blocked by LinkedIn; your home connection is not.

SETUP (once):   pip install playwright   then   playwright install chromium
RUN:            python li_posts_local.py                       (a browser window opens; log in to LinkedIn YOURSELF the first time, then leave it)
                python li_posts_local.py --scrolls 4 --max 40   (optional limits)
OUTPUT:         li_posts_export.csv  -> open your sheet, tab post_inbox -> File > Import > Upload -> 'Append to current sheet'.
                Within about two hours (or sooner: Actions > Post inbox > Run workflow) each post is checked and only the roles you would apply to land in Sheet1.

Your password is typed only into LinkedIn's own page; this script never sees or stores it (the browser keeps its own session in ./li_profile).
IMPORTANT: this automates your own LinkedIn account, which LinkedIn's terms do not allow and can lead to the account being limited. Keep it light:
a few runs a week, the default pace, never leave it running. If LinkedIn shows a security check, stop and finish it by hand."""
import argparse, csv, random, re, sys, time
from datetime import datetime, timezone
from urllib.parse import quote
from playwright.sync_api import sync_playwright

QUERIES = ['"hiring" "product manager" India', '"we are hiring" "product manager" Bangalore', '"hiring" "senior product manager" India',
           '"hiring" "product manager" fintech', '"hiring" "product manager" Mumbai', '"hiring" "product manager" Hyderabad Pune Gurgaon', '"hiring" "PM-2" OR "product manager II"']
JS = """() => [...document.querySelectorAll('[data-urn^="urn:li:activity"], [data-id^="urn:li:activity"]')].map(e => ({
  urn: e.getAttribute('data-urn') || e.getAttribute('data-id'), text: (e.innerText || '').slice(0, 3500)}))"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--queries", nargs="*", default=QUERIES)
    ap.add_argument("--scrolls", type=int, default=3)
    ap.add_argument("--max", type=int, default=40)
    ap.add_argument("--out", default="li_posts_export.csv")
    a = ap.parse_args()
    seen, rows = set(), []
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context("li_profile", headless=False, viewport={"width": 1300, "height": 900})
        pg = ctx.new_page()
        pg.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded")
        print("If LinkedIn asks you to log in, do it in the window now. Waiting up to 5 minutes...")
        for _ in range(100):
            if "linkedin.com/feed" in pg.url and "login" not in pg.url and "checkpoint" not in pg.url: break
            time.sleep(3)
        else:
            print("Not logged in; stopping."); return
        for q in a.queries:
            if len(rows) >= a.max: break
            url = ("https://www.linkedin.com/search/results/content/?keywords=" + quote(q) +
                   '&datePosted=%22past-week%22&sortBy=%22date_posted%22&origin=FACETED_SEARCH')
            pg.goto(url, wait_until="domcontentloaded"); time.sleep(random.uniform(4, 7))
            if re.search(r"checkpoint|authwall|challenge", pg.url):
                print("LinkedIn shows a security check: finish it in the window, then run again."); break
            for _ in range(a.scrolls):
                for b in pg.query_selector_all("button:has-text('more')")[:12]:       # expand truncated posts
                    try: b.click(timeout=800)
                    except Exception: pass
                pg.mouse.wheel(0, random.randint(1400, 2200)); time.sleep(random.uniform(3, 6))
            n0 = len(rows)
            for it in pg.evaluate(JS):
                m = re.search(r"urn:li:activity:(\d+)", it["urn"] or "")
                if not m or m.group(1) in seen: continue
                seen.add(m.group(1))
                rows.append([f"https://www.linkedin.com/feed/update/urn:li:activity:{m.group(1)}/", re.sub(r"[ \t]+", " ", it["text"]).strip(), "", "",
                             datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), "", "local-export"])
            print(f"{q!r}: +{len(rows) - n0} posts (total {len(rows)})")
        ctx.close()
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows[:a.max])
    print(f"Wrote {min(len(rows), a.max)} posts to {a.out}. Import it into the 'post_inbox' tab (File > Import > Append to current sheet).")


if __name__ == "__main__":
    main()
