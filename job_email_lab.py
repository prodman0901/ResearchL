"""Read-only experiment for JOB leads: can we reach the person who posted/hires? For sheet rows with a post author and company but no email, guess the company domain,
build likely addresses from the person's name (first.last, first, flast ...), then ask the company's mail server whether each mailbox exists (SMTP RCPT, nothing is sent).
Also looks for a hiring inbox on the company site. Counts only (logs are public); writes nothing."""
import collections, os, random, re, smtplib, string
from concurrent.futures import ThreadPoolExecutor
import emailcheck, email_format, sources, tracker

N = int(os.getenv("LAB_N", "100"))
ws = tracker.open_sheet(); v = ws.get_all_values(); h = v[0]
rows = [dict(zip(h, r + [""] * len(h))) for r in v[1:]]
has_co = [r for r in rows if len(r["company"]) >= 2]
no_em = [r for r in has_co if not (r["emails"] or "").strip()]
def slug_name(u):
    m = re.search(r"linkedin\.com/in/([^/?#]+)", u or "")
    if not m: return ""
    parts = [p for p in re.split(r"[-_]", m.group(1)) if p]
    parts = [p for p in parts if re.fullmatch(r"[A-Za-z]{2,}", p)]          # drops hashes and numbers
    return " ".join(parts) if 2 <= len(parts) <= 3 else ""
def person(r):
    a = re.sub(r"[^A-Za-z .'-]", " ", r["author"] or "").strip() or slug_name(r["author_url"])
    w = [x for x in a.split() if len(x) > 1 and not x.lower().rstrip(".") in ("hr", "talent", "team", "recruiter", "hiring", "careers", "jobs")]
    return w if 2 <= len(w) <= 4 else []
named = [r for r in no_em if person(r)]
print(f"LAB sheet rows {len(rows)} | with company {len(has_co)} | without any email {len(no_em)} | of those with a named post author {len(named)}")
random.seed(11); sample = random.sample(named, min(N, len(named)))

def mx_of(dom):
    try:
        import dns.resolver
        return sorted(dns.resolver.resolve(dom, "MX"), key=lambda a: a.preference)[0].exchange.to_text().rstrip(".")
    except Exception: return ""
def rcpt(addr, mx):
    try:
        s = smtplib.SMTP(mx, 25, timeout=10); s.ehlo("mail.example.com"); s.mail("check@example.com")
        c, _ = s.rcpt(addr); s.quit(); return c in (250, 251)
    except Exception: return None
def catchall(dom, mx):
    return rcpt("".join(random.choices(string.ascii_lowercase, k=14)) + "@" + dom, mx)

def one(r):
    o = {"dom": "", "mx": "", "state": "no domain", "hit": "", "hiring_inbox": False}
    try:
        dom = sources.guess_domain(r["company"], ""); 
        if not dom: return o
        o["dom"] = dom; mx = mx_of(dom)
        if not mx: o["state"] = "domain has no mail server"; return o
        o["mx"] = mx
        try: o["hiring_inbox"] = bool(sources.site_emails(dom))
        except Exception: pass
        w = [re.sub(r"[^a-z]", "", x.lower()) for x in person(r)]; f, l = w[0], w[-1]
        cands = {"first.last": f"{f}.{l}", "first": f, "flast": f[0] + l, "firstl": f + l[0], "first_last": f"{f}_{l}", "firstlast": f + l}
        ca = catchall(dom, mx)
        if ca: o["state"] = "catch-all (cannot verify)"; return o
        if ca is None: o["state"] = "server would not answer"; return o
        for k, loc in cands.items():
            ok = rcpt(f"{loc}@{dom}", mx)
            if ok: o["state"] = "person's mailbox confirmed"; o["hit"] = k; return o
        o["state"] = "no pattern confirmed"
    except Exception: o["state"] = "error"
    return o

with ThreadPoolExecutor(max_workers=12) as ex: R = list(ex.map(one, sample))
c = collections.Counter(x["state"] for x in R)
print(f"LAB sample {len(R)} job leads with a named author and no email:")
for k, n in c.most_common(): print(f"LAB   {k}: {n}")
print("LAB winning pattern:", dict(collections.Counter(x["hit"] for x in R if x["hit"])))
print("LAB company site also shows a hiring/contact inbox:", sum(1 for x in R if x["hiring_inbox"]))
print("LAB domain found:", sum(1 for x in R if x["dom"]))
