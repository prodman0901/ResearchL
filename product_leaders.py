"""Find senior product people (Head of Product, VP / Director of Product, CPO, Group / Principal / Senior PM...) in the companies you have open India roles with.
Sources: public web search through the keyless browser search (LinkedIn profile pages that search engines index). Everything goes to tab 'product_leaders'
(company, person, title, linkedin, email guess and what it is based on). An email address is used ONLY when the company's own address pattern is known from a real
address of that domain (first.last@ or first@), and it is marked 'inferred'. LinkedIn itself cannot be messaged from a server (no login), so the profile link is kept for you.
Outreach = the normal personalised application email for that company's open role, addressed to the person (mailer.send_applications), capped per run."""
import collections, json, os, re
import gspread
from google.oauth2.service_account import Credentials

TAB = "product_leaders"
import email_format as ef
FORMAT_TAB = "email_formats"
HEAD = ["company", "person", "title", "linkedin", "domain", "email", "email_basis", "status", "found_at"]
SENIOR = re.compile(r"head of product|vp,? product|vice president,? product|director,? (?:of )?product|chief product|\bcpo\b|group product|principal product|senior (?:product|director)|product (?:head|lead|director)|lead product|gm,? product|general manager|talent acquisition|recruit\\w*|head of (?:hr|people|talent)|hr (?:head|manager|business partner|lead)|human resources|people (?:partner|operations|lead)|chief people", re.I)
MAX_COMPANIES = int(os.getenv("LEADERS_COMPANIES", "10"))
MAX_EMAILS = int(os.getenv("LEADERS_EMAILS", "20"))
GENERIC = {"info", "contact", "hello", "support", "help", "sales", "admin", "careers", "career", "jobs", "hr", "hiring", "talent", "recruiting", "recruitment", "people", "team", "office", "mail", "work", "press", "legal", "accounts", "billing", "enquiry", "enquiries"}


CRUMB = re.compile(r"^\s*(?:LinkedIn|Linkedin)?\s*(?:https?://\S+)?(?:\s*[\u203a>]\s*[^\s]+)*\s*", re.I)
JUNIOR = re.compile(r"intern\b|trainee|student|fresher", re.I)


def clean_title(raw):
    """'LinkedIn https://in.linkedin.com > in > slug Jane Doe - Head of Product at Acme | LinkedIn' -> 'Jane Doe - Head of Product at Acme'."""
    t = re.sub(r"\s+", " ", raw or "")
    t = CRUMB.sub("", t, count=1)
    t = re.sub(r"\s*[|\u2013\u2014]?\s*LinkedIn.*$", "", t, flags=re.I).strip()
    return t


def parse_profile(r, company):
    """(person, title) from a search hit such as 'Jane Doe - Head of Product at Acme | LinkedIn'; None when it is not a senior product / HR / talent person at this company."""
    t = clean_title(r.get("title") or "") or clean_title((r.get("text") or "")[:200])
    parts = [x.strip() for x in re.split(r"\s+[-\u2013\u2014]\s+", t) if x.strip()]
    if len(parts) < 2:
        return None
    person, title = re.sub(r"\s*\(.*?\)", "", parts[0]).strip(), " - ".join(parts[1:])
    blob = f"{t} {r.get('text', '')}".lower()
    first = re.sub(r"[^a-z0-9 ]", " ", company.lower()).split()[0] if company.split() else ""
    if not SENIOR.search(title) or JUNIOR.search(title) or len(person.split()) < 2 or len(person) > 40 or not first or first not in blob:
        return None
    return person, title[:90]


def pattern_for(domain, evidence):
    """'first.last' | 'first' | 'flast' from real addresses at this domain (never generic inboxes); None if there is no evidence."""
    c = collections.Counter()
    for e in evidence:
        local, _, d = e.lower().partition("@")
        if d != domain or local in GENERIC or re.sub(r"[^a-z]", "", local) in GENERIC:
            continue
        if re.fullmatch(r"[a-z]{2,}\.[a-z]{2,}", local): c["first.last"] += 1
        elif re.fullmatch(r"[a-z]{3,}", local): c["first"] += 1
    return c.most_common(1)[0][0] if c else None


def _old_make_email(person, domain, pattern):
    ws = [w for w in (re.sub(r"[^a-z]", "", x.lower()) for x in person.split()) if w]
    if len(ws) < 2 or not pattern or not domain:
        return ""
    local = {"first.last": f"{ws[0]}.{ws[-1]}", "first": ws[0]}.get(pattern, "")
    return f"{local}@{domain}" if local else ""


def sources_domain(company):
    """The company's own domain: a verified guess from its name, else the website in its App Store listing."""
    try:
        import sources
        d = sources.guess_domain(company, "")
        if d: return d
    except Exception:
        pass
    return ef.itunes_domain(company)[0]


