"""Read-only experiment for JOB leads: can we reach the person who posted/hires? For sheet rows with a post author and company but no email, guess the company domain,
build likely addresses from the person's name (first.last, first, flast ...), then ask the company's mail server whether each mailbox exists (SMTP RCPT, nothing is sent).
Also looks for a hiring inbox on the company site. Counts only (logs are public); writes nothing."""
import collections, os, random, re, smtplib, string
from concurrent.futures import ThreadPoolExecutor
import emailcheck, email_format, sources, tracker

N = int(os.getenv("LAB_N", "100"))
sp = tracker.open_sheet().spreadsheet
v = sp.worksheet("product_leaders").get_all_values(); h = v[0]
rows = [dict(zip(h, r + [""] * len(h))) for r in v[1:]]
def person(r):
    w = [x for x in re.sub(r"[^A-Za-z .'-]", " ", r["person"] or "").split() if len(x) > 1]
    return w if 2 <= len(w) <= 4 else []
named = [r for r in rows if person(r) and r["company"]]
print(f"LAB product_leaders rows {len(rows)} | with a name and company {len(named)} | already have an email {sum(1 for r in named if r['email'].strip())} | titles: {dict(collections.Counter(('hr/talent' if re.search(r'recruit|talent|hr|people|human', r['title'], re.I) else 'product') for r in named))}")
named = [r for r in named if not r["email"].strip()]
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
        dom = (r["domain"] or "").strip() or sources.guess_domain(r["company"], ""); 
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
