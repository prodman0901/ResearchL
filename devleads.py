"""Dev-project leads: companies/people who likely need apps, websites, ETL, AI workflows, MCPs, analytics or FDE-type custom work.
Free sources only (HN, Reddit, remote job feeds, funding news). Leads go to tab 'dev_leads'; a separate sender (dev_send.py) emails them.
Never touches Upwork/Fiverr etc. Usage: python devleads.py collect"""
import html, json, os, re, sys, time
from datetime import datetime, timezone
import requests

TAB = "dev_leads"
HEADER = ["email", "status", "company", "name", "pitch", "signal", "source", "lead_url", "first_sent", "followup1_sent", "followup2_sent",
          "followup3_sent", "followup4_sent", "followup5_sent", "message_id", "subject", "body", "sender", "found", "country", "tier"]
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
JUNK = re.compile(r"(no-?reply|donotreply|privacy@|abuse@|unsubscribe|example\.com|\.(png|jpg|gif)$)", re.I)
UA = {"User-Agent": "Mozilla/5.0 (compatible; lead-research-script)", "Accept": "application/json"}


def pitches():
    out = []
    for ln in open(os.path.join(os.path.dirname(__file__), "dev_keywords.txt")):
        if "|" in ln and not ln.startswith("#"):
            k, rx = ln.strip().split("|", 1); out.append((k, re.compile(rx, re.I)))
    return out


def jget(url, **kw):
    try:
        r = requests.get(url, headers=UA, timeout=25, **kw)
        return r.json() if r.status_code == 200 else None
    except Exception:
        return None


def clean(t):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t or ""))).strip()


def lead(source, text, url, company="", email="", name=""):
    return {"source": source, "text": clean(text)[:1500], "url": url, "company": company, "email": email.lower(), "name": name}


def hn():
    """Hacker News: 'Freelancer? Seeking freelancer?' and 'Who is hiring' threads (comments often hold an email)."""
    out = []
    d = jget("https://hn.algolia.com/api/v1/search_by_date", params={"tags": "story,author_whoishiring", "hitsPerPage": 6}) or {}
    for s in d.get("hits", []):
        t = s.get("title", "")
        if not re.search(r"seeking freelancer|who is hiring", t, re.I):
            continue
        item = jget(f"https://hn.algolia.com/api/v1/items/{s['objectID']}") or {}
        for c in item.get("children", []):
            txt = clean(c.get("text"))
            if not txt or (re.search(r"seeking freelancer", t, re.I) and re.match(r"(?i)\s*(seeking work|freelancer)", txt)):
                continue                      # people offering services are not buyers
            em = [e for e in EMAIL.findall(txt) if not JUNK.search(e)]
            out.append(lead("HN " + ("freelance" if "freelancer" in t.lower() else "hiring"), txt, f"https://news.ycombinator.com/item?id={c.get('id')}",
                            company=txt.split("|")[0][:60], email=em[0] if em else ""))
    return out


def reddit():
    out = []
    for sub in ("forhire", "startups", "SaaS", "AI_Agents", "indiehackers", "entrepreneur"):
        d = jget(f"https://www.reddit.com/r/{sub}/new.json", params={"limit": 100}) or {}
        for p in (d.get("data") or {}).get("children", []):
            p = p["data"]; title = p.get("title", "")
            if sub == "forhire" and not re.match(r"(?i)\s*\[?hiring", title):
                continue
            if sub != "forhire" and not re.search(r"(?i)looking for|need(ed)? (a )?(dev|developer|help)|hire|cto|agency|build", title):
                continue
            body = title + ". " + (p.get("selftext") or "")
            em = [e for e in EMAIL.findall(body) if not JUNK.search(e)]
            out.append(lead(f"Reddit r/{sub}", body, "https://reddit.com" + p.get("permalink", ""), name=p.get("author", ""), email=em[0] if em else ""))
    return out


def remote_boards(rx):
    """Remote job feeds: companies hiring FDE / solutions / data / automation / AI roles are buyers of those services."""
    out = []
    for j in (jget("https://remotive.com/api/remote-jobs") or {}).get("jobs", []):
        out.append(lead("Remotive", j.get("title", "") + ". " + j.get("description", "")[:600], j.get("url", ""), company=j.get("company_name", "")))
    for j in jget("https://remoteok.com/api") or []:
        if isinstance(j, dict) and j.get("position"):
            out.append(lead("RemoteOK", j["position"] + ". " + (j.get("description") or "")[:600], j.get("url", ""), company=j.get("company", "")))
    for j in (jget("https://himalayas.app/jobs/api", params={"limit": 100}) or {}).get("jobs", []):
        out.append(lead("Himalayas", j.get("title", "") + ". " + (j.get("description") or "")[:600], j.get("applicationLink", ""), company=j.get("companyName", "")))
    for j in (jget("https://jobicy.com/api/v2/remote-jobs", params={"count": 100}) or {}).get("jobs", []):
        out.append(lead("Jobicy", j.get("jobTitle", "") + ". " + (j.get("jobExcerpt") or ""), j.get("url", ""), company=j.get("companyName", "")))
    for j in (jget("https://www.arbeitnow.com/api/job-board-api") or {}).get("data", []):
        out.append(lead("Arbeitnow DE", j.get("title", "") + ". " + (j.get("description") or "")[:600], j.get("url", ""), company=j.get("company_name", "")))
    return [x for x in out if rx.search(x["text"][:200])]


