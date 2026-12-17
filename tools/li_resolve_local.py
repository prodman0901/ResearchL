"""Run this on YOUR computer (your home internet is not rate-limited by LinkedIn like GitHub's servers are).
Needs only Python 3 and `pip install requests`. No passwords, no keys, no login.

  1. In your Google Sheet open the tab  li_pending  ->  File > Download > Comma-separated values (.csv)
  2. python li_resolve_local.py li_pending.csv          (keep it running; it paces itself and can be stopped/restarted)
  3. It writes  li_employer_links.csv.  In the sheet open the tab  li_employer_links  ->  File > Import > Upload
     -> 'Append to current sheet' (untick 'convert text to numbers').  The next apply pass uses the links automatically."""
import csv, html, re, sys, time, os
from urllib.parse import urlparse, parse_qs, unquote
import requests

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
      "Accept-Language": "en-US,en;q=0.9"}
OUT = "li_employer_links.csv"


def employer_url(jid):
    r = requests.get(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{jid}", headers=UA, timeout=25)
    if r.status_code in (429, 999):
        return None
    if r.status_code != 200:
        return ""
    t = html.unescape(r.text)
    cands = []
    m = re.search(r'id="applyUrl"[^>]*>\s*<!--"?([^"<>]+)"?-->', t)
    if m: cands.append(m.group(1))
    for tag in re.findall(r"<a\b[^>]*>", t):
        if "offsite" in tag or "externalApply" in tag:
            h = re.search(r'href="([^"]+)"', tag)
            if h: cands.append(h.group(1))
    for link in cands:
        q = parse_qs(urlparse(link).query)
        for k in ("url", "applyUrl"):
            if q.get(k): return unquote(q[k][0])
        if "linkedin.com" not in link: return link
    return ""


def main(path):
    rows = list(csv.DictReader(open(path, newline="", encoding="utf-8")))
    done = set()
    if os.path.exists(OUT):
        done = {r[0] for r in csv.reader(open(OUT, newline="", encoding="utf-8"))}
    new = not os.path.exists(OUT)
    f = open(OUT, "a", newline="", encoding="utf-8"); w = csv.writer(f)
    if new: w.writerow(["job_id", "employer_url", "checked"])
    todo = [r for r in rows if r["job_id"] not in done]
    print(f"{len(todo)} LinkedIn roles to check ({len(done)} already done)")
    found = limited = 0
    for i, r in enumerate(todo, 1):
        u = employer_url(r["job_id"])
        while u is None:                                   # rate limited: wait and retry the same one
            limited += 1; wait = min(600, 30 * limited); print(f"  rate limited, waiting {wait}s"); time.sleep(wait); u = employer_url(r["job_id"])
        limited = 0
        found += bool(u)
        w.writerow([r["job_id"], u, time.strftime("%Y-%m-%d %H:%M")]); f.flush()
        if i % 20 == 0: print(f"  {i}/{len(todo)} checked, {found} employer links")
        time.sleep(3)
    print(f"done: {found} employer links in {OUT}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "li_pending.csv")
