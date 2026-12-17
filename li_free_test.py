"""Read-only measurement of each free LinkedIn approach. Writes nothing to the sheet."""
import re, sys, time
import li_free, tracker
from roles import ROLE_RE, excluded

INDIA = re.compile(r"india|bengaluru|bangalore|mumbai|delhi|gurgaon|gurugram|noida|hyderabad|pune|chennai|kolkata", re.I)

def report(name, items, secs):
    prod = [i for i in items if ROLE_RE.search(i["content"][:300]) and not excluded(i["content"])]
    kept = [i for i in items if tracker.keep(i)]
    ind = [i for i in prod if INDIA.search(i["content"])]
    em = [i for i in prod if tracker.extract_contacts(i["content"])[0]]
    ap = [i for i in prod if i.get("_apply") or tracker.extract_contacts(i["content"])[2]]
    print(f"\n=== {name}: total={len(items)} product_roles={len(prod)} tracker.keep={len(kept)} india={len(ind)} "
          f"with_email={len(em)} with_apply_link={len(ap)} secs={secs:.0f}")
    for i in prod[:3]:
        r = tracker.to_row("test", i, "now")
        print("  SAMPLE:", r[3], "|", r[14], "|", r[8][:80], "|", r[6], "|", i["content"][:100].replace("\n", " "))
    sys.stdout.flush()

def run(name, fn):
    t = time.time()
    try:
        report(name, fn(), time.time() - t)
    except Exception as e:
        print(f"\n=== {name}: ERROR {type(e).__name__}: {e}")

run("1 guest_jobs (India)", lambda: li_free.guest_jobs(titles=li_free.load_titles(limit=4), locations=["India", "Bengaluru", "Gurugram"], pages=2, max_detail=30,
                                                       role_filter=lambda t: bool(ROLE_RE.search(t)) and not excluded(t)))
run("2a web_posts ddg", lambda: li_free.web_posts(engines=("ddg",), max_pages=25))
run("2b web_posts bing", lambda: li_free.web_posts(engines=("bing",), max_pages=25))
run("2c web_posts yahoo", lambda: li_free.web_posts(engines=("yahoo",), max_pages=25))
run("2d web_posts mojeek", lambda: li_free.web_posts(engines=("mojeek",), max_pages=25))
import requests
for nm, u in (("bing", "https://www.bing.com/search?q=site%3Alinkedin.com%2Fposts+hiring+%22product+manager%22+India"),):
    r = requests.get(u, headers=li_free.UA, timeout=20)
    print("DEBUG", nm, r.status_code, len(r.text), "linkedin.com count", r.text.count("linkedin.com"), re.findall(r"<title>(.*?)</title>", r.text)[:1], re.findall(r"https?://[^\s\"<]*linkedin\.com/[^\s\"<]{0,60}", r.text)[:5], re.findall(r'u=a1[A-Za-z0-9_-]{10}', r.text)[:2])
r = requests.get("https://www.linkedin.com/posts/test", headers=li_free.UA, timeout=20); print("DEBUG li posts status", r.status_code)
import os
if os.getenv("BRAVE_API_KEY"):
    run("2c web_posts brave", lambda: li_free.web_posts(engines=("brave",), max_pages=25))
print("\nSTATS:", li_free.STATS)