def social():
    """LinkedIn posts (and X when ENABLE_X=true) through the same Apify actors the job search uses. Capped: DEV_SOCIAL_QUERIES queries a run."""
    out = []
    if os.getenv("USE_APIFY", "false").lower() != "true" or not os.getenv("APIFY_TOKEN") or os.getenv("DEV_SOCIAL", "true").lower() != "true":
        return out
    qs = [l.strip() for l in open(os.path.join(os.path.dirname(__file__), "dev_social_queries.txt")) if l.strip() and not l.startswith("#")]
    import random
    random.shuffle(qs); qs = qs[:int(os.getenv("DEV_SOCIAL_QUERIES", "6"))]
    try:
        from apify_client import ApifyClient
        client = ApifyClient(os.environ["APIFY_TOKEN"])
    except Exception as e:
        print(f"[warn] apify: {e}"); return out
    for q in qs:
        try:
            run = client.actor("harvestapi/linkedin-post-search").call(run_input={"searchQueries": [q], "maxPosts": int(os.getenv("DEV_SOCIAL_MAX", "25")),
                                                                                  "postedLimit": "week", "sortBy": "date"})
            ds = getattr(run, "default_dataset_id", None) or run["defaultDatasetId"]
            for p in client.dataset(ds).iterate_items():
                a = p.get("author") or {}; txt = p.get("content") or ""
                em = [e for e in EMAIL.findall(txt) if not JUNK.search(e)]
                out.append(lead("LinkedIn post", txt, p.get("linkedinUrl") or p.get("url") or a.get("linkedinUrl", ""), company=a.get("info", "")[:60] if isinstance(a.get("info"), str) else "",
                                email=em[0] if em else "", name=a.get("name", "")))
        except Exception as e:
            print(f"[warn] LinkedIn posts '{q}': {str(e)[:100]}")
    if os.getenv("ENABLE_X", "false").lower() == "true":
        import sources
        for q in qs[:3]:
            try:
                for j in sources.x_posts(q):
                    em = [e for e in EMAIL.findall(j.get("desc", "") or "") if not JUNK.search(e)]
                    out.append(lead("X post", j.get("desc", "") or j.get("title", ""), j.get("url", ""), name=j.get("company", ""), email=em[0] if em else ""))
            except Exception as e:
                print(f"[warn] X '{q}': {str(e)[:80]}")
    return out


def google_posts():
    """Free route to public LinkedIn posts: Google Programmable Search (100 free queries a day, needs GOOGLE_CSE_KEY + GOOGLE_CSE_ID).
    Queries come from dev_google_queries.txt (site:linkedin.com/posts ...); the snippet is the lead text. Off until the two secrets exist."""
    out = []
    key, cx = os.getenv("GOOGLE_CSE_KEY"), os.getenv("GOOGLE_CSE_ID")
    if not key or not cx:
        print("DEV google posts: GOOGLE_CSE_KEY / GOOGLE_CSE_ID not set, skipped")
        return out
    import random
    qs = [l.strip() for l in open(os.path.join(os.path.dirname(__file__), "dev_google_queries.txt")) if l.strip() and not l.startswith("#")]
    random.shuffle(qs); qs = qs[:int(os.getenv("DEV_GOOGLE_QUERIES", "40"))]
    for q in qs:
        for start in (1, 11):
            try:
                r = requests.get("https://www.googleapis.com/customsearch/v1", params={"key": key, "cx": cx, "q": q, "num": 10, "start": start, "dateRestrict": "w2"}, timeout=30)
                if r.status_code != 200:
                    print(f"[warn] google posts {r.status_code}: {r.text[:100]}"); break
                items = r.json().get("items") or []
                for it in items:
                    link = it.get("link", "")
                    if "linkedin.com/" not in link: continue
                    txt = (it.get("title", "") + ". " + it.get("snippet", ""))
                    if re.search(r"open to work|looking for (a )?(job|role|opportunit)|seeking (a )?(job|employment)", txt, re.I): continue
                    em = [e for e in EMAIL.findall(txt) if not JUNK.search(e)]
                    out.append(lead("LinkedIn post Google", txt, link, email=em[0] if em else "", name=it.get("pagemap", {}).get("person", [{}])[0].get("name", "") if it.get("pagemap") else ""))
                if len(items) < 10: break
            except Exception as e:
                print(f"[warn] google posts '{q}': {str(e)[:80]}"); break
    print(f"DEV google posts: {len(out)} results from {len(qs)} queries")
    return out


def reddit_rss():
    """Reddit when the JSON API is blocked: the same subreddits through RSS."""
    import xml.etree.ElementTree as ET
    out = []
    for sub in ("forhire", "startups", "SaaS", "AI_Agents", "indiehackers"):
        try:
            r = requests.get(f"https://www.reddit.com/r/{sub}/new/.rss?limit=100", headers={"User-Agent": "Mozilla/5.0 (compatible; lead-research-script)"}, timeout=25)
            if r.status_code != 200:
                continue
            for e in ET.fromstring(r.content).iter("{http://www.w3.org/2005/Atom}entry"):
                t = e.findtext("{http://www.w3.org/2005/Atom}title") or ""
                body = clean(e.findtext("{http://www.w3.org/2005/Atom}content"))
                if sub == "forhire" and not re.match(r"(?i)\s*\[?hiring", t):
                    continue
                if sub != "forhire" and not re.search(r"(?i)looking for|need(ed)? (a )?(dev|developer|help|cto)|hire|agency|build", t):
                    continue
                link = (e.find("{http://www.w3.org/2005/Atom}link") or {}).get("href", "")
                em = [x for x in EMAIL.findall(t + " " + body) if not JUNK.search(x)]
                out.append(lead(f"Reddit r/{sub}", t + ". " + body, link, email=em[0] if em else ""))
        except Exception:
            pass
    return out


def yc_hiring():
    """YC startups that are hiring (open dataset): funded, shipping products, often without a full engineering team."""
    out = []
    for c in jget("https://yc-oss.github.io/api/companies/hiring.json") or []:
        txt = f"{c.get('name','')}. {c.get('one_liner','')} {c.get('long_description','')[:500]} {' '.join(c.get('tags') or [])}"
        if re.search(r"\bai\b|llm|agent|saas|b2b|fintech|health|automation|data|developer", txt, re.I):
            l = lead("YC hiring", txt, c.get("url") or c.get("website", ""), company=c.get("name", ""))
            l["site"] = c.get("website", "")
            out.append(l)
    return out[:300]


def tenders():
    """EU public tenders (TED, free API) for AI / software / data work. Notices are leads to review; no email, so status 'no email'."""
    out = []
    for q in ("artificial intelligence", "software development", "data analytics platform", "digital transformation"):
        try:
            r = requests.post("https://api.ted.europa.eu/v3/notices/search", headers={"Content-Type": "application/json", "Accept": "application/json"}, timeout=30,
                              json={"query": f'FT~"{q}"', "fields": ["notice-title", "buyer-name", "publication-number", "buyer-email"], "limit": 25, "page": 1})
            for n in r.json().get("notices", []) if r.status_code == 200 else []:
                t = n.get("notice-title"); t = t if isinstance(t, str) else " ".join((t or {}).get("eng", []) or list((t or {}).values())[:1] or [""])
                b = n.get("buyer-name"); b = b if isinstance(b, str) else " ".join((b or {}).get("eng", []) or [""]) if isinstance(b, dict) else ""
                be = n.get("buyer-email"); be = " ".join(be) if isinstance(be, list) else " ".join(sum(be.values(), [])) if isinstance(be, dict) else str(be or "")
                m = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", be)
                out.append(lead("TED tender", f"{t} (tender: {q})", f"https://ted.europa.eu/en/notice/-/detail/{n.get('publication-number','')}", company=str(b)[:60], email=m.group(0) if m else ""))
        except Exception:
            pass
    return out


