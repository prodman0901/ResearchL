"""Read-only: why are queued job emails not going out? Counts of queued rows by verification verdict, plus the same for queued dev leads. No addresses printed."""
import collections
import mailer, tracker
sp = tracker.open_sheet().spreadsheet
ver = {r[0].lower(): (r[1], r[2]) for r in sp.worksheet("email_verify").get_all_values()[1:] if len(r) >= 3}
def tally(rows, key, name):
    c = collections.Counter(); why = collections.Counter()
    for r in rows:
        v = ver.get(r[key].strip().lower())
        st = v[0] if v else "not checked yet"; c[st] += 1
        if v and st != "valid": why[v[1][:34]] += 1
    print(f"QDIAG {name}: {sum(c.values())} queued | by verdict {dict(c)} | reasons {dict(why.most_common(5))}")
log = sp.worksheet(mailer.LOG_TAB).get_all_values(); h = log[0]; ix = {c: i for i, c in enumerate(h)}
q = [{"to": r[ix["to"]]} for r in log[1:] if len(r) > ix["status"] and r[ix["status"]] == "queued"]
tally(q, "to", "job emails")
dv = sp.worksheet("dev_leads").get_all_values(); dh = dv[0]; di = {c: i for i, c in enumerate(dh)}
dq = [{"email": r[di["email"]]} for r in dv[1:] if len(r) > di["status"] and r[di["status"]] == "queued" and "@" in r[di["email"]]]
tally(dq, "email", "dev leads")
print("QDIAG email_verify rows:", len(ver), "| by status", dict(collections.Counter(v[0] for v in ver.values())))