def main():
    import browser_search, tracker
    ws = tracker.open_sheet(); sp = ws.spreadsheet
    rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
    g = lambda r, c: (r + [""] * len(h))[ix[c]].strip() if c in ix else ""
    open_rows = collections.defaultdict(list)
    for n, r in enumerate(rows[1:], start=2):
        if g(r, "company") and re.search(r"india", g(r, "country"), re.I) and g(r, "status").lower().startswith(("to do", "queued")):
            open_rows[g(r, "company")].append(r)
    try:
        tab = sp.worksheet(TAB)
    except gspread.WorksheetNotFound:
        tab = sp.add_worksheet(TAB, 2000, len(HEAD)); tab.update(range_name="A1", values=[HEAD])
    have = tab.get_all_values()
    done_co = {r[0].lower() for r in have[1:] if r and (r[1] or (len(r) > 8 and r[8] >= "2026-12-21 14:30"))}      # "nothing found" before the parser fix is searched again
    todo = [c for c, rs in sorted(open_rows.items(), key=lambda kv: -len(kv[1])) if c.lower() not in done_co and len(c) > 2][:MAX_COMPANIES]
    print(f"LEADERS {len(open_rows)} companies with open roles, {len(done_co)} already searched, searching {len(todo)} now")
    if not todo: return
    import emailverify
    VER = emailverify.Verifier(sp)
    __import__("atexit").register(VER.flush)
    domains = {}
    try:
        for r in sp.worksheet("company_contacts").get_all_values()[1:]:
            if len(r) > 1 and r[0] and r[1]: domains[r[0].lower()] = r[1]
    except Exception: pass
    try:
        ftab = sp.worksheet(FORMAT_TAB)
    except gspread.WorksheetNotFound:
        ftab = sp.add_worksheet(FORMAT_TAB, 2000, 5); ftab.update(range_name="A1", values=[["domain", "company", "pattern", "source", "found_at"]])
    formats = {r[0]: (r[2] or None, r[3]) for r in ftab.get_all_values()[1:] if r and r[0] and len(r) > 3}
    evidence = collections.defaultdict(list)
    for r in rows[1:]:
        for e in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", g(r, "emails")): evidence[e.split("@")[1].lower()].append(e)
    qs = []
    for c in todo:
        qs += [f"{c} head of product India linkedin", f"{c} director VP product linkedin", f"{c} talent acquisition HR head India linkedin"]
    hits = browser_search.search(qs, retries=1, pause=(3, 6), profiles=True)
    print(f"LEADERS search returned {len(hits)} profile links")
    if os.getenv("LEADERS_DEBUG"):                                  # shapes only: the person's name is masked in the public log
        for r in hits[:30]:
            t = re.sub(r"\s*[|\u2013\u2014]\s*LinkedIn.*$", "", r.get("title") or "", flags=re.I)
            print("LEADERS hit |", "NAME - " + " - ".join(t.split(" - ")[1:])[:90] if " - " in t else t[:60], "|", (r.get("text") or "")[:80].replace("\n", " "))
    out, queue, from_utc = [], [], __import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y-%m-%d %H:%M")
    for c in todo:
        found = []
        for r in hits:
            p = parse_profile(r, c)
            if p and r["link"] not in [x[2] for x in found]: found.append((p[0], p[1], r["link"]))
        dom = domains.get(c.lower(), "")
        if not dom and found:
            dom = sources_domain(c)
        pat, src = (None, "")
        if dom and found:
            pat, src = formats.get(dom) or (None, "")
            if not pat:
                pat, src = ef.discover(c, dom, evidence.get(dom, []), GENERIC, lambda qs: browser_search.search(qs, engines=("bing", "yahoo", "brave"), retries=0, pause=(2, 4), profiles="any"))
                ftab.append_rows([[dom, c, pat or "", src or "not found", from_utc]], value_input_option="RAW", insert_data_option="INSERT_ROWS")
                formats[dom] = (pat, src)
            if pat: print(f"LEADERS format | {c} | {dom} | {pat} | {src}")
        if not found:
            out.append([c, "", "", "", dom, "", "none found", "searched", from_utc]); continue
        for person, title, link in found[:3]:
            em = ef.build(person, dom, pat) if dom and pat else ""
            if em and not VER.gate(em, published=False)[0]: em = ""                         # a guessed address is used only when the company's mail server confirms the mailbox
            out.append([c, person, title, link, dom, em, f"inferred ({pat}): {src}" if em else "no address pattern known", "email queued" if em and len(queue) < MAX_EMAILS else ("profile only" if not em else "email later"), from_utc])
            print(f"LEADERS | {c} | {''.join(w[0] for w in person.split())[:3]}. | {title[:60]} | {'email inferred' if em else 'profile only'}")      # initials only: the log is public, the names are in tab product_leaders
            if em and len(queue) < MAX_EMAILS and open_rows.get(c):
                role = list(open_rows[c][0]) + [""] * (len(h) - len(open_rows[c][0]))
                role[ix["emails"]] = em; role[ix["author"]] = person; role[ix["reach_via"]] = "Email"; role[ix["contact_found"]] = "yes"
                role[ix["post_url"]] = g(role, "post_url") + "#lead-" + re.sub(r"[^a-z]", "", person.lower())[:14]
                queue.append(role)
    tab.append_rows(out, value_input_option="RAW", insert_data_option="INSERT_ROWS")
    print(f"LEADERS wrote {len(out)} rows; {sum(1 for r in out if r[1])} people found; emails to queue: {len(queue)}")
    if queue and os.getenv("APPLY", "yes") == "yes":
        from mailer import send_applications
        send_applications(sp, queue, h)
        print(f"LEADERS first emails queued to senior product people: {len(queue)}")


if __name__ == "__main__":
    main()
