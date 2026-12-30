"""Read-only: for the queued job emails held as 'dns unavailable', which DNS error does each domain give? Exception class and domain length only (logs are public)."""
import collections, dns.resolver
import mailer, tracker
sp = tracker.open_sheet().spreadsheet
log = sp.worksheet(mailer.LOG_TAB).get_all_values(); h = log[0]; ix = {c: i for i, c in enumerate(h)}
doms = sorted({r[ix["to"]].split("@")[-1].lower() for r in log[1:] if len(r) > ix["status"] and r[ix["status"]] == "queued" and "@" in r[ix["to"]]})
res = dns.resolver.Resolver(); res.lifetime = 6; res.timeout = 3; c = collections.Counter()
for d in doms:
    for kind in ("MX", "A"):
        try: ans = res.resolve(d, kind); c[f"{kind} ok ({len(ans)})"] += 1; break
        except Exception as e: c[f"{kind} {type(e).__name__}"] += 1
print("DNSDIAG queued job domains:", len(doms), dict(c))
print("DNSDIAG resolver nameservers:", len(res.nameservers))
