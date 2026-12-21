"""One definition of 'a role worth applying to', shared by tracker.py and mailer.py.
Product roles plus the adjacent ones: investment,
business/growth. Consultant and founder's/CEO/MD-office roles are deliberately not searched for. Pharma is excluded separately (mailer.PHARMA / tracker.NOISE_RE)."""
import re

# Too junior: never applied to (checked on the post headline).
JUNIOR_RE = re.compile(r"\bintern(ship)?s?\b|\btrainee\b|\bfreshers?\b|associate (?:\w+ ){0,2}product|assistant (?:\w+ ){0,2}product|\bAPM\b", re.I)

# Pharma / life-sciences roles: the only domain skipped outright.
PHARMA_RE = re.compile(r"pharma|therapy area|cardio-?diabet|gynecolog|\bderma\b|b\.?pharm|life ?sciences|biotech|clinical", re.I)

ROLE_RE = re.compile(
    r"product manage|product\W+(?:\w+\W+){0,3}manager|product owner|\bPM-?(?:2|II)\b|\bGPM\b"
    r"|product (lead|head|strateg|ops|operations)"
    r"|corporate development|\bcorp ?dev\b"
    r"|digital transformation|digital (head|lead|manager|product)|transformation (lead|head|manager)"
    r"|\bAI\b.{0,25}\b(lead|head|manager|transformation|product|program|specialist)"
    r"|(lead|head|manager|program)\b.{0,25}\bAI\b|\bGen ?AI\b.{0,25}\b(lead|manager|product)"
    r"|\bBizOps\b|business operations"
    r"|growth (manager|lead|head)|head of growth"
    r"|invest(ment|or relations)|venture|\bM&A\b|mergers (and|&) acquisitions|corporate development|private equity|\bVC\b|equity research|program(me)? manager"
    r"|general manager|\bGM\b|\bAVP\b|operations manager|category manager"
    r"|strategy (manager|lead|head|director)|business (strategy|head|lead|manager)|\bfractional\b|\binterim (head|cpo|product)"
    r"|(freelance|part[- ]?time|contract|contractor|independent)\W+(\w+\W+){0,3}(product|strategy|business)", re.I)


def role_type(head):
    h = head
    if re.search(r"freelance|part[- ]?time|contractor|\bcontract\b|fractional|interim", h, re.I) and re.search(r"product|strategy|business|\bCPO\b", h, re.I): return "Freelance/Contract"
    if re.search(r"invest(ment|or relations)|venture|\bM&A\b|corporate development|private equity|\bVC\b|equity research", h, re.I): return "Investment"
    if re.search(r"digital transformation|transformation (lead|head|manager)|digital (head|lead|manager|strategy)", h, re.I): return "Digital Transformation"
    if re.search(r"\bAI\b|\bGen ?AI\b", h) and not re.search(r"product manage", h, re.I): return "AI"
    if re.search(r"corporate development|corp ?dev|bizops|business (head|lead|operations)", h, re.I): return "Business Ops"
    if re.search(r"senior|\bsr\.?\b|lead|\bPM-?(?:2|II)\b|principal|group product|\bGPM\b|\bAVP\b", h, re.I) \
            and re.search(r"product", h, re.I): return "Senior/Lead PM"
    if re.search(r"product manage|product\W+(?:\w+\W+){0,3}manager|product owner", h, re.I): return "PM"
    return "Other"


# Engineering / technical-IC roles: never applied to. Checked on the title zone (first 150 chars) so a PM post
# that merely says "work with engineers" is fine; a headline that names a PM role overrides it.
ENG_RE = re.compile(r"engineer|developer|\bSDE\b|programmer|dev ?ops|\bSRE\b|\bQA\b|\btester\b|architect"
                    r"|data scientist|ml scientist|research scientist|full[- ]?stack|back-?end|front-?end", re.I)
PRODUCT_TITLE_RE = re.compile(r"product manage|product owner|\bPM-?(?:2|II)\b|product (lead|head)", re.I)


