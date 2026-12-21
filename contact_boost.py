"""Second pass for companies where the plain site check found no hiring address. Unusual but public places, in order:
  1. more pages on the company's own domain and its careers./jobs. sub-domains (apply, work-with-us, grievance / contact pages that name an HR inbox),
  2. the Internet Archive's saved copies of the contact / careers / about pages (an address that was published and later removed),
  3. search-result snippets: job posts and 'send your resume to ...' lines on the open web that carry an address at the company's domain
     (an HR person's address from such a line counts when the line is about hiring / resumes).
Companies without a known domain get one from a name guess or the App Store listing. Findings go into tab company_contacts, which contact_finder.py then uses to queue the first emails."""
import json, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor
import requests
import tracker, sources

MAX = int(os.getenv("BOOST_MAX", "60"))
SEARCH_MAX = int(os.getenv("BOOST_SEARCH_MAX", "25"))
PAGES = ["/careers", "/careers/", "/jobs", "/join-us", "/work-with-us", "/contact", "/contact-us", "/about", "/about-us", "/team", "/hr", "/recruitment", "/grievance", "/company", "/life-at"]
SUBS = ["careers", "jobs", "join", "work"]
HIRING_LINE = re.compile(r"resume|\bcv\b|curriculum|apply|hiring|recruit|vacanc|opening|career|talent|\bhr\b", re.I)
BAD = re.compile(r"noreply|no-reply|donotreply|privacy|legal|abuse|security|dpo|sales|billing|invoice|press|media|investor|support|help|info@|webmaster|admin@", re.I)


def ok_hiring(e, domain):
    local, _, d = e.lower().partition("@")
    return (d == domain or d.endswith("." + domain)) and local.replace(".", "").replace("-", "").replace("_", "") in sources.HIRING_LOCALS and not sources.THIRD_PARTY.search(e)


def pull(html, domain, any_person=False, context_ok=False):
    out = []
    t = sources.deobfuscate(html or "")
    for m in sources.EMAIL_ANY.finditer(t):
        e = m.group(0).lower().strip(".")
        local = e.split("@")[0]
        if len(local) < 2 or not re.fullmatch(r"[a-z0-9](?:[a-z0-9._+-]*[a-z0-9])?", local) or local.startswith("non-"):
            continue                                            # fragments such as 'non-@...' from running text
        if e in out or sources.THIRD_PARTY.search(e) or not (e.split("@")[1] == domain or e.split("@")[1].endswith("." + domain)):
            continue
        if ok_hiring(e, domain):
            out.append(e)
        elif any_person and context_ok and not BAD.search(e) and HIRING_LINE.search(t[max(0, m.start() - 160): m.end() + 160]):
            out.append(e)                                      # a named person's address on a 'send your resume' line
    return out


def own_site(domain):
    found = []
    for host in [domain] + [f"{s}.{domain}" for s in SUBS]:
        for p in (PAGES if host == domain else ["", "/contact"]):
            for e in pull(sources.page(f"https://{host}{p}", timeout=6), domain):
                if e not in found: found.append(e)
            if len(found) >= 2: return found[:3]
    return found[:3]


def archive(domain):
    found = []
    for p in ("/careers", "/contact", "/contact-us", "/about", "/jobs", ""):
        try:
            r = requests.get(f"https://web.archive.org/web/2/https://{domain}{p}", headers=sources.HEADERS, timeout=12)
            if r.status_code == 200:
                for e in pull(r.text, domain):
                    if e not in found: found.append(e)
        except Exception:
            pass
        if len(found) >= 2: break
    return found[:3]


def via_search(items):
    """items: [(company, domain)] -> {company: [emails]} from search snippets."""
    import browser_search
    qs, owner = [], {}
    for c, d in items:
        for q in (f'"@{d}" resume hr email', f'{c} hr email id send resume careers'):
            qs.append(q); owner[q] = (c, d)
    res = {}
    hits = browser_search.search(qs, engines=("bing", "yahoo", "brave"), retries=0, pause=(2, 4), profiles="any")
    for h in hits:
        blob = f"{h.get('title', '')} {h.get('text', '')}"
        for c, d in items:
            if d in blob.lower():
                for e in pull(blob, d, any_person=True, context_ok=True):
                    res.setdefault(c, [])
                    if e not in res[c]: res[c].append(e)
    return res


def main():
    ws = tracker.open_sheet(); sp = ws.spreadsheet
    rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
    g = lambda r, c: (r + [""] * len(h))[ix[c]].strip() if c in ix else ""
    need = {}
    for r in rows[1:]:
        if g(r, "company") and re.search(r"india", g(r, "country"), re.I) and not g(r, "emails") and not g(r, "phones") and g(r, "status").lower().startswith("to do"):
            need[g(r, "company").lower()] = need.get(g(r, "company").lower(), 0) + 1
    tab = sp.worksheet("company_contacts"); cc = tab.get_all_values()
    todo = [(n, r) for n, r in enumerate(cc, start=1) if n > 1 and r and r[0].lower() in need and not (len(r) > 2 and r[2].strip())]
    todo.sort(key=lambda x: -need.get(x[1][0].lower(), 0))
    todo = todo[:MAX]
    print(f"BOOST {len(todo)} companies to retry (of {len(need)} without a contact)")

    def work(item):
        n, r = item
        c, d = r[0], (r[1] if len(r) > 1 else "")
        try:
            if not d:
                import product_leaders
                d = product_leaders.sources_domain(c)
            if not d:
                return n, c, "", [], "no domain"
            e = own_site(d)
            if e: return n, c, d, e, "own site"
            e = archive(d)
            return n, c, d, e, "archive.org" if e else ""
        except Exception as ex:
            return n, c, "", [], type(ex).__name__
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(work, todo))
    left = [(c, d) for _, c, d, e, s in res if d and not e][:SEARCH_MAX]
    if left:
        try:
            found = via_search(left)
            res = [(n, c, d, e or found.get(c, []), s or ("search snippet" if found.get(c) else "")) for n, c, d, e, s in res]
        except Exception as ex:
            print(f"BOOST search skipped: {type(ex).__name__} {str(ex)[:80]}")
    today = time.strftime("%Y-%m-%d", time.gmtime())
    ups = []
    for n, c, d, e, s in res:
        ups.append({"range": f"B{n}:D{n}", "values": [[d, ", ".join(e[:3]), today]]})
        print(f"BOOST | {c} | {d or '-'} | {', '.join(e[:3]) or '-'} | {s or 'nothing'}")
    for i in range(0, len(ups), 200):
        tab.batch_update(ups[i:i + 200], value_input_option="RAW")
    got = sum(1 for _, _, _, e, _ in res if e)
    print(f"BOOST retried {len(res)} companies, {got} now have an address")
    if got and os.getenv("GH_TOKEN") and os.getenv("GH_REPO"):
        import subprocess
        subprocess.run(["gh", "api", "-X", "POST", f"repos/{os.environ['GH_REPO']}/actions/workflows/contact-finder.yml/dispatches", "-f", "ref=main"], check=False)
        print("BOOST contact finder dispatched to queue the emails")
    if len(todo) >= MAX and os.getenv("GH_TOKEN") and os.getenv("GH_REPO"):
        import subprocess
        subprocess.run(["gh", "api", "-X", "POST", f"repos/{os.environ['GH_REPO']}/actions/workflows/contact-boost.yml/dispatches", "-f", "ref=main"], check=False)
        print("BOOST next batch dispatched")


if __name__ == "__main__":
    main()
