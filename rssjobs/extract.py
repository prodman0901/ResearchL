"""Entity extractor: role, company, location, experience from a feed entry (patterns, no model)."""
import re
from roles import ROLE_RE

CITY = re.compile(r"\b(india|bengaluru|bangalore|mumbai|delhi(?: ncr)?|gurgaon|gurugram|noida|hyderabad|pune|chennai|kolkata|ahmedabad|jaipur|kochi|remote|hybrid|anywhere|worldwide)\b", re.I)
EXP = re.compile(r"(\d{1,2})\s*(?:[-–to]+\s*(\d{1,2}))?\s*\+?\s*(?:years?|yrs?)(?:\s+of)?\s*(?:experience|exp)?", re.I)
ROLE_PHRASE = re.compile(r"((?:senior|sr\.?|staff|lead|principal|group|associate|technical|ai|growth|platform|payments?|data)?\s*(?:product (?:manager|owner|lead)|pm-?2|\bpm\b)[^|–—\-:,(]{0,40})", re.I)
COMPANY_PATTERNS = [
    re.compile(r"^([A-Z][\w&.' ]{1,40}?)\s+is hiring", re.I),
    re.compile(r"\bhiring\b.{0,60}?\bat\s+([A-Z][\w&.'\-]*(?: [A-Z&][\w&.'\-]*){0,3})"),
    re.compile(r"\b(?:product (?:manager|owner)|pm)\b[^|]{0,40}?\bat\s+([A-Z][\w&.'\-]*(?: [A-Z&][\w&.'\-]*){0,3})", re.I),
    re.compile(r"@\s?([A-Z][\w&.'\-]*(?: [A-Z][\w&.'\-]*){0,2})"),
]


def extract(item):
    title, text = item["title"], item["text"]
    both = f"{title}. {text[:500]}"
    role = (ROLE_PHRASE.search(title) or ROLE_PHRASE.search(text[:300]))
    role = re.sub(r"\s+", " ", role.group(1)).strip(" -–|,") if role else title[:90]
    company = ""
    m = re.match(r"^([^:|]{2,40}):\s+(.+)$", title)                       # "Company: Role" (We Work Remotely style)
    if m and ROLE_RE.search(m.group(2)):
        company, role = m.group(1).strip(), m.group(2).strip()
    if not company:
        parts = [x.strip() for x in re.split(r"\s[-–|•·]\s", title) if x.strip()]
        for x in parts[1:]:                                                    # "Role - Company - LinkedIn"
            if not re.search(r"linkedin|naukri|indeed|glassdoor|instahyre|jobs?$|careers?$|hiring", x, re.I) and 2 <= len(x) <= 40 and not ROLE_RE.search(x):
                company = x; break
    if not company:
        for p in COMPANY_PATTERNS:
            m = p.search(title) or p.search(text[:400])
            if m: company = m.group(1).strip(" .,-"); break
    loc = CITY.findall(both)
    exp = EXP.search(both)
    return {"role": role[:120], "company": company[:60], "location": ", ".join(dict.fromkeys(x.title() for x in loc))[:60],
            "exp": f"{exp.group(0).strip()}" if exp and int(exp.group(1)) < 40 else ""}
