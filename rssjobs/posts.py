"""LinkedIn hiring-post intelligence (rule-based, no model). One POST record per post, any number of JOB records per post.
Stage 1 detects hiring INTENT (not a fixed phrase list); stage 2 extracts jobs, application routes, hashtags, author vs company.
A post is never discarded because a field could not be extracted: it is stored with the gaps marked and can be re-parsed later."""
import hashlib, re, unicodedata
from urllib.parse import urlparse

# ---- stage 1: hiring intent -------------------------------------------------------------------------------------------
STRONG = [r"\b(we(?:'re|\u2019re| are)|i(?:'m|\u2019m| am)|is|are)\s+(?:now\s+|actively\s+|urgently\s+)?hiring\b", r"\bhiring\s*(?:[:!|\-\u2013]|for\b|a\b|an\b)", r"\bnow hiring\b",
          r"\bjob opening|\bopen positions?\b|\bvacanc(?:y|ies)\b|\bopenings?\b", r"\burgent(?:ly)? (?:requirement|required|hiring|looking)",
          r"\b(?:expand|expanding|grow|growing|build|building|scale|scaling)\s+(?:out\s+)?(?:our|my|the)\s+(?:\w+\s+){0,2}team\b",
          r"\blooking (?:for|to hire)\b[^.]{0,120}\b(?:join|hire|onboard)\b", r"\bjoin (?:our|my|the|us)\b[^.]{0,40}\b(?:team|us)\b",
          r"\bwe need (?:a|an)\b", r"\b(?:manager|engineer|designer|analyst|developer|lead|owner|intern|executive)s?\s+(?:wanted|required|needed)\b", r"\bbring onboard\b", r"\bopportunit(?:y|ies) (?:at|with|for)\b"]
SOFT = [r"\bapply (?:here|now|at|via|through|on)\b", r"\b(?:share|send|drop|email|mail)\s+(?:your\s+)?(?:updated\s+)?(?:cv|resume|r\u00e9sum\u00e9)\b",
        r"\binternal referral\b|\brefer(?:ral)?s?\b", r"\bdm me\b|\bdm for\b|\bmessage me\b", r"\bexperience\s*:\s*\d", r"\bnotice period\b|\bimmediate joiners?\b",
        r"\bjob description\b|\bjd\b|\bresponsibilities\b|\brequirements\b"]
TAGS_HIRING = {"hiring", "wearehiring", "nowhiring", "jobopening", "jobs", "jobalert", "vacancy", "openings", "careers", "recruitment", "urgenthiring", "hiringalert", "productjobs"}
SEEKER = re.compile(r"open to work|looking for (?:a )?(?:new )?(?:job|role|opportunit)|seeking (?:a )?(?:job|employment|new)|available for hire|hire me|my resume", re.I)
STRONG_RE = [re.compile(p, re.I) for p in STRONG]
SOFT_RE = [re.compile(p, re.I) for p in SOFT]

HASHTAG = re.compile(r"#([A-Za-z][A-Za-z0-9_]{1,40})")
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
URL = re.compile(r"https?://[^\s<>\"')\]]+", re.I)
PHONE = re.compile(r"(?<!\d)(?:\+?91[\s\-]?)?[6-9]\d{9}(?!\d)")
EXP = re.compile(r"(\d{1,2})\s*(?:[\-\u2013to]+\s*(\d{1,2}))?\s*\+?\s*(?:years?|yrs?|yoe)\b", re.I)
CITY = re.compile(r"\b(india|bengaluru|bangalore|mumbai|delhi(?: ncr)?|gurgaon|gurugram|noida|hyderabad|pune|chennai|kolkata|ahmedabad|jaipur|kochi|indore|chandigarh|remote|hybrid|work from (?:office|home)|wfo|wfh)\b", re.I)
SKILLS = ["sql", "python", "figma", "agile", "scrum", "roadmap", "analytics", "a/b test", "experimentation", "fintech", "payments", "lending", "kyc", "ai", "ml", "llm", "genai",
          "saas", "b2b", "b2c", "growth", "monetisation", "monetization", "data-driven", "stakeholder", "0-to-1", "gtm", "api", "mobile", "gaming", "ecommerce", "banking"]