def uk_tenders():
    """UK Find a Tender (free OCDS feed): recent notices for AI / software / data work."""
    out = []
    d = jget("https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages", params={"limit": 100, "stages": "tender"}) or {}
    for rel in d.get("releases", []):
        t = (rel.get("tender") or {}); title = t.get("title", ""); desc = t.get("description", "")
        if re.search(r"artificial intelligence|\bAI\b|software|data (platform|analytics)|digital transformation|application development|automation|machine learning", title + " " + desc[:300], re.I):
            cp = next(((p.get("contactPoint") or {}) for p in rel.get("parties", []) if "buyer" in (p.get("roles") or [])), {})
            out.append(lead("UK tender", f"{title}. {desc[:400]}", f"https://www.find-tender.service.gov.uk/Notice/{rel.get('id','')}", company=(rel.get("buyer") or {}).get("name", "")[:60], email=cp.get("email", "") or "", name=cp.get("name", "") or ""))
    return out


def worldbank_tenders():
    """World Bank procurement notices (free API): development-funded government IT and digital projects worldwide."""
    out = []
    qs = ["software development", "digital transformation", "information system", "artificial intelligence", "data analytics", "e-government", "web portal", "application maintenance", "management information system"]
    qs += [f"information system {c}" for c in ("Saint Lucia", "Grenada", "Dominica", "St Vincent", "Rwanda", "Uganda", "Zambia", "Malawi", "Samoa", "Fiji", "Tonga", "Botswana", "Namibia", "Uzbekistan", "Kyrgyz")]
    for q in qs:
        d = jget("https://search.worldbank.org/api/v2/procnotices", params={"format": "json", "qterm": q, "rows": 20, "srt": "submission_date", "order": "desc"}) or {}
        for n in (d.get("procnotices") or {}).values() if isinstance(d.get("procnotices"), dict) else d.get("procnotices", []):
            if not isinstance(n, dict): continue
            out.append(lead("World Bank tender", f"{n.get('bid_description') or n.get('project_name','')} ({n.get('procurement_method_name','')}; deadline {n.get('submission_deadline_date','')}) {n.get('project_ctry_name','')}",
                            n.get("url") or f"https://projects.worldbank.org/en/projects-operations/procurement-detail/{n.get('id','')}", company=(n.get("contact_organization") or n.get("project_name", ""))[:60],
                            email=(re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", n.get("contact_email") or "") or [""])[0], name=n.get("contact_name") or ""))
    return out


def portal_tenders():
    """Government tender portals (tender_portals.csv): open each portal's notice list, follow software / IT / digital notices and take the
    contact address printed on the notice (procurement or project office). Best effort: portals that need a login or JavaScript give nothing."""
    import csv
    from urllib.parse import urljoin, urlparse
    kw = re.compile(r"software|logiciel|informati|sistema|plataforma|plateforme|num[eé]rique|desarrollo de|aplicaci|aplica[cç][aã]o|\bTIC\b|Softwareentwicklung|information system|digital|\bICT\b|\bIT\b|web ?(site|portal)|application|e-?gov|portal|ERP|database|cloud|data (management|analytics)|automation|artificial intelligence|\bAI\b|mobile app|system (development|design|implementation)|consultanc", re.I)
    junk_dom = re.compile(r"(sentry|wixpress|example|domain|your|email)\.", re.I)
    out = []
    here = os.path.dirname(__file__)
    portals = [r for fn in ("tender_portals.csv", "tender_portals_india.csv", "tender_portals_world.csv", "tender_portals_dev.csv") if os.path.exists(os.path.join(here, fn))
               for r in csv.DictReader(open(os.path.join(here, fn), encoding="utf-8"))]
    portals = list({r["Portal_URL"]: r for r in portals}.values())

    H = {"User-Agent": "Mozilla/5.0 (compatible; tender-research)"}
    LISTISH = re.compile(r"notice|tender|procure|proposal|rfp|rfq|rfi|eoi|bid|opportunit|expression|invitation|call[- ]for|consult|solicitation|contract|supplier|current|open|active|latest|browse|categor|advert|page[:=/_-]?\d|[?&](p|page|pg|start|offset)=", re.I)
    DETAIL = re.compile(r"/(view|detail|details|show|notice|tender|bid|opportunity|rfp|rfq|solicitation|contract|display|item|id)[/_-]?\d|[?&](id|nid|tid|noticeid|tenderid|bid_?id|ref)=\d|/\d{4,}(/|$|\?)", re.I)
    SKIP = re.compile(r"login|log-in|signin|sign-in|register|signup|logout|privacy|cookie|terms|facebook|twitter|linkedin|youtube|instagram|whatsapp|javascript:|mailto:|tel:|\.(jpg|jpeg|png|gif|svg|css|js|zip|xlsx?)(\?|$)", re.I)
    PAGES = int(os.getenv("DEV_PORTAL_PAGES", "40"))

    def deob(t):
        t = re.sub(r"\s*[\[\(\{]\s*(at|AT)\s*[\]\)\}]\s*|\s+at\s+(?=[\w-]+\s*(\[dot\]|\(dot\)|\.))", "@", t)
        return re.sub(r"\s*[\[\(\{]\s*(dot|DOT)\s*[\]\)\}]\s*", ".", t)

    def emails_in(txt):
        txt = html.unescape(txt or "")
        found = re.findall(r"mailto:([\w.+-]+@[\w-]+(?:\.[\w-]+)+)", txt, re.I) + EMAIL.findall(deob(re.sub(r"<[^>]+>", " ", txt)))
        return [e for e in dict.fromkeys(found) if not JUNK.search(e) and not junk_dom.search(e.split("@")[1] + ".")]

    def pdf_text(url):
        try:
            import io
            from pypdf import PdfReader
            rr = requests.get(url, headers=H, timeout=30)
            if rr.status_code != 200 or len(rr.content) > 8_000_000: return ""
            return " ".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(rr.content)).pages[:6])
        except Exception:
            return ""

    def fetch(u):
        try:
            rr = requests.get(u, headers=H, timeout=12)
            return rr.text if rr.status_code == 200 and "html" in rr.headers.get("content-type", "html").lower() else ""
        except Exception:
            return ""

    def one(row):
        res = []
        start = row["Portal_URL"]
        host = urlparse(start).netloc.replace("www.", "")
        first = fetch(start)
        if not first:
            return res
        t_end = time.time() + int(os.getenv("DEV_PORTAL_SECS", "150"))
        seen, queue, details = {start}, [(start, first, 0)], {}
        n_pages = 0
        # breadth-first over the portal itself: listing, category and pagination pages (depth 3), no site-specific rules
        while queue and n_pages < PAGES and time.time() < t_end:
            base, page, depth = queue.pop(0)
            n_pages += 1
            for m in re.finditer(r'<a[^>]+href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', page, re.S | re.I):
                u = urljoin(base, html.unescape(m.group(1))); t = clean(m.group(2))
                if u in seen or SKIP.search(u + " " + t[:40]): continue
                same = urlparse(u).netloc.replace("www.", "") == host
                is_file = u.lower().split("?")[0].endswith((".pdf", ".doc", ".docx"))
                if (kw.search(t) and 12 < len(t) < 250) or (same and DETAIL.search(u) and 12 < len(t) < 250):
                    seen.add(u); details.setdefault(u, t)
                elif same and depth < 3 and not is_file and (LISTISH.search(t + " " + u) or re.fullmatch(r"\d{1,3}|next|more|older|›|»|>", t, re.I)):
                    seen.add(u)
                    pg = fetch(u)
                    if pg: queue.append((u, pg, depth + 1))
        # notice pages: keep those whose title or body is about software / IT / digital work, and take the contact address
        for url, title in list(details.items())[:int(os.getenv("DEV_PORTAL_NOTICES", "40"))]:
            if time.time() > t_end + 60: break
            em, body = [], ""
            if url.lower().split("?")[0].endswith(".pdf"):
                body = pdf_text(url)
            elif not url.lower().split("?")[0].endswith((".doc", ".docx")):
                raw = fetch(url)
                body = raw
                em = emails_in(raw)
                if not em:                      # contact address often sits in the attached notice PDF
                    for pm in re.finditer(r'href=["\']([^"\']+\.pdf[^"\']*)', raw, re.I):
                        em = emails_in(pdf_text(urljoin(url, html.unescape(pm.group(1)))))
                        if em: break
            else:
                body = ""
            if not em and body and url.lower().split("?")[0].endswith(".pdf"):
                em = emails_in(body)
            if not kw.search(title) and not kw.search(clean(body)[:3000]):
                continue
            l = lead("Tender portal " + row["Country"], title, url, company=row["Portal_Name"], email=em[0] if em else "")
            l["country"] = row["Country"]
            res.append(l)
        return res
    from concurrent.futures import ThreadPoolExecutor, as_completed
    t0 = time.time()
    ex = ThreadPoolExecutor(max_workers=16)
    futs = [ex.submit(one, row) for row in portals]
    try:
        for f in as_completed(futs, timeout=int(os.getenv("DEV_PORTAL_BUDGET_SECS", "1200"))):
            try: out += f.result()
            except Exception: pass
    except Exception:
        print("[warn] tender portals: time budget reached, using what was collected")
    ex.shutdown(wait=False, cancel_futures=True)
    by = {}
    for l in out: by[l["country"]] = by.get(l["country"], 0) + 1
    empty = sorted({r["Country"] for r in portals} - set(by))
    print(f"DEV tender portals: {len(portals)} portals, {len(out)} notices in {time.time()-t0:.0f}s")
    print("DEV portal notices by country: " + ", ".join(f"{k} {v}" for k, v in sorted(by.items(), key=lambda x: -x[1])[:30]))
    print(f"DEV portals with nothing ({len(empty)} countries): " + ", ".join(empty))
    return out


def _eng(v):
    if isinstance(v, dict):
        return v.get("eng") or next(iter(v.values()), "") if v else ""
    return _flat(v)


def _flat(v):
    if v is None: return ""
    if isinstance(v, str): return v
    if isinstance(v, dict): return " ".join(_flat(x) for x in v.values())
    if isinstance(v, (list, tuple)): return " ".join(_flat(x) for x in v)
    return str(v)


def ted_winners():
    """EU TED contract-award notices for software / IT: the winning company and its published email (tenderer fields)."""
    out = []
    for q in ("software", "information system", "digital platform", "artificial intelligence", "IT services"):
        try:
            r = requests.post("https://api.ted.europa.eu/v3/notices/search", headers={"Content-Type": "application/json", "Accept": "application/json"}, timeout=40,
                              json={"query": f'notice-type=can-standard AND publication-date>=20260601 AND FT~"{q}"', "fields": ["notice-title", "tendering-party-name", "organisation-email-tenderer"],
                                    "limit": 50, "page": 1, "sortField": "publication-date", "sortOrder": "DESC"})
            if r.status_code != 200:
                print(f"[warn] TED winners '{q}': {r.status_code} {r.text[:120]}"); continue
            for n in r.json().get("notices", []):
                names = _flat(n.get("tendering-party-name")).strip()
                mails = [e for e in EMAIL.findall(_flat(n.get("organisation-email-tenderer"))) if not JUNK.search(e)]
                title = _flat(_eng(n.get("notice-title")))[:200]
                if names and mails:
                    l = lead("Award winner TED", f"{names[:80]} won: {title}", f"https://ted.europa.eu/en/notice/-/detail/{n.get('publication-number','')}", company=names[:60], email=mails[0])
                    l["country"] = "EU"
                    out.append(l)
        except Exception as e:
            print(f"[warn] TED winners: {e}")
    return out


def wb_winners():
    """World Bank contract-award notices (software / IT): winning firms and any email in the notice."""
    out = []
    for q in ("software", "information system", "digital", "ICT", "web portal", "application development"):
        d = jget("https://search.worldbank.org/api/v2/procnotices", params={"format": "json", "rows": 40, "notice_type": "Contract Award", "qterm": q}) or {}
        pn = d.get("procnotices") or []
        for n in (pn.values() if isinstance(pn, dict) else pn):
            if not isinstance(n, dict): continue
            txt = html.unescape(re.sub(r"<[^>]+>", "  ", n.get("notice_text") or ""))      # keep the double spaces: they separate firms
            blk = re.search(r"Awarded Bidder\(s\):(.*?)(?:Evaluation Scores|Bid Price|Signed Contract|$)", txt)
            firms = [re.split(r"Country:\s*[A-Za-z ,'.-]+?\s{2,}", f)[-1].strip() for f in re.findall(r"(?:^|\s{2,})([A-Z0-9][^()]*?)\s\(\d{4,8}\)", blk.group(1))] if blk else []
            firms = [f for f in firms if 2 < len(f) < 90]
            if not firms: continue
            firm = firms[0].strip()
            em = [e for e in EMAIL.findall(txt) if not JUNK.search(e)]
            l = lead("Award winner WB", f"{firm} won: {n.get('bid_description') or n.get('project_name','')} ({n.get('project_ctry_name','')})",
                     n.get("url") or "https://projects.worldbank.org", company=firm[:60], email=em[0] if em else "")
            l["country"] = n.get("project_ctry_name", "")
            out.append(l)
    return out


def award_winners():
    """Companies that already won public IT contracts (UK Find a Tender award notices; the supplier's own contact address is printed in the notice).
    They are pitched as an overflow / white-label delivery partner."""
    out = []
    d = jget("https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages", params={"limit": 100, "stages": "award"}) or {}
    for rel in d.get("releases", []):
        t = rel.get("tender") or {}
        title = t.get("title", ""); desc = t.get("description", "")
        if not re.search(r"software|digital|\bIT\b|\bICT\b|application|platform|data|cloud|artificial intelligence|\bAI\b|system", title + " " + desc[:200], re.I):
            continue
        for s in rel.get("parties", []) or []:
            if "supplier" not in (s.get("roles") or []):
                continue
            cp = s.get("contactPoint") or {}
            em = cp.get("email") or ""
            l = lead("Award winner UK", f"{s.get('name','')} won: {title}. {desc[:300]}", f"https://www.find-tender.service.gov.uk/Notice/{rel.get('id','')}",
                     company=s.get("name", "")[:60], email=em if em and not JUNK.search(em) else "", name=cp.get("name", ""))
            l["country"] = "United Kingdom"
            out.append(l)
    return out


def show_hn():
    """Show HN launches (last week): founders with a working MVP who need it hardened, scaled or extended. Their site is looked up for an address."""
    import time as _t
    out = []
    since = int(_t.time()) - 7 * 86400
    d = jget("https://hn.algolia.com/api/v1/search", params={"tags": "show_hn", "numericFilters": f"created_at_i>{since},points>5", "hitsPerPage": 100}) or {}
    for h in d.get("hits", []):
        title = (h.get("title") or "").replace("Show HN:", "").strip()
        if not title or not h.get("url"):
            continue
        l = lead("Show HN", title + ". " + clean(h.get("story_text") or ""), "https://news.ycombinator.com/item?id=" + str(h.get("objectID")), company=title.split(" – ")[0].split(" - ")[0].split(":")[0][:40], name=h.get("author", ""))
        l["site"] = h["url"]
        out.append(l)
    return out


def stale_jobs():
    """Companies whose AI / data / integration / FDE job posts have been open 30+ days (Greenhouse, Lever, Ashby public feeds):
    a team that cannot hire is a buyer of a contract delivery team."""
    import ats
    from concurrent.futures import ThreadPoolExecutor
    from datetime import datetime, timezone
    rx = re.compile(r"\bai\b|machine learning|\bml\b|\bllm\b|data (engineer|platform)|analytics engineer|forward.?deployed|solutions? (engineer|architect)|integration|automation|\bmcp\b|platform engineer", re.I)
    min_days = int(os.getenv("DEV_STALE_DAYS", "30"))
    now = time.time()

    def age(ts):
        try:
            if isinstance(ts, (int, float)):
                t = ts / 1000 if ts > 1e11 else ts
            else:
                t = datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp()
            return (now - t) / 86400
        except Exception:
            return 0

    def one(slug):
        hits = []
        d = ats._get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs") or {}
        for j in d.get("jobs", []):
            if rx.search(j.get("title") or "") and age(j.get("first_published") or j.get("updated_at")) >= min_days:
                hits.append((j["title"], j.get("absolute_url", ""), age(j.get("first_published") or j.get("updated_at"))))
        d = ats._get(f"https://api.lever.co/v0/postings/{slug}?mode=json")
        for j in (d if isinstance(d, list) else []):
            if rx.search(j.get("text") or "") and age(j.get("createdAt")) >= min_days:
                hits.append((j["text"], j.get("hostedUrl", ""), age(j.get("createdAt"))))
        d = ats._get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}") or {}
        for j in d.get("jobs", []):
            if rx.search(j.get("title") or "") and age(j.get("publishedAt")) >= min_days:
                hits.append((j["title"], j.get("jobUrl", ""), age(j.get("publishedAt"))))
        if not hits:
            return []
        hits.sort(key=lambda h: -h[2])
        t, u, a = hits[0]
        l = lead("Stale job", f"{slug.title()} has had '{t}' open for {int(a)} days ({len(hits)} such roles)", u, company=slug.title())
        return [l]
    out = []
    with ThreadPoolExecutor(24) as ex:
        for r in ex.map(one, ats.slugs()):
            out += r
    return out[:400]


