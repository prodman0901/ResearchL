"""LinkedIn public job page -> the employer's own apply URL, without a browser.
LinkedIn's public (guest) posting endpoint carries the off-site apply link of jobs that are applied for on the company's site:
  https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/<id>  ->  <code id="applyUrl">..externalApply/<id>?url=<employer url>..</code>
(the same trick the open-source LinkedIn job scrapers use). Easy Apply jobs have no such link and return ''."""
import re, html
from urllib.parse import urlparse, parse_qs, unquote
import requests

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
      "Accept-Language": "en-US,en;q=0.9"}


def job_id(url):
    m = re.search(r"(?:/view/|currentJobId=|jobs/)(?:[^/?]*-)?(\d{8,})", url)
    return m.group(1) if m else ""


def employer_url(url):
    jid = job_id(url)
    if not jid:
        return ""
    try:
        r = requests.get(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{jid}", headers=UA, timeout=20)
        if r.status_code == 429 or r.status_code == 999:
            return None                                    # rate limited: caller backs off and retries later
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
            if link:
                q = parse_qs(urlparse(link).query)
                for k in ("url", "applyUrl"):
                    if q.get(k):
                        return unquote(q[k][0])
                if "linkedin.com" not in link:
                    return link
    except Exception:
        pass
    return ""