ROLE_TITLE = re.compile(r"\b((?:(?:Senior|Sr\.?|Lead|Principal|Staff|Associate|Assistant|Junior|Jr\.?|Technical|Group|AI|Growth|Platform|Data|Product|Software|Backend|Frontend|Full[- ]?Stack|Mobile|Business|Marketing|Sales|Customer|Engineering|UI/UX|UX|SAP)\s+){0,3}"
                        r"(?:Product Managers?|Product Owners?|Product Designers?|Product Strategy (?:leader|lead|head)|Product Analysts?|Software Engineers?|Engineers?|Designers?|Analysts?|Developers?|Marketers?|Scientists?|Architects?|Managers?|Directors?|Specialists?|Consultants?|"
                        r"PM-?(?:2|II|III|I)|SDE-?(?:I{1,3}|\d)|Heads? of [A-Z]\w+|Chief of Staff|Interns?))\b")
GENERIC_NOT_ROLE = re.compile(r"^(?:hiring|recruiting|general|project|account|relationship|hr|branch)\s+manager$|^managers?$|^engineers?$", re.I)
APPLY_CTX = re.compile(r"(apply|application|register|form|careers?|jd|job (?:link|description)|link)[^.\n]{0,40}$", re.I)


def clean(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s or "")).strip()


def post_id(url):
    m = re.search(r"(?:activity|share|ugcPost)[-:](\d{16,20})", url or "")
    return m.group(1) if m else hashlib.sha1((url or "").encode()).hexdigest()[:16]


def fingerprint(text):
    return hashlib.sha1(re.sub(r"[^a-z0-9]", "", clean(text).lower())[:400].encode()).hexdigest()[:16]


def hashtags(text):
    tags = [t.lower() for t in HASHTAG.findall(text)]
    return list(dict.fromkeys(tags))


def hashtag_info(tags):
    """Discovery signals carried by hashtags: hiring intent, function, location and company candidates."""
    info = {"hiring": any(t in TAGS_HIRING for t in tags), "function": [], "location": [], "other": []}
    for t in tags:
        if t in TAGS_HIRING: continue
        if re.search(r"product|pm$|engineer|design|marketing|sales|analyst|data", t): info["function"].append(t)
        elif re.search(r"jobs?$", t) and CITY.search(t): info["location"].append(t)
        elif CITY.search(t): info["location"].append(t)
        else: info["other"].append(t)
    return info


def intent(text, tags=()):
    """Stage 1: score hiring intent. Returns (is_hiring, score, reasons)."""
    t = clean(text)
    reasons, score = [], 0
    for r in STRONG_RE:
        if r.search(t):
            reasons.append(r.pattern[:30]); score += 2
            if score >= 4: break
    for r in SOFT_RE:
        if r.search(t): reasons.append(r.pattern[:30]); score += 1
    if any(x in TAGS_HIRING for x in tags): score += 1; reasons.append("#hiring tag")
    if SEEKER.search(t[:400]): return False, 0, ["job seeker"]
    return score >= 2, score, reasons


# ---- stage 2: extraction ----------------------------------------------------------------------------------------------
def applications(text):
    t = clean(text)
    emails = [e for e in dict.fromkeys(EMAIL.findall(t)) if not re.search(r"noreply|no-reply|support@|privacy@", e, re.I)]
    apply_urls, other_urls = [], []
    for m in URL.finditer(t):
        u = m.group(0).rstrip(".,;)")
        host = urlparse(u).netloc.lower()
        before = t[max(0, m.start() - 70):m.start()]
        if "linkedin.com" in host and "/posts/" in u: other_urls.append(u); continue
        (apply_urls if APPLY_CTX.search(before) else other_urls).append(u)       # lnkd.in is only an apply link when the words before it say so
    low = t.lower()
    method = "email" if emails else "link" if apply_urls else "referral" if re.search(r"referral", low) else "dm" if re.search(r"\bdm\b|message me", low) else "phone" if PHONE.search(t) else "none"
    m = re.search(r"([^.!?]*\b(?:apply|share your|send your|dm me|dm for|interested candidates|referral)[^.!?]*[.!?]?)", t, re.I)
    return {"application_url": apply_urls[0] if apply_urls else "", "apply_urls": apply_urls, "other_urls": other_urls, "application_email": ", ".join(emails[:3]),
            "phones": ", ".join(dict.fromkeys(PHONE.findall(t)))[:60], "application_method": method, "application_instructions": clean(m.group(1))[:200] if m else ""}