def uk_grants():
    """UKRI Gateway to Research: recently funded software / AI / data projects; the lead organisation is the grant winner."""
    out, seen = [], set()
    for q in ("artificial intelligence software", "machine learning platform", "digital health software", "data platform", "fintech platform"):
        d = jget("https://gtr.ukri.org/gtr/api/projects", params={"q": q, "s": 20, "p": 1}) or {}
        for p in d.get("project", []):
            href = next((l.get("href") for l in (p.get("links") or {}).get("link", []) if l.get("rel") == "LEAD_ORG"), "")
            if not href or href in seen:
                continue
            seen.add(href)
            o = jget(href.replace("http://", "https://")) or {}
            org = o.get("name") or ""
            if org and not re.search(r"universit|college|nhs|council", org, re.I):
                l = lead("UK grant", f"{p.get('title','')} (UKRI funded)", p.get("href") or "https://gtr.ukri.org", company=org[:60])
                l["country"] = "United Kingdom"
                out.append(l)
    return out


def partner_directories():
    """Public partner / expert directories of automation and CRM platforms (agencies with clients, often short of engineers): read in a browser."""
    out = []
    import csv
    pages = [(r["Name"] + " partner", r["URL"]) for r in csv.DictReader(open(os.path.join(os.path.dirname(__file__), "partner_directories.csv"), encoding="utf-8"))]
    pages.append(("n8n expert", "https://n8n.io/experts/"))
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return out
    from urllib.parse import urlparse
    with sync_playwright() as p:
        b = p.chromium.launch()
        for name, url in pages:
            try:
                pg = b.new_page(user_agent="Mozilla/5.0 (compatible; partner-research)")
                pg.goto(url, timeout=45000); pg.wait_for_timeout(5000)
                for _ in range(4):
                    pg.mouse.wheel(0, 4000); pg.wait_for_timeout(1000)
                host = urlparse(url).netloc.replace("www.", "")
                for a in pg.eval_on_selector_all("a[href^='http']", "els => els.map(e => [e.href, (e.innerText||'').trim()])"):
                    h = urlparse(a[0]).netloc.replace("www.", "")
                    nm = a[1].split("\n")[0].strip()
                    if h and host.split(".")[0] not in h and 2 < len(nm) < 50 and not re.search(r"linkedin|twitter|facebook|youtube|github|google|apple|privacy|terms", h):
                        l = lead(name, f"{nm} is a listed {name}: agency with clients and implementation work", a[0], company=nm)
                        l["site"] = a[0]
                        out.append(l)
                pg.close()
            except Exception as e:
                print(f"[warn] partner directory {name}: {str(e)[:80]}")
        b.close()
    seen = set(); res = []
    for l in out:
        if l["company"].lower() not in seen:
            seen.add(l["company"].lower()); res.append(l)
    return res[:600]