# Sales-type roles: never applied to (title zone only, a PM headline overrides).
SALES_RE = re.compile(r"\bsales\b|\bselling\b|account (executive|manager|director|owner)|business development|\bBD\b"
                      r"|\bBDM\b|\bBDR\b|\bSDR\b|relationship manager|channel (partner|sales|head|manager)|territory"
                      r"|inside sales|field sales|tele-?sales|enterprise sales|\bpre-?sales\b|customer success|\bpartnerships?\b|\balliances?\b", re.I)
ANALYST_RE = re.compile(r"\banalysts?\b", re.I)
# Investment-side analyst/associate titles are wanted (venture, PE, M&A, equity research ...).
INVEST_TITLE_RE = re.compile(r"invest|venture|private equity|\bVC\b|\bM&A\b|equity research|corporate development|portfolio|credit|mergers", re.I)


# Roles never searched for: consultants, and founder's / CEO / MD office (chief of staff) roles. A PM headline overrides.
NOT_WANTED_RE = re.compile(r"consultan|consulting|founder.?s?.{0,3}office|\bfounders?.? ?office|\bCEO.?s? office|\bMD.?s? office"
                           r"|managing director.?s? office|office of the (MD|CEO|CTO|founder|managing director)|chief of staff", re.I)


PLAIN_PM_RE = re.compile(r"(?<!associate )(?<!assistant )(?<!junior )(?<!sr\. )\bproduct manager\b", re.I)


def _junior(head):
    """Junior roles in the headline. A post that opens BOTH a plain 'Product Manager' role and an 'Associate Product Manager' one
    (e.g. 'Product Manager & Associate Product Manager') is a real PM opening, so only the associate mention does not exclude it."""
    hits = [m.group(0).lower() for m in JUNIOR_RE.finditer(head)]
    if not hits:
        return False
    if all(h.startswith(("associate product", "assistant product")) for h in hits) and PLAIN_PM_RE.search(head):
        return False
    return True


def excluded(text):
    """True for junior roles (intern/APM/trainee), engineering, sales, analyst, consultant and founder's-office roles."""
    if _junior(text[:300]):
        return True
    t = text[:150]
    if NOT_WANTED_RE.search(t) and not PRODUCT_TITLE_RE.search(t):
        return True
    if ANALYST_RE.search(t) and not INVEST_TITLE_RE.search(t) and not PRODUCT_TITLE_RE.search(t):
        return True
    return bool((ENG_RE.search(t) or SALES_RE.search(t)) and not PRODUCT_TITLE_RE.search(t))


# Companies never applied to: your own current/past employers. Add more with the EXCLUDE_COMPANIES env var
# (a regex, e.g. "acme|globex").
import os
_extra = os.getenv("EXCLUDE_COMPANIES", "").strip()
# ...and astrology / astro startups (Lokal's own space): astro*, horoscope, kundli, jyotish, tarot, numerology, vastu.
BLOCKED_RE = re.compile(r"\blokal\b|getlokalapp|\bspyne\b|spyne\.ai|\bmelooha\b"
                        r"|\bastro(?!nom)\w*|horoscope|kundli|jyotish|\btarot\b|numerolog|\bvastu\b" + (f"|{_extra}" if _extra else ""), re.I)


def blocked_company(*parts):
    """True if any given text (company name, author, email address, URL, post headline) names a blocked company."""
    return any(BLOCKED_RE.search(str(p or "")) for p in parts)


# Experience the posting asks for: the LOWEST number of years it names ("5+ years", "5-8 years", "minimum of 7 years", "at least 6 yrs").
_YRS = re.compile(r"(?:minimum(?: of)?|at least|min\.?|over|more than|upwards of)?\s*(\d{1,2})\s*\+?\s*(?:(?:-|\u2013|to)\s*(\d{1,2})\s*\+?\s*)?(?:years?|yrs?)\b(?:\s+of)?(?:\s+(?:relevant|total|overall|professional|hands-on|work|industry|product|prior|proven|related|progressive))*\s*(?:experience|exp\b|in\b|as\b|working|managing|building|of)?", re.I)


