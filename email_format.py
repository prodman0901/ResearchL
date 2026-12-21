"""How does a company write its email addresses? (first.last@, first@, flast@ ...)  Sources, in order:
  1. real addresses of the same domain we already hold (careers pages, posts, Apollo book),
  2. public snippets of the email-format pages that search engines index (RocketReach, Hunter, ContactOut, Lusha, Skrapp, LeadIQ, Clearbit ...) through the keyless browser search,
  3. for the domain itself when it is unknown: the company's website from the App Store listing (iTunes lookup) and its Play Store page.
Results are remembered in tab 'email_formats' so a company is searched once."""
import collections, json, re, requests

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
# (regex over the snippet text, pattern); {first}/first/firstname words as the public pages write them
FORMATS = [
    (r"\{?first(?:name)?\}?[._-]\{?last(?:name)?\}?@|first\.last|firstname\.lastname", "first.last"),
    (r"\{?first(?:name)?\}?_\{?last(?:name)?\}?@|first_last", "first_last"),
    (r"\{first(?:name)?\}\{last(?:name)?\}@|\bfirstlast@|\bfirstnamelastname@", "firstlast"),
    (r"\{f\}\{?last(?:name)?\}?@|\bflast@|first initial.{0,15}last name", "flast"),
    (r"\{first(?:name)?\}@|\bfirst@|first name only|\bfirstname@", "first"),
]
EXAMPLE_RE = re.compile(r"\b([a-z][a-z]+)([._]?)([a-z]*)@(%s)\b", re.I)


def from_text(text, domain):
    """Pattern named or shown in a public snippet about this domain, or None."""
    t = (text or "").replace("\u200b", " ")
    low = t.lower()
    if domain.lower() not in low and domain.split(".")[0].lower() not in low:
        return None
    m = re.search(r"(?:most common|most popular|email (?:address )?format|format is|pattern is|follow)[^.]{0,80}?(\{?first\}?[._-]?\{?last\}?|first\.last|first_last|firstlast|\{?f\}?\{?last\}?|flast|\{?first\}?)@", low)
    if m:
        seg = m.group(1)
        for rx, pat in FORMATS:
            if re.search(rx, seg + "@"):
                return pat
        if seg.strip("{}") == "first": return "first"
    for e in EXAMPLE_RE.finditer(t.replace("{", "").replace("}", "")):
        pass
    for rx, pat in FORMATS:                                                        # a named format anywhere in the snippet
        if re.search(rx, low) and re.search(re.escape(domain.lower()), low):
            return pat
    ex = re.findall(r"\b([a-z]{2,})\.([a-z]{2,})@" + re.escape(domain.lower()), low)
    return "first.last" if ex and ex[0][0] not in ("first", "info", "no") else None


def from_evidence(domain, emails, generic):
    c = collections.Counter()
    for e in emails:
        local, _, d = e.lower().partition("@")
        if d != domain or local in generic or re.sub(r"[^a-z]", "", local) in generic:
            continue
        if re.fullmatch(r"[a-z]{2,}\.[a-z]{2,}", local): c["first.last"] += 1
        elif re.fullmatch(r"[a-z]{2,}_[a-z]{2,}", local): c["first_last"] += 1
        elif re.fullmatch(r"[a-z]{3,}", local): c["first"] += 1
    return c.most_common(1)[0][0] if c else None


def build(person, domain, pattern):
    ws = [w for w in (re.sub(r"[^a-z]", "", x.lower()) for x in person.split()) if w]
    if len(ws) < 2 or not pattern or not domain:
        return ""
    f, l = ws[0], ws[-1]
    local = {"first.last": f"{f}.{l}", "first": f, "flast": f[0] + l, "first_last": f"{f}_{l}", "firstlast": f + l}.get(pattern, "")
    return f"{local}@{domain}" if local else ""


def itunes_domain(company):
    """Company website domain from its App Store listing (seller URL), '' if it has no app."""
    try:
        d = requests.get("https://itunes.apple.com/search", params={"term": company, "entity": "software", "country": "in", "limit": 5}, headers=UA, timeout=15).json()
        w = company.lower().split()[0]
        for r in d.get("results", []):
            if w in (r.get("sellerName", "") + r.get("artistName", "")).lower():
                u = (r.get("sellerUrl") or "").lower()
                m = re.match(r"https?://(?:www\.)?([a-z0-9.-]+\.[a-z]{2,})", u)
                if m and not re.search(r"apple|google|facebook|linkedin|play\.|apps\.", m.group(1)):
                    return m.group(1), r.get("bundleId", "")
    except Exception:
        pass
    return "", ""


def play_emails(bundle):
    """Developer contact addresses published on the Play Store page of an app (evidence for the domain, usually a support@ inbox)."""
    if not bundle:
        return []
    try:
        h = requests.get("https://play.google.com/store/apps/details", params={"id": bundle, "hl": "en"}, headers=UA, timeout=15).text
        return sorted(set(e.lower() for e in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", h) if not re.search(r"google|gstatic|example", e, re.I)))[:5]
    except Exception:
        return []


def queries(company, domain):
    return [f"{domain} email format", f"{company} email format rocketreach hunter", f"\"@{domain}\" email address format"]


def discover(company, domain, known_emails, generic, searcher):
    """(pattern, source) or (None, ''). searcher(queries) -> [{'text','link'}]."""
    p = from_evidence(domain, known_emails, generic)
    if p:
        return p, "real addresses at this domain"
    for hit in searcher(queries(company, domain)):
        p = from_text(f"{hit.get('title', '')} {hit.get('text', '')}", domain)
        if p:
            return p, "public email-format page: " + re.sub(r"^https?://(?:www\.)?", "", hit.get("link", ""))[:50]
    return None, ""