def funding_news():
    """Freshly funded startups (RSS) build products and hire vendors."""
    import xml.etree.ElementTree as ET
    out = []
    for name, url in (("Inc42", "https://inc42.com/buzz/feed/"), ("Entrackr", "https://entrackr.com/rss"), ("YourStory", "https://yourstory.com/feed"),
                      ("TechCrunch", "https://techcrunch.com/category/startups/feed/")):
        try:
            r = requests.get(url, headers=UA, timeout=25)
            for it in ET.fromstring(r.content).iter("item"):
                t = it.findtext("title") or ""
                m = re.match(r"(.{2,40}?)\s+(raises|bags|secures|lands|closes|gets|funding)", t, re.I)
                if m:
                    out.append(lead(f"Funding {name}", t + ". " + (it.findtext("description") or ""), it.findtext("link") or "", company=m.group(1).strip()))
        except Exception:
            pass
    return out


# Small-gig / low-budget signals: not worth pitching (target is projects of ₹2 lakh and up).
SMALL_RE = re.compile(r"fiverr|\bcheap\b|\bunpaid\b|rev(enue)?.?share|equity.?only|student project|\bhomework\b|\blogo\b|wordpress|shopify|data entry|\bintern\b"
                      r"|\$\s?\d{1,3}\b(?![\d,.]*\s?[kKmM])|\$\s?\d{1,2}\s?/\s?h|\blow budget\b|\bbudget:? ?(under|<)", re.I)


