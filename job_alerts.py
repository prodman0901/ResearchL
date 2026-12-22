"""Job-alert emails -> job rows. You set alerts on LinkedIn, Naukri, Indeed, Glassdoor, iimjobs, foundit, Instahyre, Cutshort, Wellfound,
Hirist, Shine, Google... for product roles; they arrive in your Gmail. This reads the last few days of those emails over IMAP
(the mailbox of SMTP_USER, same app password the mailer uses), takes every product-role link in them and returns sources.job(...) rows,
which flow through the normal pipeline (dedupe, resume, apply). Read-only: nothing is deleted, marked read or replied to."""
import email, html, imaplib, os, re, sys
from datetime import datetime, timedelta, timezone
from email.header import decode_header, make_header
from urllib.parse import urlparse, parse_qs, unquote

import sources as S
from roles import ROLE_RE, excluded

SENDERS = re.compile(r"linkedin\.com|naukri|indeed|glassdoor|iimjobs|foundit|monster|instahyre|cutshort|wellfound|angel\.co|hirist|shine\.com|"
                     r"timesjobs|apna|jobhai|ziprecruiter|simplyhired|careerbuilder|google|jooble|adzuna|bayt|gulftalent|jobstreet|seek\.|"
                     r"workindia|internshala|unstop|hackerearth|remote(ok|ive)|weworkremotely|himalayas|otta|builtin|greenhouse|lever\.co|ashby", re.I)
LINK_OK = re.compile(r"linkedin\.com/(comm/)?jobs/view/|naukri\.com/job-listings|indeed\.[a-z.]+/(rc/clk|viewjob|pagead|m/viewjob)|glassdoor\.[a-z.]+/(job-listing|partner/jobListing)|"
                     r"iimjobs\.com/j/|foundit\.in/job|instahyre\.com/job|cutshort\.io/job|wellfound\.com/(jobs|company)|hirist\.(tech|com)/j/|shine\.com/jobs|"
                     r"timesjobs\.com|apna\.co/job|jooble\.|adzuna\.|bayt\.com/.*job|google\.com/search.*htidocid|greenhouse\.io|lever\.co|ashbyhq\.com|"
                     r"remoteok|remotive|weworkremotely\.com/remote-jobs|himalayas\.app/jobs|builtin\.com/job|otta\.com/jobs|unstop\.com", re.I)
SOCIAL = re.compile(r"facebook|twitter|youtube|instagram|unsubscribe|preferences|help\.|/legal|privacy|play\.google|apps\.apple|mailto:", re.I)
A_TAG = re.compile(r'<a\b[^>]*?href="([^"]+)"[^>]*>(.*?)</a>', re.I | re.S)
TAG = re.compile(r"<[^>]+>")
DAYS = int(os.getenv("JOB_ALERT_DAYS", "30"))        # last month only


def _clean(u):
    u = html.unescape(u)
    m = re.search(r"linkedin\.com/(?:comm/)?jobs/view/(?:[^/?]*-)?(\d{8,})", u)
    if m:
        return f"https://www.linkedin.com/jobs/view/{m.group(1)}"
    q = parse_qs(urlparse(u).query)
    for k in ("url", "u", "redirect", "target"):
        if q.get(k) and q[k][0].startswith("http"):
            return unquote(q[k][0])
    return u.split("&utm_")[0]


def _resolve(u):
    import requests
    try:
        r = requests.get(u, headers={"User-Agent": "Mozilla/5.0"}, timeout=15, allow_redirects=True, stream=True)
        final = r.url; r.close()
        return _clean(final)
    except Exception:
        return ""


def _parts(em):
    out = []
    for p in em.walk():
        if p.get_content_type() in ("text/html", "text/plain"):
            try:
                out.append((p.get_content_type(), p.get_payload(decode=True).decode(p.get_content_charset() or "utf-8", "ignore")))
            except Exception:
                pass
    return out


