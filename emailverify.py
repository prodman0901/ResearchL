"""Mailbox verification before any first email (goal: bounces near zero). Nothing is ever sent: the mail server of the recipient's domain is asked over SMTP whether the mailbox exists (RCPT TO, then QUIT).
Verdicts:  valid   = the server accepted this mailbox and rejects made-up ones (so it is not a catch-all)
           invalid = bad syntax, no mail server, or the server said the mailbox does not exist -> NEVER sent
           risky   = catch-all domain, greylisting / temporary answer, or the server would not answer -> kept for published addresses, never for guessed ones
Results are kept in tab 'email_verify' (30 days for valid, 90 for invalid, 7 for risky) so an address and a domain are asked once. Logs show counts only (logs are public).
VERIFY_MODE: relaxed (default) = valid goes out, and risky (catch-all / no answer) goes out too when the address was published by the company or person; strict = only valid goes out. Invalid never goes out; guessed addresses need valid. If SMTP is unreachable from this runner everything is risky,
so the gate drops to relaxed for that run (and says so) instead of silently stopping all sending."""
import datetime as dt, os, random, re, smtplib, string, threading, time
from concurrent.futures import ThreadPoolExecutor
import emailcheck

TAB = "email_verify"; HEAD = ["key", "status", "detail", "checked_at"]
TTL = {"valid": 30, "invalid": 90, "risky": 7}
FROM = os.getenv("VERIFY_FROM", "verify@example.com"); HELO = os.getenv("VERIFY_HELO", "mail.example.com")
MODE = os.getenv("VERIFY_MODE", "relaxed").lower()
PERM = re.compile(r"5\.1\.[123]|5\.4\.1|user unknown|no such user|does not exist|unknown user|invalid (?:mailbox|recipient)|mailbox (?:unavailable|not found)|address (?:not found|rejected)|recipient (?:address )?rejected|no mailbox", re.I)
_now = lambda: dt.datetime.utcnow()
_lock = threading.Lock(); _dom_lock = {}; _mx = {}


def _mx_host(dom):
    d = dom.lower()
    if d in _mx and _mx[d] != "?": return _mx[d]
    host = "?"
    for attempt in range(3):                                          # a lookup that merely failed is retried; only a clear answer is final
        try:
            import dns.resolver
            r = dns.resolver.Resolver(); r.lifetime = 6; r.timeout = 3
            try: host = sorted(r.resolve(d, "MX"), key=lambda a: a.preference)[0].exchange.to_text().rstrip(".")
            except dns.resolver.NoAnswer:
                try: r.resolve(d, "A"); host = d
                except dns.resolver.NoAnswer: host = ""
                except dns.resolver.NXDOMAIN: host = "-"
            except dns.resolver.NXDOMAIN: host = "-"
            break
        except Exception:
            host = "?"; time.sleep(1.5)
    _mx[d] = host; return host


def _rcpt(addr, mx):
    """('ok' | 'no' | 'unknown', reply text) for one mailbox on one server."""
    try:
        s = smtplib.SMTP(mx, 25, timeout=12); s.ehlo(HELO)
        c, _ = s.mail(FROM)
        if c >= 400: s.quit(); return "unknown", f"MAIL FROM refused {c}"
        code, msg = s.rcpt(addr); s.quit()
        txt = (msg or b"").decode("utf-8", "ignore")[:160]
        if code in (250, 251): return "ok", txt
        if 500 <= code < 600 and PERM.search(txt + f" {code}"): return "no", txt
        return "unknown", f"{code} {txt}"
    except Exception as e:
        return "unknown", type(e).__name__


def gravatar(addr):
    """True when the address has a public Gravatar profile picture: a person really uses it (works even on catch-all domains; only a minority of people have one)."""
    try:
        import hashlib, requests
        h = hashlib.md5(addr.strip().lower().encode()).hexdigest()
        return requests.get(f"https://gravatar.com/avatar/{h}?d=404", timeout=8).status_code == 200
    except Exception:
        return False


