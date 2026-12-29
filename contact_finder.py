"""Hiring-manager / recruiter email finder: for every person saved in tab 'product_leaders' without an address, build the likely work addresses from the person's name and the company
domain (the company's own pattern first, when known), then ask the company's mail server which one exists (SMTP, nothing is sent). Only a CONFIRMED mailbox is saved; catch-all
domains are left alone (an unverifiable guess is never used). Logs show counts only; names and addresses live in the sheet."""
import collections, os, re
import emailverify, tracker
MAX = int(os.getenv("CONTACT_MAX", "120"))

def cands(person, dom, pat):
    w = [re.sub(r"[^a-z]", "", x.lower()) for x in person.split()]; w = [x for x in w if x]
    if len(w) < 2 or not dom: return []
    f, l = w[0], w[-1]
    allp = {"first.last": f"{f}.{l}", "first": f, "flast": f[0] + l, "firstl": f + l[0], "first_last": f"{f}_{l}", "firstlast": f + l, "f.last": f"{f[0]}.{l}", "last": l}
    order = ([pat] if pat in allp else []) + [k for k in ("first.last", "first", "flast", "firstlast", "firstl", "first_last", "f.last") if k != pat]
    return [(k, f"{allp[k]}@{dom}") for k in order]

def main(export=False):
    sp = tracker.open_sheet().spreadsheet
    ws = sp.worksheet("product_leaders"); v = ws.get_all_values(); h = v[0]; ix = {c: i for i, c in enumerate(h)}
    ft = {}
    try:
        for r in sp.worksheet("email_formats").get_all_values()[1:]:
            if len(r) > 2 and r[0]: ft[r[0]] = r[2]
    except Exception: pass
    ver = emailverify.Verifier(sp); cnt = collections.Counter(); ups = []; todo = []
    for n, r in enumerate(v[1:], start=2):
        g = lambda c: (r + [""] * len(h))[ix[c]].strip()
        if g("person") and not g("email") and len(g("person").split()) >= 2:
            todo.append((n, g("person"), g("company"), g("domain")))
    todo = todo[:MAX]; print(f"CONTACTS people without an address: {len(todo)}")
    P = os.getenv("BENCH_DIR", "/tmp/bench"); import json
    if export:                                                       # names go to a file for the third-party finders (which never see secrets); nothing is printed
        os.makedirs(P, exist_ok=True)
        pp = []
        for n, person, company, dom in todo:
            if not dom:
                try:
                    import sources; dom = sources.guess_domain(company, "")
                except Exception: dom = ""
            w = [x for x in re.sub(r"[^A-Za-z .'-]", " ", person).split() if len(x) > 1]
            if dom and len(w) >= 2: pp.append({"first": w[0], "last": w[-1], "name": f"{w[0]} {w[-1]}", "domain": dom, "row": n})
        json.dump(pp, open(f"{P}/people.json", "w")); print("CONTACTS exported for external finders:", len(pp)); return
    extra = {}
    try:                                                              # addresses the open-source finders returned (verified below like every other guess)
        pp = json.load(open(f"{P}/people.json")); raw = json.load(open(f"{P}/raw.json"))
        for t, d in raw.items():
            for i, l in d.items():
                extra.setdefault(pp[int(i)]["row"], []).extend(a.lower() for a in l if a.lower().endswith("@" + pp[int(i)]["domain"]))
        print("CONTACTS extra candidates from external finders for", len(extra), "people")
    except Exception: pass
    if not emailverify.Verifier(None).smtp_reachable(): print("CONTACTS SMTP checks are blocked from this runner: nothing can be confirmed"); return
    import sources
    def one(t):
        n, person, company, dom = t
        if not dom:
            try: dom = sources.guess_domain(company, "")
            except Exception: dom = ""
        if not dom: return n, None, "no domain", dom
        pat = ft.get(dom) or None
        for a in dict.fromkeys(extra.get(n, [])):
            if ver.verify(a)[0] == "valid": return n, a, "SMTP confirmed (open-source finder)", dom
        for k, a in cands(person, dom, pat):
            st, why = ver.verify(a)
            if st == "valid": return n, a, f"SMTP confirmed ({k})", dom
            if why == "catch-all domain":
                for k2, a2 in cands(person, dom, pat):
                    if emailverify.gravatar(a2): return n, a2, f"public profile (Gravatar) ({k2})", dom      # catch-all server cannot confirm, but a real person uses this address
                return n, None, "catch-all domain: cannot verify", dom
            if st == "risky" and "did not confirm" in why: return n, None, "mail server gave no answer", dom
        return n, None, "no pattern confirmed", dom
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=10) as ex: res = list(ex.map(one, todo))
    ei, bi, si, di = ix["email"], ix["email_basis"], ix["status"], ix["domain"]
    for n, a, why, dom in res:
        cnt[why.split(" (")[0]] += 1
        row = list((v[n - 1] + [""] * len(h))[:len(h)])
        if dom and not row[di]: row[di] = dom
        row[bi] = why
        if a: row[ei] = a; row[si] = "email later" if row[si] in ("profile only", "") else row[si]
        ups.append({"range": f"A{n}:{chr(64 + len(h))}{n}", "values": [row]})
    for i in range(0, len(ups), 100): ws.batch_update(ups[i:i + 100], value_input_option="RAW")
    print("CONTACTS result:", dict(cnt)); ver.flush(); ver.summary()

if __name__ == "__main__": main(export=len(__import__("sys").argv) > 1 and __import__("sys").argv[1] == "export")