def jobs(text, company=""):
    """Every distinct role named in the post (a post can open several), each with the experience and place stated next to it."""
    t = clean(text)
    out, seen = [], set()
    for m in ROLE_TITLE.finditer(t):
        title = m.group(1).strip()
        if GENERIC_NOT_ROLE.match(title) or len(title) < 5: continue
        key = re.sub(r"[^a-z0-9]", "", title.lower().rstrip("s"))
        if key in seen: continue
        seen.add(key)
        near = t[m.end():m.end() + 90]
        ex = EXP.search(near)
        place = CITY.findall(t[max(0, m.start() - 40):m.end() + 90])
        out.append({"role": title, "experience": ex.group(0) if ex else "", "location": ", ".join(dict.fromkeys(p.title() for p in place))[:50], "company": company, "_pos": m.start()})
    return out[:12]


def per_job_links(text, js, app):
    """Each job gets the apply link written just before it (WorkIndia style), else the post's first apply link."""
    t = clean(text)
    spots = [(m.start(), m.group(0).rstrip(".,;)")) for m in URL.finditer(t) if m.group(0).rstrip(".,;)") in app["apply_urls"]]
    for j in js:
        before = [u for p, u in spots if p < j.get("_pos", 0) and j.get("_pos", 0) - p < 220]
        j["application_url"] = before[-1] if before else app["application_url"]


def roundup_jobs(text, role):
    """'Company: X ... Apply here <url>' blocks: one job per company."""
    t = clean(text); out = []
    for blk in re.split(r"(?=Company\s*:)", t)[1:]:
        c = re.match(r"Company\s*:\s*([^:$]{2,40}?)(?=\s+(?:Salary|Apply|Location|Role)|$)", blk)
        u = URL.search(blk)
        out.append({"role": role, "company": c.group(1).strip() if c else "", "experience": "", "location": "", "application_url": u.group(0).rstrip(".,;)") if u else "", "_pos": 0})
    return out


def author_type(text, title="", author="", company=""):
    low = clean(f"{title} {text}").lower()
    if re.search(r"recruit|talent acquisition|staffing|placement|hr\b|on behalf of (?:our|my) client|consultanc", low): return "recruiter"
    if re.search(r"\bi(?:'m|\u2019m| am) hiring|my team|join my|i'm looking for", low): return "hiring_manager"
    if re.search(r"co-?founder|\bfounder\b|\bceo\b", low[:500]): return "founder"
    if author and company and re.sub(r"\W", "", author.lower()) == re.sub(r"\W", "", company.lower()): return "company_page"
    if re.search(r"our team|we(?:'re|\u2019re| are) hiring|join us", low): return "employee"
    return "unknown"


def post_type(text, njobs, atype, tags):
    low = clean(text).lower()
    if re.search(r"\bintern(ship)?s?\b", low[:300]): return "internship_hiring"
    if len(re.findall(r"company\s*:", low)) >= 2 or len(set(URL.findall(low))) >= 4 and njobs >= 3: return "job_roundup"
    if atype == "recruiter" or "placement" in low: return "recruitment_agency"
    if re.search(r"referral|\bdm me\b|\bdm for\b", low): return "employee_referral"
    if njobs >= 2: return "multi_role_hiring"
    return "direct_hiring"


CO_PATTERNS = [re.compile(r"\b([A-Z][A-Za-z0-9&.\-]{2,24}(?: [A-Z][A-Za-z0-9&.\-]{2,24}){0,2}) (?:is|are) (?:now )?(?:hiring|looking|expanding|seeking|growing|building)\b"),
               re.compile(r"\bhiring\b[^.!?|]{0,70}?\b(?:at|for|@)\s+([A-Z][A-Za-z0-9&.\-]{2,24}(?: [A-Z][A-Za-z0-9&.\-]{2,24}){0,2})"),
               re.compile(r"\b(?:join|joining)\s+([A-Z][A-Za-z0-9&.\-]{2,24}(?: [A-Z][A-Za-z0-9&.\-]{2,24}){0,1})\b"),
               re.compile(r"\b(?:at|@)\s+([A-Z][A-Za-z0-9&.\-]{2,24}(?: [A-Z][A-Za-z0-9&.\-]{2,24}){0,2})")]
NOT_COMPANY = re.compile(r"^(we|our|the|this|team|product|hiring|linkedin|india|bangalore|mumbai|hyderabad|delhi|apply|join|looking|remote|immediate|experience|location|senior|share)$", re.I)


