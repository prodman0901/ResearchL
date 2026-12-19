"""Read-only: wide keyless search for LinkedIn hiring posts (roles x cities x phrases), then open each post and extract what it says.
Prints one FOUND line per post that reads as a live product opening; nothing is written to the sheet."""
import itertools, random, re, sys, time
from playwright.sync_api import sync_playwright
import browser_search
from rssjobs import classify, extract

ROLES = ['"product manager"', '"senior product manager"', '"product manager" fintech', '"product manager" AI', '"product manager" payments', '"product manager" growth']
CITIES = ["Bangalore", "Mumbai", "Delhi NCR", "Gurgaon", "Hyderabad", "Pune", "Chennai", "Noida", "India remote"]
PHRASES = ['"we are hiring"', '"we\'re hiring"', '"hiring" "apply"', '"opening" "send your resume"']
random.seed(7)
combos = list(itertools.product(ROLES, CITIES, PHRASES)); random.shuffle(combos)
N = int(sys.argv[1]) if len(sys.argv) > 1 else 30
queries = [f"{ph} {role} {city} site:linkedin.com/posts" for role, city, ph in combos[:N]]
print(f"FIND {len(queries)} queries", flush=True)
posts = browser_search.search(queries)
print(f"FIND {len(posts)} candidate posts from search", flush=True)

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?:\+?91[\s-]?)?[6-9]\d{9}")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
kept = rejected = failed = 0
reasons = {}
with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox", "--disable-blink-features=AutomationControlled"])
    for it in posts:
        ctx = b.new_context(user_agent=UA, locale="en-IN")
        pg = ctx.new_page()
        try:
            pg.goto(it["link"], wait_until="domcontentloaded", timeout=30000)
            pg.wait_for_timeout(2000)
            html = pg.content()
            if re.search(r"authwall|Sign in to view|join to view", pg.url + html[:20000], re.I):
                failed += 1; continue
            meta = lambda n: (re.search(r'<meta[^>]+(?:property|name)="%s"[^>]+content="([^"]*)"' % n, html) or [None, ""])[1]
            text = re.sub(r"\s+", " ", (meta("og:description") or meta("description") or pg.inner_text("body")[:1500]))
            title = re.sub(r"\s+", " ", pg.title() or it["title"])
            rec = {"title": title, "text": text, "kind": "alerts", "link": it["link"]}
            ok, why = classify.is_job(rec)
            x = extract.extract(rec) if ok else {}
            india = bool(re.search(r"india|bengaluru|bangalore|mumbai|delhi|gurgaon|gurugram|noida|hyderabad|pune|chennai|kolkata|remote", f"{title} {text}", re.I))
            if not ok or not india:
                rejected += 1; reasons[why or "not India/remote"] = reasons.get(why or "not India/remote", 0) + 1; continue
            kept += 1
            age = it.get("age_days")
            print(f"FOUND age={'?' if age is None else round(age)}d | {x.get('role','')[:50]} | {x.get('company','')[:24]} | {x.get('location','')[:22]} | {x.get('exp','')[:14]} | "
                  f"emails={sorted(set(EMAIL.findall(text)))[:2]} phones={sorted(set(PHONE.findall(text)))[:1]} | {it['link']}", flush=True)
        except Exception as e:
            failed += 1
        finally:
            ctx.close()
        time.sleep(random.uniform(2, 4))
    b.close()
print(f"FIND done: {kept} kept, {rejected} rejected {reasons}, {failed} could not be opened")
