"""Company contact finder. For India roles in Sheet1 whose company has no email or phone:
  1. look each company up (its own site: published careers / jobs / hr / recruitment / talent / product-team addresses, same domain only; remembered in tab company_contacts),
  2. put the address on that company's open rows (emails, reach_via=Email, contact_found=yes), and
  3. queue the normal first email for those rows (mailer.send_applications: same resume, tone, limits and weekend rule as every other email).
It works in chunks of 40 companies and applies each chunk straight away, biggest companies first; if time or companies are left it dispatches itself again."""
import collections, os, re, subprocess, time
import tracker, sources

CHUNK = int(os.getenv("CONTACT_CHUNK", "40"))
BUDGET = float(os.getenv("CONTACT_BUDGET_MIN", "16")) * 60
APPLY = os.getenv("APPLY", "no") == "yes"
norm = lambda s: (s or "").strip().lower()


def apply_hits(ws, sp, h, ix, hit, by):
    from gspread.utils import rowcol_to_a1
    EM, RV, CF = ix["emails"] + 1, ix["reach_via"] + 1, ix["contact_found"] + 1
    ups, queue = [], []
    for k, e in hit:
        for n, r in by[k][:3]:                                      # at most 3 roles per company
            r = r + [""] * (len(h) - len(r))
            r[ix["emails"]], r[ix["reach_via"]], r[ix["contact_found"]] = ", ".join(e), "Email", "yes"
            ups += [{"range": rowcol_to_a1(n, EM), "values": [[", ".join(e)]]}, {"range": rowcol_to_a1(n, RV), "values": [["Email"]]}, {"range": rowcol_to_a1(n, CF), "values": [["yes"]]}]
            queue.append(r)
    for i in range(0, len(ups), 300):
        ws.batch_update(ups[i:i + 300], value_input_option="RAW")
    from mailer import send_applications
    tracker.sync_status(ws, send_applications(sp, queue, h))
    return len(queue)


def main():
    t0 = time.time()
    ws = tracker.open_sheet(); sp = ws.spreadsheet
    rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
    g = lambda r, c: (r + [""] * len(h))[ix[c]].strip() if c in ix else ""
    by = collections.defaultdict(list)
    for n, r in enumerate(rows[1:], start=2):
        if g(r, "company") and re.search(r"india", g(r, "country"), re.I) and not g(r, "emails") and not g(r, "phones") \
                and g(r, "status").lower().startswith("to do") and "@" not in g(r, "apply_links"):
            by[norm(g(r, "company"))].append((n, r))
    ordered = sorted(by.items(), key=lambda kv: -len(kv[1]))
    print(f"FINDER {len(ordered)} India companies with open roles and no contact ({sum(len(v) for _, v in ordered)} rows); apply={APPLY}")
    names = {k: g(v[0][1], "company") for k, v in ordered}
    sources.COMPANY_LOOKUP_MAX = CHUNK
    done = found = queued = 0
    for c in range(0, len(ordered), CHUNK):
        if time.time() - t0 > BUDGET:
            break
        chunk = ordered[c:c + CHUNK]
        known = sources.company_contacts(sp, [(names[k], "") for k, _ in chunk])           # new ones are looked up and remembered
        hit = [(k, [e for e in known.get(k, []) if re.fullmatch(r"[a-z0-9](?:[a-z0-9._+-]*[a-z0-9])@[a-z0-9.-]+\.[a-z]{2,}", e.strip().lower()) and len(e.split("@")[0]) >= 3][:2]) for k, _ in chunk]
        hit = [(k, e) for k, e in hit if e]
        done += len(chunk); found += len(hit)
        for k, e in hit: print("FINDER |", names[k], "|", ", ".join(e), "|", len(by[k]), "open roles")
        if APPLY and hit:
            queued += apply_hits(ws, sp, h, ix, hit, by)
            print(f"FINDER chunk {c // CHUNK + 1}: {len(hit)} companies; role rows queued for email so far: {queued}")
    left = len(ordered) - done
    print(f"FINDER checked {done} of {len(ordered)} companies, {found} have a hiring address, {queued} role rows queued, {left} companies left")
    if APPLY and left > 0 and os.getenv("GH_TOKEN") and os.getenv("GH_REPO"):
        subprocess.run(["gh", "api", "-X", "POST", f"repos/{os.environ['GH_REPO']}/actions/workflows/contact-finder.yml/dispatches", "-f", "ref=main"], check=False)
        print("FINDER next batch dispatched")


if __name__ == "__main__":
    main()