def funded_enough(title):
    """Funding headline: at least about $1M / ₹10 crore."""
    m = re.search(r"(?:\$|US\$|USD ?)\s?([\d.]+)\s?(m|million|b|billion|k)?\b|(?:Rs\.?|₹|INR)\s?([\d.]+)\s?(cr|crore|lakh)?", title, re.I)
    if not m:
        return True                                   # amount not stated in the headline: keep
    try:
        if m.group(1):
            v = float(m.group(1)); u = (m.group(2) or "").lower()
            return v * {"m": 1, "million": 1, "b": 1000, "billion": 1000, "k": .001}.get(u, 1e-6) >= 1
        v = float(m.group(3)); u = (m.group(4) or "").lower()
        return v * {"cr": 1, "crore": 1, "lakh": .1}.get(u, 0) >= 10
    except ValueError:
        return True


# Target markets. Tier 1 = first five (US, UK, UAE, Singapore, Australia), tier 2 = the other priority markets, tier 3 = everything else (incl. India).
COUNTRIES = [
 ("United States", 1, r"\bUSA?\b|united states|\bU\.S\.|san francisco|new york|\bNYC\b|austin|seattle|boston|los angeles|chicago|silicon valley|\bSF\b|bay area|miami|denver|atlanta"),
 ("United Kingdom", 1, r"\bUK\b|united kingdom|england|london|manchester|edinburgh|bristol|cambridge|\bGB\b"),
 ("UAE", 1, r"\bUAE\b|dubai|abu dhabi|emirates|sharjah"),
 ("Singapore", 1, r"singapore"),
 ("Australia", 1, r"australia|sydney|melbourne|brisbane|perth"),
 ("Switzerland", 2, r"switzerland|zurich|zürich|geneva|basel"),
 ("Germany", 2, r"germany|deutschland|berlin|munich|münchen|hamburg|frankfurt|köln|cologne"),
 ("Netherlands", 2, r"netherlands|amsterdam|rotterdam|utrecht|eindhoven"),
 ("Canada", 2, r"canada|toronto|vancouver|montreal|montréal|ottawa|calgary"),
 ("Saudi Arabia", 2, r"saudi|riyadh|jeddah|\bKSA\b"),
 ("France", 2, r"\bfrance\b|paris|lyon"),
 ("Ireland", 2, r"ireland|dublin"),
 ("Sweden", 2, r"sweden|stockholm"), ("Norway", 2, r"norway|oslo"), ("Denmark", 2, r"denmark|copenhagen"),
 ("Qatar", 2, r"qatar|doha"), ("Japan", 2, r"japan|tokyo|osaka"), ("South Korea", 2, r"south korea|seoul"),
 ("Hong Kong", 2, r"hong kong"), ("New Zealand", 2, r"new zealand|auckland"), ("Malaysia", 2, r"malaysia|kuala lumpur"),
 ("Brazil", 2, r"brazil|são paulo|sao paulo"), ("South Africa", 2, r"south africa|johannesburg|cape town"),

 ("Caribbean", 2, r"saint lucia|st\.? lucia|grenada|dominica|st\.? vincent|barbados|jamaica|trinidad|bahamas|belize|guyana|antigua|st\.? kitts"),
 ("East Africa", 2, r"rwanda|uganda|kenya|tanzania|malawi|zambia|ethiopia|kigali|nairobi|kampala"),
 ("West Africa", 2, r"nigeria|ghana|senegal|sierra leone|liberia|gambia|lagos|accra"),
 ("Southern Africa", 2, r"botswana|namibia|lesotho|eswatini|zimbabwe|mozambique|gaborone"),
 ("Pacific Islands", 2, r"samoa|fiji|tonga|kiribati|vanuatu|solomon islands|papua new guinea|tuvalu"),
 ("Central Asia", 2, r"uzbekistan|kyrgyz|tajikistan|kazakhstan|tashkent"),
 ("India", 3, r"\bindia\b|bangalore|bengaluru|mumbai|delhi|gurgaon|gurugram|hyderabad|chennai|pune|noida"),
]
COUNTRIES = [(n, t, re.compile(rx, re.I if n not in ("United States", "United Kingdom") else 0)) for n, t, rx in COUNTRIES]
TLD = {".uk": "United Kingdom", ".ae": "UAE", ".sg": "Singapore", ".au": "Australia", ".ch": "Switzerland", ".de": "Germany", ".nl": "Netherlands",
       ".ca": "Canada", ".sa": "Saudi Arabia", ".fr": "France", ".ie": "Ireland", ".se": "Sweden", ".no": "Norway", ".dk": "Denmark", ".jp": "Japan", ".in": "India", ".nz": "New Zealand"}


