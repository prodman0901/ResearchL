"""PM job newsletters on Substack: read their recent posts (public RSS), pull out every direct job link (Lever, Greenhouse, Ashby, Workable,
Rippling, LinkedIn jobs...), and add the Product Manager roles through the curated-jobs path (read page, filters, Sheet1, auto-apply).
Newsletters: substack_feeds.txt plus anything Substack's own search returns for PM job queries. Run daily by watch-sources.yml."""
import json, os, re, sys, time
import requests, feedparser

DAYS = int(os.getenv("SUBSTACK_DAYS", "21"))
JOB_HOST = re.compile(r"https?://(?:[\w.-]*\.)?(?:lever\.co|greenhouse\.io|ashbyhq\.com|workable\.com|rippling\.com|myworkdayjobs\.com|smartrecruiters\.com|bamboohr\.com|linkedin\.com/jobs|wellfound\.com/jobs|jobs\.[\w-]+\.\w+|careers\.[\w-]+\.\w+)/[^\s\"'<>)]+", re.I)
QUERIES = ["product manager jobs", "product jobs india", "remote product jobs", "pm jobs newsletter", "product management jobs weekly", "hiring product managers"]
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}


def feeds():
    out = {}
    try:
        for l in open("substack_feeds.txt"):
            l = l.split("#")[0].strip()
            if l: out[l.lower().replace("https://", "").split("/")[0]] = l
    except FileNotFoundError:
        pass
    for q in QUERIES:                                            # Substack's own search; the response shape is logged so a change is visible
        for url in ("https://substack.com/api/v1/publication/search", "https://substack.com/api/v1/search/publications"):
            try:
                r = requests.get(url, params={"query": q, "page": 0, "limit": 20}, headers={**UA, "Accept": "application/json"}, timeout=20)
                d = r.json()
                pubs = d.get("publications") or d.get("results") or []
                for p in pubs:
                    host = p.get("custom_domain") or (p.get("subdomain") and p["subdomain"] + ".substack.com")
                    blob = f"{p.get('name','')} {p.get('hero_text','')} {p.get('description','')}".lower()
                    if host and re.search(r"\b(product|pm)\b", blob) and re.search(r"job|hiring|career|role|opening|opportunit", blob):
                        out.setdefault(host, host)
                break
            except Exception as e:
                print(f"SUBSTACK search {q!r} via {url.rsplit('/', 1)[1]}: {type(e).__name__} (status {getattr(locals().get('r'), 'status_code', '?')}, starts {getattr(locals().get('r'), 'text', '')[:60]!r})")
    return out


def job_links(host):
    f = feedparser.parse(requests.get(f"https://{host}/feed", headers=UA, timeout=25).content)
    cut = time.time() - DAYS * 86400
    links = []
    for e in f.entries:
        t = time.mktime(e.published_parsed) if getattr(e, "published_parsed", None) else time.time()
        if t < cut: continue
        body = " ".join(c.get("value", "") for c in e.get("content", [])) + " " + e.get("summary", "")
        for m in re.finditer(r'href=\"([^\"]+)\"', body):
            u = m.group(1).replace("&amp;", "&")
            if JOB_HOST.match(u) and "substack.com" not in u and u not in links: links.append(u)
    return links


def main():
    import add_posts, curated_jobs, tracker
    os.environ.setdefault("LENIENT_ADD", "yes")
    fs = feeds()
    print(f"SUBSTACK {len(fs)} newsletters:", ", ".join(sorted(fs)[:20]))
    have = set(tracker.open_sheet().col_values(tracker.sheet_col(tracker.open_sheet(), "post_url")))
    urls = []
    for host in fs:
        try:
            ls = [u for u in job_links(host) if u not in have]
            print(f"SUBSTACK {host}: {len(ls)} new job links")
            urls += ls
        except Exception as e:
            print(f"SUBSTACK {host}: {type(e).__name__} {str(e)[:80]}")
    urls = list(dict.fromkeys(urls))[:int(os.getenv("SUBSTACK_MAX", "40"))]
    if not urls:
        return
    posts = curated_jobs.read(urls)
    add_posts.process(posts, True, len(urls))


if __name__ == "__main__":
    main()
