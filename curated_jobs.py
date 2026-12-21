"""Direct job pages (Lever, Rippling, Workable, Ashby, Greenhouse, any careers page) -> Sheet1 through the normal post path, so they get the same row,
history, resume and auto-apply handling. Links come from the command line, the LINKS env, or curated_links.txt (one per line, '#' comments).
FORCE_ADD=yes (set by the workflow's `force` input) keeps a role even when it names no Indian city, asks 7+ years or is in pharma."""
import os, re, sys
from playwright.sync_api import sync_playwright
import add_posts

UA = add_posts.UA
CLOSED = re.compile(r"not available anymore|no longer (?:available|accepting|open)|404|not found|position (?:has been|is) (?:filled|closed)|job (?:is )?closed|expired", re.I)


def links_from(argv):
    out = list(argv)
    out += re.split(r"\s+", os.getenv("LINKS", "").strip())
    try:
        out += [l.split("#")[0].strip() for l in open("curated_links.txt") if l.strip() and not l.lstrip().startswith("#")]
    except FileNotFoundError:
        pass
    seen, res = set(), []
    for l in out:
        if l.startswith("http") and l not in seen:
            seen.add(l); res.append(l)
    return res


def company_of(url, title, site):
    if site: return site
    m = re.search(r"(?:lever\.co|ashbyhq\.com|greenhouse\.io|workable\.com/(?:view|j)|rippling\.com)/(?:[^/]+/)?([a-z0-9-]+)", url)
    t = re.search(r"\bat ([A-Z][\w&.\- ]{1,30})$", title or "")
    return t.group(1) if t else (m.group(1).replace("-", " ").title() if m else "")


def read(urls):
    out = []
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context(user_agent=UA, locale="en-IN"); pg = ctx.new_page()
        for u in urls:
            try:
                pg.goto(u, timeout=45000, wait_until="domcontentloaded")
                try: pg.wait_for_load_state("networkidle", timeout=15000)
                except Exception: pass
                pg.wait_for_timeout(3500)
                if "lnkd.in" in pg.url or "not on LinkedIn" in (pg.inner_text("body")[:300] if pg.query_selector("body") else ""):      # LinkedIn's interstitial: follow the real link
                    ext = pg.evaluate("() => { const a=[...document.querySelectorAll('a[href]')].map(x=>x.href).find(h=>!/linkedin\\.com|lnkd\\.in\\/?$/.test(h)&&/^https?:/.test(h)); return a||''; }")
                    if ext:
                        pg.goto(ext, timeout=45000, wait_until="domcontentloaded"); pg.wait_for_timeout(4000)
                title = (pg.title() or "").strip()
                site = pg.evaluate("() => (document.querySelector('meta[property=\"og:site_name\"]')||{}).content || ''")
                h1 = pg.evaluate("() => (document.querySelector('h1')||{}).innerText || ''")
                body = re.sub(r"[ \t]+", " ", pg.evaluate("() => document.body.innerText || ''"))[:6000]
                if CLOSED.search(f"{title} {body[:600]}"):
                    print(f"CURATED closed or missing, skipped: {u[:90]}"); continue
                role = (h1 or title).strip()
                co = company_of(pg.url, title, site)
                text = f"We're hiring: {role} at {co}.\n{body[:3500]}\nApply: {pg.url}"
                out.append(dict(src=u, url=pg.url, title=role, text=text, author=co, profile=""))
                print(f"CURATED read: {role[:70]} | {co} | {len(body)} chars | {pg.url[:90]}")
            except Exception as e:
                print(f"CURATED could not read {u[:90]}: {str(e)[:100]}")
        b.close()
    return out


if __name__ == "__main__":
    urls = links_from(sys.argv[1:])
    print(f"CURATED {len(urls)} links")
    os.environ.setdefault("LENIENT_ADD", "yes")
    posts = read(urls)
    add_posts.process(posts, os.getenv("WRITE", "no") == "yes", len(urls))