class Verifier:
    def __init__(self, spreadsheet=None):
        self.sp = spreadsheet; self.cache = {}; self.new = []; self.smtp_up = None; self.stats = {"valid": 0, "invalid": 0, "risky": 0, "cached": 0}
        if spreadsheet is not None:
            try:
                ws = spreadsheet.worksheet(TAB)
            except Exception:
                try: ws = spreadsheet.add_worksheet(TAB, 5000, len(HEAD)); ws.update(range_name="A1", values=[HEAD])
                except Exception: ws = None
            self.ws = ws
            if ws is not None:
                for r in ws.get_all_values()[1:]:
                    if len(r) >= 4 and r[0]: self.cache[r[0].lower()] = (r[1], r[2], r[3])
        else: self.ws = None

    def _fresh(self, key):
        v = self.cache.get(key)
        if not v: return None
        try: age = (_now() - dt.datetime.strptime(v[2][:16], "%Y-%m-%d %H:%M")).days
        except Exception: return None
        if v[1].startswith("dns unavailable"): return None                                      # a failed lookup is never remembered
        if v[0] == "risky" and v[1].startswith("server did not confirm"): return v if age < 1 else None   # temporary trouble: asked again the next day
        return v if age <= TTL.get(v[0], 7) else None

    def _put(self, key, status, detail):
        stamp = _now().strftime("%Y-%m-%d %H:%M")
        with _lock:
            self.cache[key] = (status, detail, stamp); self.new.append([key, status, detail[:80], stamp])

    def smtp_reachable(self):
        """Port 25 can fail now and then from a shared runner, so several big mail servers are tried twice before we say it is blocked."""
        if self.smtp_up is None:
            import socket
            self.smtp_up = False
            for _ in range(2):
                for h in ("gmail-smtp-in.l.google.com", "aspmx.l.google.com", "mta5.am0.yahoodns.net", "mx-aol.mail.gm0.yahoodns.net"):
                    try: socket.create_connection((h, 25), timeout=7).close(); self.smtp_up = True; break
                    except Exception: pass
                if self.smtp_up: break
                time.sleep(2)
        return self.smtp_up

    def _catchall(self, dom, mx):
        key = "@" + dom; c = self._fresh(key)
        if c: return c[0] == "catchall"
        res, txt = _rcpt("".join(random.choices(string.ascii_lowercase, k=16)) + "@" + dom, mx)
        self._put(key, "catchall" if res == "ok" else "ok" if res == "no" else "unknown", txt[:60])
        return res == "ok"

    def verify(self, addr):
        a = (addr or "").strip().lower().strip("<>.,;:'\"()[]"); c = self._fresh(a)
        if c: self.stats["cached"] += 1; return c[0], c[1]
        ok, why = emailcheck.check(a, dns_check=False)
        if not ok: return self._done(a, "invalid", why)
        dom = a.rsplit("@", 1)[1]; mx = _mx_host(dom)
        if mx == "-": return self._done(a, "invalid", "domain does not exist")
        if mx == "": return self._done(a, "invalid", "domain has no mail server")
        if mx == "?":
            self.stats["risky"] += 1; return "risky", "dns unavailable"            # not stored: the next run asks again
        with _lock: lk = _dom_lock.setdefault(dom, threading.Lock())
        with lk:                                                             # one question at a time per domain
            res, txt = _rcpt(a, mx); time.sleep(0.4)
            if res == "no": return self._done(a, "invalid", "mailbox does not exist")
            if res == "unknown": return self._done(a, "risky", "server did not confirm: " + txt[:50])
            if self._catchall(dom, mx): return self._done(a, "risky", "catch-all domain")
        return self._done(a, "valid", "mailbox confirmed")

    def _done(self, a, st, why):
        self.stats[st] += 1; self._put(a, st, why); return st, why

    def prefetch(self, addrs, workers=14, limit=400):
        todo = [a for a in dict.fromkeys(x.lower() for x in addrs if x and "@" in x) if not self._fresh(a)][:limit]
        if todo:
            with ThreadPoolExecutor(max_workers=workers) as ex: list(ex.map(self.verify, todo))
        return len(todo)

    def gate(self, addr, published=True):
        """(True, '') when this address may get a first email, else (False, reason)."""
        st, why = self.verify(addr)
        if st == "valid": return True, ""
        if st == "invalid": return False, why
        relaxed = MODE == "relaxed" or not self.smtp_reachable()
        if relaxed and published: return True, ""
        return False, "unverified: " + why

    def flush(self):
        if self.ws is not None and self.new:
            try: self.ws.append_rows(self.new, value_input_option="RAW", insert_data_option="INSERT_ROWS"); self.new = []
            except Exception as e: print("[warn] email_verify not saved:", str(e)[:80])

    def summary(self):
        s = self.stats; print(f"VERIFY checked: valid {s['valid']}, invalid {s['invalid']}, risky {s['risky']}, from cache {s['cached']} | mode {MODE}" + ("" if self.smtp_up is not False else " | SMTP unreachable: relaxed for this run"))