def country_of(l):
    blob = " ".join([l["text"][:500], l["company"], l["url"]])
    for n, t, rx in COUNTRIES:
        if rx.search(blob):
            return n, t
    for tld, n in TLD.items():
        if l["email"].endswith(tld):
            return n, next(t for c, t, _ in COUNTRIES if c == n)
    src = l["source"]
    if src.startswith("Arbeitnow"): return "Germany", 2
    if src.startswith("TED"): return "EU", 2
    if src.startswith(("Funding Inc42", "Funding Entrackr", "Funding YourStory")): return "India", 3
    return "", 2          # unknown (remote / global): treated like tier 2


def classify(l, pit):
    if l["source"].startswith("Tender portal"):
        return "tender_eoi"
    if l["source"].startswith("Award winner") or l["source"].endswith(("expert", "partner")):
        return "white_label"
    if l["source"] == "Stale job":
        return "fde" if re.search(r"forward|solutions|integration|\bmcp\b", l["text"], re.I) else "agents_mcp" if re.search(r"\bai\b|machine learning|\bllm\b", l["text"], re.I) else "data_pipeline"
    if l["source"] == "UK grant":
        return "saas_build"
    if SMALL_RE.search(l["text"][:600]):
        return ""
    if l["source"].startswith("Funding") and not funded_enough(l["text"][:200]):
        return ""
    for k, rx in pit:
        if rx.search(l["text"][:400] if l["source"].startswith(("Reddit", "HN", "LinkedIn")) else l["text"][:200]):
            return k
    return "saas_build" if l["source"].startswith(("Funding", "YC", "Show HN", "Intel")) else "automation" if l["source"].startswith(("TED", "UK tender", "World Bank")) else ""


PREFERRED = ("founder", "ceo", "hello", "contact", "info", "sales", "partnerships", "business", "team", "office", "enquiries", "inquiries", "admin", "support")


def contact_email(domain):
    """A business address printed on the company's own site (home, contact, about pages), same domain only. Dev outreach is a business
    proposal, so general addresses (hello@, contact@, info@, founders@) are fine."""
    import sources
    found = []
    for p in ("", "/contact", "/contact-us", "/contacts", "/about", "/about-us", "/company", "/team", "/our-team", "/impressum", "/careers", "/.well-known/security.txt", "/en/contact", "/support"):
        html = sources.page(f"https://{domain}{p}") or sources.page(f"https://www.{domain}{p}")
        for e in re.findall(r"mailto:([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})", html or "", re.I) + sources.EMAIL_ANY.findall(sources.deobfuscate(html)):
            e = e.lower().strip(".")
            loc, _, dm = e.partition("@")
            if (dm == domain or dm.endswith("." + domain)) and not JUNK.search(e) and not re.search(r"sentry|wixpress|noreply|no-reply|privacy|abuse|legal|dpo|gdpr|press|jobs|careers|recruit|hr@", e) and e not in found:
                found.append(e)
        if len(found) >= 3:
            break
    found.sort(key=lambda e: next((i for i, k in enumerate(PREFERRED) if e.split("@")[0].startswith(k)), 99))
    if found: return found[0]
    try:                                                                   # nothing printed on the site: a general inbox is used only when the company's mail server confirms it exists
        with _FB_LOCK:                                                     # capped per run: each check can wait on a slow mail server, and the collect job has a time limit
            if _FB[0] >= int(os.getenv("DEV_SMTP_FALLBACK_MAX", "60")): return ""
            _FB[0] += 1
        for loc in ("hello", "info"):
            a = f"{loc}@{domain}"
            if _VER.verify(a)[0] == "valid": return a
    except Exception:
        pass
    return ""


import emailverify as _ev, threading as _th
_VER = _ev.Verifier(None)
_FB, _FB_LOCK = [0], _th.Lock()


def enrich(leads, limit=int(os.getenv("DEV_ENRICH_MAX", "400")), deadline=None):
    """Company website address for leads without one, run 12 at a time."""
    import sources
    from concurrent.futures import ThreadPoolExecutor
    todo = [l for l in leads if not l["email"] and l["company"] and len(l["company"]) >= 3][:limit]

    def one(l):
        try:
            dom = sources.guess_domain(l["company"], l.get("site", ""))
            if dom:
                l["email"] = contact_email(dom)
        except Exception:
            pass
    ex = ThreadPoolExecutor(max_workers=12)
    futs = [ex.submit(one, l) for l in todo]
    from concurrent.futures import wait
    done, pending = wait(futs, timeout=max(120.0, deadline - time.time()) if deadline else None)
    for f in pending: f.cancel()
    ex.shutdown(wait=False, cancel_futures=True)                           # leads whose site lookup is still running keep no address; they are retried by reenrich next time
    print(f"DEV enrich: looked up {len(done)} of {len(todo)} companies, {sum(1 for l in todo if l['email'])} got an address")


def intel_feeds():
    """Funding news (Dealroom, TechCrunch, Crunchbase News, Inc42, Entrackr, YourStory) and newsletters: companies that just raised,
    launched or expanded, or whose problems an essay describes. See intel.py / intel_sources.txt."""
    import intel
    sp = intel._open()
    intel.collect(sp)
    return intel.dev_leads(sp)


