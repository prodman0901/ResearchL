"""Company contact finder (backfill). For India roles in Sheet1 whose company has no email or phone:
  1. look each company up (its own site: published careers / jobs / hr / recruitment / talent addresses, same domain only; results are remembered in tab company_contacts),
  2. put the address on that company's open rows (emails, reach_via=Email, contact_found=yes), and
  3. APPLY=yes: queue the normal first email for those rows (mailer.send_applications: same resume, tone, limits and weekend rule as every other email).
Biggest first: companies with the most open roles. CONTACT_FIND_MAX companies per run (default 150)."""
import collections, os, re
import tracker, sources

MAX = int(os.getenv("CONTACT_FIND_MAX", "150"))
APPLY = os.getenv("APPLY", "no") == "yes"
norm = lambda s: (s or "").strip().lower()


def main():
    ws = tracker.open_sheet(); sp = ws.spreadsheet
    rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
    g = lambda r, c: (r + [""] * len(h))[ix[c]].strip() if c in ix else ""
    open_rows = {}
    by = collections.defaultdict(list)
    for n, r in enumerate(rows[1:], start=2):
        if g(r, "company") and re.search(r"india", g(r, "country"), re.I) and not g(r, "emails") and not g(r, "phones") \
                and g(r, "status").lower().startswith("to do") and "@" not in g(r, "apply_links"):
            by[norm(g(r, "company"))].append((n, r))
    ordered = sorted(by.items(), key=lambda kv: -len(kv[1]))
    print(f"FINDER {len(ordered)} India companies with open roles and no contact ({sum(len(v) for _, v in ordered)} rows)")
    names = {k: g(v[0][1], "company") for k, v in ordered}
    sources.COMPANY_LOOKUP_MAX = MAX
    known = sources.company_contacts(sp, [(names[k], "") for k, _ in ordered])           # looks up the ones never checked, memoised in company_contacts
    hit = [(k, [e for e in known.get(k, []) if "@" in e][:2]) for k, _ in ordered]
    hit = [(k, e) for k, e in hit if e]
    print(f"FINDER companies with a published hiring address: {len(hit)} of {len(ordered)} (checked so far)")
    for k, e in hit[:25]:
        print("FINDER |", names[k], "|", ", ".join(e), "|", len(by[k]), "open roles")
    if not APPLY or not hit:
        print("FINDER preview only (APPLY!=yes): nothing written to Sheet1, no emails queued"); return
    from gspread.utils import rowcol_to_a1
    EM, RV, CF = ix["emails"] + 1, ix["reach_via"] + 1, ix["contact_found"] + 1
    ups, queue = [], []
    for k, e in hit:
        for n, r in by[k][:3]:                                      # at most 3 roles per company, so one company never gets a pile of emails
            r = r + [""] * (len(h) - len(r))
            r[ix["emails"]], r[ix["reach_via"]], r[ix["contact_found"]] = ", ".join(e), "Email", "yes"
            ups += [{"range": rowcol_to_a1(n, EM), "values": [[", ".join(e)]]}, {"range": rowcol_to_a1(n, RV), "values": [["Email"]]}, {"range": rowcol_to_a1(n, CF), "values": [["yes"]]}]
            queue.append(r)
    for i in range(0, len(ups), 300):
        ws.batch_update(ups[i:i + 300], value_input_option="RAW")
    print(f"FINDER wrote emails on {len(queue)} rows for {len(hit)} companies")
    from mailer import send_applications
    tracker.sync_status(ws, send_applications(sp, queue, h))
    print("FINDER first emails queued through the normal mailer")


if __name__ == "__main__":
    main()
