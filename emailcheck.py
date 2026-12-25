"""Address hygiene + bounce parsing. One place for: 'is this a real, deliverable-looking address?' (before any email is sent) and
'which recipient failed, and why?' (when a mailer-daemon bounce comes back). Root cause of most 'address not found' bounces: addresses pulled out of
page text that were never real mailboxes (version numbers, hashes, placeholders, guessed formats, dead tender-portal contacts)."""
import email, re
from email.message import Message

SYNTAX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._%+'-]{0,63}@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}$")
JUNK_DOMAIN = re.compile(r"(^|\.)(sentry(?:-next)?\.(?:io|wixpress\.com)|wixpress\.com|sentry\.io|example\.(?:com|org|net)|domain\.com|yourcompany\.com|yourdomain\.com|company\.com|email\.com|test\.com|localhost|"
                         r"mydomain\.com|sample\.com|website\.com|mail\.com\.invalid)$", re.I)
JUNK_LOCAL = re.compile(r"^(your|you|yourname|name|firstname|lastname|first\.last|email|user|username|someone|test|testing|abc|xyz|xxx|john\.?doe|jane\.?doe|noreply|no-reply|donotreply|do-not-reply|mailer-daemon|postmaster)$", re.I)
HASHY = re.compile(r"^[0-9a-f]{24,}$", re.I)
_MX = {}


def _has_mail_server(domain):
    d = domain.lower()
    if d in _MX:
        return _MX[d]
    ok = True
    try:
        import dns.resolver, dns.exception
        res = dns.resolver.Resolver(); res.lifetime = 4; res.timeout = 3
        try:
            res.resolve(d, "MX"); ok = True
        except dns.resolver.NoAnswer:
            try: res.resolve(d, "A"); ok = True
            except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN): ok = False
        except dns.resolver.NXDOMAIN:
            ok = False
        except (dns.exception.Timeout, dns.resolver.NoNameservers):
            ok = True                                          # a lookup that failed to answer is not proof the domain is dead
    except Exception:
        ok = True
    _MX[d] = ok
    return ok


def check(addr, dns_check=True):
    """(True, "") when the address looks deliverable, else (False, reason)."""
    a = (addr or "").strip().strip("<>.,;:'\"()[]")
    if not SYNTAX.match(a):
        return False, "invalid address format"
    local, domain = a.rsplit("@", 1)
    if JUNK_DOMAIN.search(domain):
        return False, "placeholder or tracking domain"
    if JUNK_LOCAL.match(local) or HASHY.match(local):
        return False, "placeholder or machine-made name"
    if re.search(r"\.(png|jpe?g|gif|svg|webp|css|js|pdf)$", domain, re.I):
        return False, "file name, not an address"
    if dns_check and not _has_mail_server(domain):
        return False, "domain has no mail server"
    return True, ""


RCPT = [re.compile(p, re.I) for p in (
    r"Final-Recipient:\s*rfc822;\s*<?([^\s<>;]+@[^\s<>;]+)", r"Original-Recipient:\s*rfc822;\s*<?([^\s<>;]+@[^\s<>;]+)",
    r"wasn.t delivered to\s+<?([^\s<>]+@[^\s<>]+)", r"couldn.t be delivered to\s+<?([^\s<>]+@[^\s<>]+)",
    r"following recipient[s]? failed permanently:\s*<?([^\s<>]+@[^\s<>]+)", r"to the following recipients?:\s*<?([^\s<>]+@[^\s<>]+)")]
PERMANENT = re.compile(r"address not found|5\.1\.1|5\.1\.2|user unknown|no such user|does not exist|unknown user|invalid mailbox|recipient (?:address )?rejected|domain .{0,40}not found|nxdomain|dns error|couldn.t find the domain", re.I)


def _text(msg):
    parts = []
    for p in msg.walk():
        if p.get_content_maintype() in ("text", "message"):
            try: parts.append((p.get_payload(decode=True) or b"").decode("utf-8", "ignore"))
            except Exception: pass
    return "\n".join(parts)


def failed_recipient(raw_bytes_or_msg):
    """(address, permanent) for one bounce message: the recipient that failed (never our own mailbox or random addresses in the text), and whether it is a permanent failure."""
    msg = raw_bytes_or_msg if isinstance(raw_bytes_or_msg, Message) else email.message_from_bytes(raw_bytes_or_msg)
    body = _text(msg)
    for rx in RCPT:
        f = rx.search(body)
        if f:
            return f.group(1).strip(".,;>)").lower(), bool(PERMANENT.search(body))
    return "", False