def collect(group="all"):
    """All sources run at the same time (threads). group: 'posts' (HN, Reddit, boards, funding, LinkedIn/X, YC),
    'tenders' (EU/UK/World Bank, ~200 government portals, award winners) or 'all'. Nothing waits on anything else."""
    pit = pitches()
    rx = re.compile(r"forward.?deployed|solutions? (engineer|architect)|implementation (engineer|consultant)|customer engineer|data engineer|analytics engineer|automation|ai (engineer|agent|transformation|lead)|agentic|\bmcp\b|integration (engineer|specialist)|etl|head of product|fractional|product strategy", re.I)
    posts = [("HN", hn), ("Reddit", reddit), ("Remote boards", lambda: remote_boards(rx)), ("Funding news", funding_news), ("Intel feeds", intel_feeds), ("Reddit RSS", reddit_rss),
             ("YC hiring", yc_hiring), ("Show HN", show_hn), ("Stale jobs", stale_jobs), ("Partner directories", partner_directories), ("LinkedIn/X posts", social), ("Google LinkedIn posts", google_posts)]
    tend = [("EU tenders", tenders), ("UK tenders", uk_tenders), ("World Bank tenders", worldbank_tenders), ("Tender portals", portal_tenders), ("Award winners", award_winners), ("TED winners", ted_winners), ("WB winners", wb_winners), ("UK grants", uk_grants)]
    srcs = posts if group == "posts" else tend if group == "tenders" else posts + tend
    from concurrent.futures import ThreadPoolExecutor

    def run(item):
        name, fn = item
        try:
            got = fn()
        except Exception as e:
            print(f"[warn] {name}: {e}"); got = []
        print(f"DEV source {name}: {len(got)} leads"); return got
    allv = []
    t0 = time.time(); budget = float(os.getenv("DEV_COLLECT_BUDGET_MIN", "30")) * 60            # the job is cut at 40 minutes and would lose everything, so it stops waiting at 30
    from concurrent.futures import wait
    ex = ThreadPoolExecutor(max_workers=len(srcs))
    futs = {ex.submit(run, s): s[0] for s in srcs}
    done, pending = wait(list(futs), timeout=budget * 0.75)
    for f in done:
        allv += f.result()
    if pending: print("DEV sources still running at the time limit, skipped this run:", ", ".join(futs[f] for f in pending))
    ex.shutdown(wait=False, cancel_futures=True)
    for l in allv:
        l["pitch"] = classify(l, pit)
    from roles import blocked_company
    allv = [l for l in allv if l["pitch"] and not blocked_company(l["company"], l["name"], l["email"], l["text"][:600], l["url"])]   # same exclusions as job leads
    enrich([l for l in allv if not l["email"]], deadline=t0 + budget)
    return allv


def save(spreadsheet, leads):
    try:
        ws = spreadsheet.worksheet(TAB)
    except Exception:
        ws = spreadsheet.add_worksheet(TAB, 2000, len(HEADER)); ws.update(range_name="A1", values=[HEADER])
    if ws.col_count < len(HEADER):
        ws.resize(cols=len(HEADER))
    if len(ws.row_values(1)) < len(HEADER):
        ws.update(range_name="A1", values=[HEADER])
    rows = ws.get_all_values()[1:]
    try:
        import suppression
        gone = suppression.load(spreadsheet)                       # opted-out addresses are never queued again
        leads = [l for l in leads if not (l.get("email") and l["email"].lower() in gone)]
    except Exception:
        pass
    have = {(r[0] or "").lower() for r in rows if r}
    urls = {r[7] for r in rows if len(r) > 7}
    noemail = {r[7]: n for n, r in enumerate(rows, start=2) if len(r) > 7 and not r[0]}
    ups = []
    for l in leads:   # rows saved earlier without an address: fill it in when this run found one
        n = noemail.get(l["url"])
        if n and l["email"] and l["email"].lower() not in have:
            ups.append({"range": f"A{n}:B{n}", "values": [[l["email"], "tender: review" if l["source"].endswith("tender") else "queued"]]}); have.add(l["email"].lower())
    for i in range(0, len(ups), 100):
        ws.batch_update(ups[i:i + 100])
    if ups:
        print(f"DEV backfilled {len(ups)} existing rows with an email")
    new, seen = [], set()
    for l in leads:
        key = l["email"] or l["url"]
        if not key or key.lower() in have or l["url"] in urls or key in seen:
            continue
        seen.add(key)
        st = "tender: review" if l["source"].endswith("tender") else "queued" if l["email"] else "no email"   # tenders are reviewed by you, never auto-emailed
        c, tier = (l["country"], 2) if l.get("country") else country_of(l)
        new.append([l["email"], st, l["company"], l["name"], l["pitch"], l["text"][:160], l["source"], l["url"]] + [""] * 10
                   + [datetime.now(timezone.utc).strftime("%Y-%m-%d"), c, tier])
    if new:
        ws.append_rows(new, insert_data_option="INSERT_ROWS")
    print(f"DEV leads saved: {len(new)} new, {sum(1 for n in new if n[1]=='queued')} with an email")
    return new


def reenrich(spreadsheet, limit=300):
    """Rows saved earlier without an email: try the company site again; a found address turns the row into 'queued'."""
    ws = spreadsheet.worksheet(TAB)
    vals = ws.get_all_values()
    idx = {h: i for i, h in enumerate(HEADER)}
    todo = []
    for n, v in enumerate(vals[1:], start=2):
        v = v + [""] * len(HEADER)
        if v[idx["company"]] and not v[idx["email"]] and not v[idx["source"]].startswith(("Tender portal", "Alert")) and (
                v[idx["status"]] == "no email" or (v[idx["status"]] == "tender: review" and v[idx["source"]].endswith("tender"))):
            todo.append((n, {"company": v[idx["company"]], "email": "", "site": "", "keep": v[idx["status"]] == "tender: review"}))
    todo = todo[:limit]
    enrich([t[1] for t in todo], limit=limit)
    from gspread.utils import rowcol_to_a1
    ups = []
    for n, l in todo:
        if l["email"]:
            ups.append({"range": f"A{n}:B{n}", "values": [[l["email"], "tender: review" if l.get("keep") else "queued"]]})
    for i in range(0, len(ups), 100):
        ws.batch_update(ups[i:i + 100])
    print(f"DEV re-enrich: {len(todo)} rows tried, {len(ups)} now have an email")


if __name__ == "__main__":
    import gspread, tracker
    from google.oauth2.service_account import Credentials
    ws = tracker.open_sheet()
    sp = ws.spreadsheet
    grp = sys.argv[1] if len(sys.argv) > 1 else "all"
    save(sp, collect(grp))
    reenrich(sp)
    sys.stdout.flush(); os._exit(0)                                       # leave even if a slow source thread is still running