def company_guess(text, title="", tags=(), author=""):
    """The HIRING organisation, kept apart from the author: patterns in the body, then a hashtag that appears as a capitalised word. Never the author's own name."""
    t = clean(text)
    toks = {w.lower() for w in re.findall(r"[A-Za-z]{3,}", author or "")}
    def ok(c):
        c = re.sub(r"^(?:(?:Product|Managers?|Management|Senior|Hiring|Looking|Role|Roles|For|At|An?)\s+)+", "", c.strip(" .,-"))
        if not c: return False
        return c and not NOT_COMPANY.match(c) and "posted" not in c.lower() and not (toks and {w.lower() for w in re.findall(r"[A-Za-z]{3,}", c)} <= toks)
    for p in CO_PATTERNS:
        for m in p.finditer(t):
            if ok(m.group(1)): return re.sub(r"^(?:(?:Product|Managers?|Management|Senior|Hiring|Looking|Role|Roles|For|At|An?)\s+)+", "", m.group(1).strip(" .,-")), []
    for tg in tags:
        if len(tg) > 3 and tg not in TAGS_HIRING and not re.search(r"product|manager|jobs?$|hiring|engineer|design|india|bangalore|bengaluru|mumbai|hyderabad|delhi|gurgaon|pune|noida|chennai|career|vacan|opening|fintech|gaming|banking|digital|lending|startup|analytics|ai$|ml$|tech|\d", tg):
            m = re.search(r"\b(%s)\b" % re.escape(tg), t, re.I)
            if m and ok(m.group(1)): return m.group(1), []
    return "", []


def parse(url, text, title="", author="", author_profile="", source="", query=""):
    """Full pipeline for one post. Always returns a post record; 'is_hiring' says whether stage 1 passed."""
    text = clean(text); title = clean(title)
    tags = hashtags(text + " " + title)
    ok, score, why = intent(text, tags)
    comp, mention = company_guess(text, title, tags, author)
    js = jobs(text, comp)
    if ok and not any(relevant(j) for j in js) and re.search(r"product (?:management|manager|professional|team|role|leader)", text[:400], re.I) and not re.search(r"designer|engineer", text[:120], re.I):
        js.append({"role": "Product Manager (exact title not stated)", "experience": "", "location": ", ".join(dict.fromkeys(p.title() for p in CITY.findall(text[:600])))[:50], "company": comp, "_pos": 0})   # a PM opening whose exact title is not stated
    app = applications(text)
    for j in js:
        j.update(application_url=app["application_url"], application_email=app["application_email"], application_method=app["application_method"],
                 application_instructions=app["application_instructions"])
        low = text.lower()
        j["skills"] = ", ".join(s for s in SKILLS if re.search(r"(?<![a-z])%s(?![a-z])" % re.escape(s), low))[:120]
        j["employment_type"] = "internship" if re.search(r"intern", j["role"], re.I) else "full-time" if re.search(r"full[- ]?time", low) else "contract" if re.search(r"contract|freelance", low) else ""
    atype = author_type(text, title, author, comp)
    ptype = post_type(text, len(js), atype, tags)
    if ptype == "job_roundup" and js:
        js = roundup_jobs(text, js[0]["role"]) or js
        for j in js:
            j.update(application_email="", application_method="link" if j.get("application_url") else "none", application_instructions="", skills="", employment_type="")
    else:
        per_job_links(text, js, app)
    for j in js:
        j.pop("_pos", None)
    return {"post_id": post_id(url), "url": url, "text": text, "title": title, "author": author, "author_profile": author_profile, "author_type": atype,
            "company": comp, "company_mentioned": ", ".join(mention), "hashtags": ", ".join(tags), "hashtag_info": hashtag_info(tags),
            "is_hiring": ok, "hiring_score": score, "intent_reasons": why, "post_type": ptype, "jobs": js, "application": app,
            "fingerprint": fingerprint(text), "source": source, "query": query}


def relevant(job):
    """A job the user wants to act on: a Product Manager / Senior PM-level role (not junior, not above, not program/marketing/design)."""
    from roles import ROLE_RE, excluded, wrong_level
    from rssjobs.classify import NONPM
    r = job.get("role", "")
    return bool(ROLE_RE.search(r)) and not excluded(r) and not wrong_level(r) and not NONPM.search(r)