def collect(max_emails=3000):
    user, pw = os.getenv("SMTP_USER", "").strip().strip("'\""), re.sub(r"[^A-Za-z0-9]", "", os.getenv("SMTP_APP_PASSWORD", ""))   # quotes / spaces / dashes pasted around the app password break IMAP login
    if not user or not pw:
        return []
    jobs, seen, resolved, ids = [], set(), 0, []
    try:
        m = imaplib.IMAP4_SSL("imap.gmail.com"); m.login(user, pw); m.select("INBOX", readonly=True)
        since = (datetime.now(timezone.utc) - timedelta(days=DAYS)).strftime("%d-%b-%Y")
        typ, data = m.search(None, f"(SINCE {since})")
        ids = data[0].split()[-max_emails:] if typ == "OK" else []
        for num in reversed(ids):
            hd = email.message_from_bytes(m.fetch(num, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])")[1][0][1])      # headers first: skip everything that is not an alert
            frm = str(make_header(decode_header(hd.get("From", ""))))
            if not SENDERS.search(frm) or re.search(r"security code|verify|password|thank you for your application|thanks for applying|delivery status", str(make_header(decode_header(hd.get("Subject", "")))), re.I):
                continue
            em = email.message_from_bytes(m.fetch(num, "(BODY.PEEK[])")[1][0][1])
            site = re.sub(r"^.*?@", "", re.search(r"[\w.+-]+@[\w.-]+", frm).group(0)) if re.search(r"[\w.+-]+@[\w.-]+", frm) else "alert"
            site = ".".join(site.split(".")[-2:]).split(".")[0].title()
            for ctype, body in _parts(em):
                if ctype != "text/html":
                    continue
                for mt in A_TAG.finditer(body):
                    href, inner = mt.group(1), html.unescape(TAG.sub(" ", mt.group(2)))
                    title = re.sub(r"\s+", " ", inner).strip()
                    link = _clean(href)
                    if len(title) < 6 or len(title) > 160 or link in seen:
                        continue
                    if not ROLE_RE.search(title) or excluded(title):
                        continue
                    if not LINK_OK.search(link):
                        if SOCIAL.search(link) or resolved >= 60:
                            continue
                        link = _resolve(link); resolved += 1                  # tracking redirect (tr.naukri.com, click.*, links.*): follow it
                        if not link or not LINK_OK.search(link) or link in seen:
                            continue
                    after = html.unescape(TAG.sub("\n", re.sub(r"<(style|script)[^>]*>.*?</\1>", " ", body[mt.end(): mt.end() + 900], flags=re.S | re.I)))
                    after = re.sub(r"<[^>]*$", "", after)
                    lines = [re.sub(r"\s+", " ", x).strip() for x in after.splitlines() if len(x.strip()) > 1][:4]
                    company = lines[0] if lines else ""
                    location = next((x for x in lines[1:] if re.search(r"india|bengaluru|bangalore|mumbai|delhi|hyderabad|pune|chennai|gurugram|gurgaon|noida|remote|kolkata|ahmedabad", x, re.I)), lines[1] if len(lines) > 1 else "")
                    seen.add(link)
                    jobs.append(S.job(f"Email alert: {site}", title, company, location, "", link, link, " | ".join(lines)))
        m.logout()
    except Exception as e:
        print(f"[warn] job alerts: {str(e)[:120]}", file=sys.stderr)
    print(f"job alerts: {len(jobs)} product-role links found in {len(ids)} emails (last {DAYS} days)")
    return jobs


if __name__ == "__main__":
    js = collect()
    import collections
    print("ALERT by site:", collections.Counter(j["source"] for j in js).most_common())
    for j in js[:12]:
        print("ALERT|", j["source"], "|", j["title"][:50], "|", j["company"][:25], "|", j["location"][:25], "|", j["url"][:70])


def diagnose():
    """Counts of alert emails by sender and sample subjects / links (read-only)."""
    import collections
    user, pw = os.getenv("SMTP_USER", "").strip().strip("'\""), re.sub(r"[^A-Za-z0-9]", "", os.getenv("SMTP_APP_PASSWORD", ""))   # quotes / spaces / dashes pasted around the app password break IMAP login
    m = imaplib.IMAP4_SSL("imap.gmail.com"); m.login(user, pw); m.select("INBOX", readonly=True)
    since = (datetime.now(timezone.utc) - timedelta(days=DAYS)).strftime("%d-%b-%Y")
    ids = m.search(None, f"(SINCE {since})")[1][0].split()
    print("DIAG emails in window:", len(ids))
    by, subj, hosts = collections.Counter(), collections.defaultdict(list), collections.Counter()
    for num in ids[-400:]:
        em = email.message_from_bytes(m.fetch(num, "(BODY.PEEK[])")[1][0][1])
        frm = str(make_header(decode_header(em.get("From", ""))))
        if not SENDERS.search(frm): continue
        dom = (re.search(r"@([\w.-]+)", frm) or [0, "?"])[1]
        by[dom] += 1
        if len(subj[dom]) < 2: subj[dom].append(str(make_header(decode_header(em.get("Subject", ""))))[:70])
        for ctype, body in _parts(em):
            if ctype == "text/html":
                for mt in A_TAG.finditer(body):
                    hosts[urlparse(html.unescape(mt.group(1))).netloc] += 1
    print("DIAG alert emails by sender:", by.most_common(12))
    for d, s in list(subj.items())[:10]: print("DIAG subj|", d, "|", s)
    print("DIAG link hosts:", hosts.most_common(12))


if __name__ == "__main__" and os.getenv("DIAG"):
    diagnose()