_YR2 = re.compile(r"(\d{1,2})\s*\+?\s*(?:(?:-|\u2013|to)\s*\d{1,2}\s*\+?\s*)?(?:years?|yrs?)\b", re.I)
_CTX_OK = re.compile(r"experience|exp\b|background|track record|proven|working|managing|building|leading|in (product|a |the )|as an? |role|relevant|prior|hands-on|industry|product manager|\\bpm\\b|manager", re.I)
_CTX_NO = re.compile(r"years? old|founded|established|in business|decades?|anniversary|since \d{4}|\bfor (over |more than )?\d+ years (we|our|now)", re.I)


def year_mentions(text):
    """Lower bound of every years-of-experience mention ('3-6 years' -> 3, '5+ years' -> 5, '5-8 years' -> 5)."""
    out, t = [], text or ""
    for m in _YR2.finditer(t):
        a = int(m.group(1))
        ctx = t[max(0, m.start() - 70): m.end() + 70]
        if 0 < a <= 30 and _CTX_OK.search(ctx) and not _CTX_NO.search(ctx):
            out.append(a)
    return out


def too_senior(text, limit=int(__import__("os").getenv("MAX_MIN_YEARS") or "7")):
    """True when ANY mention asks for at least `limit` years (default 7) as its minimum. 5+ and 3-6 years are fine; 7+ is too senior."""
    return any(a >= limit for a in year_mentions(text))


# Seniority the applicant is targeting: Product Manager (PM-2) and Senior Product Manager. Above that (director, VP, head, principal, staff, group...)
# and below that (associate, APM, intern, trainee) are not applied to.
ABOVE_RE = re.compile(r"\b(director|vp|vice[- ]president|avp|svp|evp|head of|head,|head -|product head|chief|cpo|principal|staff|distinguished|fellow|group product|group pm|gpm|general manager|president|lead product|product lead|lead pm|pm lead|product management lead|lead,? product)\b", re.I)
BELOW_RE = re.compile(r"\b(associate (?:\w+ ){0,2}product|assistant (?:\w+ ){0,2}product|associate pm|apm|intern(ship)?s?|trainee|freshers?|junior|jr\.? product)\b", re.I)


def wrong_level(title):
    """True for titles clearly above or below Product Manager / Senior Product Manager."""
    t = title or ""
    return bool(ABOVE_RE.search(t) or BELOW_RE.search(t))


# ---- strict Product Manager title: used before ANY post / job is added or emailed ------------------------------------------------------
PM_TITLE_RE = re.compile(r"\bproduct (?:manager|management|mgr|owner)s?\b|\bPM[- ]?(?:II|2|III|3)\b|\b(?:sr|senior|technical|ai|principal|staff)\.? ?PM\b|\bproduct lead\b", re.I)
NOT_PM_RE = re.compile(r"analyst|analytics|data scien|designer|marketing|\bgrowth manager\b|engineer|developer|operations|sales|support|recruit|executive|\bintern|associate|consultant|program(?:me)? manager|project manager|business manager|account manager|content|\bhr\b|talent", re.I)


def strict_pm_title(title):
    """True only for a real Product Manager title (Senior / Technical / AI / PM-II ...). 'Product Analyst', 'Growth Manager', 'Product Designer' are not; a Product Owner is.
    A title such as 'Product Manager / Power BI Expert' counts by its first part."""
    t = re.split(r"\s*[/|]\s*", (title or "").strip())[0] if title else ""
    t = re.sub(r"^[^A-Za-z]+", "", t)
    return bool(PM_TITLE_RE.search(t)) and not (NOT_PM_RE.search(t) and not re.search(r"product manager|product management|product owner", t, re.I)) and not wrong_level(t)
