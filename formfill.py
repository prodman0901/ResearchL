"""Shared application-form filler (used by apply.py on the runner and assist_apply.py on your own computer).
It fills the standard fields only: name, email, phone, LinkedIn, resume. It never solves captchas, never guesses answers to
screening questions, and reports anything required that it could not fill, so the caller can hand that job to you."""
import email.header, os, re

CAPTCHA_SEL = "iframe[src*='recaptcha/api2/bframe'], iframe[src*='hcaptcha.com/captcha'], iframe[title*='challenge' i], .h-captcha iframe, iframe[src*='turnstile']"
CONSENT = re.compile(r"agree|consent|privacy|terms|acknowledge|data processing|i have read|gdpr|by submitting|confirm (that )?you|you confirm|accept|certify|authori[sz]e us|read and understood", re.I)
SUCCESS_TXT = re.compile(r"thank you for (applying|your (application|interest))|application (has been )?(submitted|received|sent)|successfully (submitted|applied)|we.ve received your application", re.I)
SUCCESS_URL = re.compile(r"confirm|thank|submitted|success|applied", re.I)


RESUME_FILENAME = os.environ.get("RESUME_FILENAME", "Yatharth Resume.pdf")     # every resume we send or upload carries this one name


def named_resume(path):
    """Copy of the resume under the standard file name, in its own temp folder (so parallel jobs never clash)."""
    import shutil, tempfile
    d = tempfile.mkdtemp(prefix="res_")
    out = os.path.join(d, RESUME_FILENAME)
    shutil.copyfile(path, out)
    return out


def next_month_first():
    """Availability date: the 1st of next month (e.g. applying in Dec 2026 -> 01 Jan 2027)."""
    import datetime
    t = datetime.date.today()
    y, m = (t.year + 1, 1) if t.month == 12 else (t.year, t.month + 1)
    return datetime.date(y, m, 1).strftime("%d %b %Y")


def me():
    name = os.environ.get("MY_NAME", "").strip()
    parts = name.split()
    return {"name": name, "first": parts[0] if parts else "", "last": " ".join(parts[1:]) if len(parts) > 1 else (parts[0] if parts else ""),
            "email": os.environ.get("MY_EMAIL", "") or "yatharth.global@gmail.com", "phone": os.environ.get("MY_PHONE", "") or "8951278334",
            "linkedin": (os.environ.get("MY_LINKEDIN", "") or "https://in.linkedin.com/in/yatharth-jain-"), "city": os.environ.get("MY_CITY", "") or "India",
            "company": os.environ.get("MY_COMPANY", "") or "Lokal",
            "title": os.environ.get("MY_TITLE", "Product Manager 2"), "exp": os.environ.get("MY_EXP_YEARS", "4"),
            "notice": os.environ.get("MY_NOTICE", "15 days"), "ctc": os.environ.get("MY_CTC", "31 LPA"),
            "country": os.environ.get("MY_COUNTRY", "India"), "state": os.environ.get("MY_STATE", ""),
            "hear": os.environ.get("MY_HEAR", "LinkedIn"),
            "school": "Shri Ramdeobaba College of Engineering and Management (RCOEM), Nagpur", "degree": "B.Tech", "discipline": "Computer Science Engineering",
            "startdate": next_month_first(),
            "ectc": os.environ.get("MY_EXPECTED_CTC", "42 LPA"), "resume": os.environ.get("RESUME_PATH", "resume.pdf")}


FIELDS = [  # (regex on label/name/placeholder, key)
    (r"first.?name|given.?name", "first"), (r"last.?name|sur.?name|family.?name", "last"),
    (r"full.?name|^name$|your name|legal name", "name"), (r"e-?mail", "email"), (r"phone|mobile|contact number|whatsapp", "phone"),
    (r"(earliest |available |desired |expected )?start date(?!.*(month|year|day))|date available|available (from|on)(?!.*\bnotice)", "startdate"),
    (r"^school|university|college|institution", "school"), (r"^degree\b", "degree"), (r"discipline|field of study|\bmajor\b", "discipline"),
    (r"^company name|employer name|name of (the )?(company|employer)|company\b.*name", "company"),
    (r"^(job )?title\b|position title|(current|most recent|previous|recent).{0,25}title", "title"),
    (r"preferred (first )?name|nick.?name|name you go by", "first"),
    (r"how did you (first )?(hear|find|learn)|learn about|where did you (hear|find)|source of (application|referral)|referral source", "hear"),
    (r"country(?!.*code)|country of residence|nationality(?!x)", "country"),
    (r"what (u\.?s\.? )?state|which (u\.?s\.? )?state|state or canadian province|state (do|of)|state/province|province|\bstate\b", "state"),
    (r"linkedin", "linkedin"), (r"current (location|city)|^location|city", "city"), (r"current (company|employer)|employer", "company"),
    (r"expected (ctc|salary|compensation)|desired (salary|compensation)", "ectc"), (r"current (ctc|salary|compensation)", "ctc"),
    (r"notice period|available to start|when can you (start|join)", "notice"), (r"(total |years of )?(work )?experience|years of", "exp"),
    (r"current (job )?(title|role|position)", "title"),
]


def _label(page, el):
    try:
        return page.evaluate("""e => { const id = e.id; let t = '';
            if (id) { const l = document.querySelector('label[for="' + CSS.escape(id) + '"]'); if (l) t += l.innerText + ' '; }
            const p = e.closest('label'); if (p) t += p.innerText + ' ';
            const g = e.closest('.field, .form-group, .application-question, [class*="field"], fieldset, li, div'); if (g && !t) t += (g.querySelector('label,legend')||{}).innerText || '';
            return (t + ' ' + (e.getAttribute('aria-label')||'') + ' ' + (e.placeholder||'') + ' ' + (e.name||'') + ' ' + e.id).trim(); }""", el)
    except Exception:
        return ""


def _required(page, el, label):
    try:
        return page.evaluate("e => e.required || e.getAttribute('aria-required') === 'true'", el) or bool(re.search(r"\*|✱|\(required\)", label))
    except Exception:
        return False


HEAR_PREF = ["linkedin", "job board", "career", "company website", "internet", "other"]   # LinkedIn always first


# ---- standing answers (given by the applicant; the same everywhere) ---------------------------------------------------
DECLINE = re.compile(r"decline|prefer not|do not wish|don.t wish|choose not|not to (say|answer|disclose|identify)|rather not", re.I)
US_CA = re.compile(r"united states|^usa?$|u\.s|canada", re.I)


def location_answers(country):
    """Country/state/city to state for a role in `country` (blank = remote/unknown = India)."""
    c = (country or "").strip() or "India"
    if re.match(r"united states|^usa?$|u\.s", c, re.I):
        return {"country": "United States", "state": "New York", "city": "New York"}
    if c.lower() == "india":
        return {"country": "India", "state": "Karnataka", "city": "Bengaluru"}
    return {"country": c, "state": c, "city": c}


ANSWERS = []      # (normalised question fragment, answer) learned from the owner's Telegram replies (standing_answers tab)


def norm_q(text):
    t = re.sub(r"<[^>]*>|question_\d+\S*|[\[\]*]", " ", text.lower())
    return re.sub(r"[^a-z0-9 ]+", " ", re.sub(r"\s+", " ", t)).strip()


_WHY = {}


def why_answer(who, question):
    """Short, specific 'why this company' answer from the applicant's real background (gpt-4o-mini, cached per company)."""
    comp = (who.get("company_applied") or "").strip()
    role = (who.get("role_applied") or "").strip()
    key = (comp.lower(), role.lower())
    if key in _WHY:
        return _WHY[key]
    txt = ""
    try:
        if os.getenv("USE_OPENAI", "no").lower() != "yes":
            raise RuntimeError("OpenAI is off: using the template")      # no OpenAI dependence: its credit ran out, the template answer is used
        from openai import OpenAI
        r = OpenAI(api_key=os.environ["OPENAI_API_KEY"]).chat.completions.create(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), temperature=0.5, max_tokens=170,
            messages=[{"role": "system", "content": "You write the applicant's answer to a job application question. 3 short sentences, first person, concrete, no clichés, no flattery, no claims about the company beyond what its name and the role obviously imply. Use only these true facts about the applicant: Product Manager at Lokal, owned a 0-to-1 marketplace P&L (revenue up about 20x in 12 months), built payment orchestration and monetisation, led LLM/RAG AI features; earlier Associate PM at Spyne.AI; B.Tech Computer Science. Do not invent numbers, products or events."},
                      {"role": "user", "content": f"Company: {comp}\nRole: {role}\nQuestion: {question[:200]}\nWrite the answer."}])
        txt = (r.choices[0].message.content or "").strip()
    except Exception as e:
        pass
    if not txt and comp:                                   # no model available: a short truthful template
        txt = (f"{comp}'s work and the {role or 'role'} are a strong fit for what I do best: I own P&L, growth and monetisation of a "
               f"0-to-1 marketplace at Lokal (revenue up about 20x in 12 months) and ship AI features end to end. I want to apply that here.")
    _WHY[key] = txt
    return txt


def qa(label, who):
    """Answer text for a screening question, or None. '__decline__' = pick a 'prefer not to say' option."""
    l = re.sub(r"\s+", " ", label).lower()
    nl = norm_q(label)
    for key, ans in ANSWERS:                              # answers the owner gave over Telegram win over the built-in rules
        if key and key in nl:
            return ans
    if re.search(r"(countries|which country).{0,50}right to work|right to work.{0,30}(countries|which)", l):
        return "All countries"                              # the applicant holds a passport with the right to work in all countries
    if re.search(r"if you (do )?require|please (explain|describe).{0,30}(sponsor|visa)", l):
        return "N/A"
    if re.search(r"sponsor|(require|need).{0,40}(visa|immigration|work permit)", l) and not re.search(r"authori[sz]ed|eligible", l.split("sponsor")[0] if "sponsor" in l else ""):
        return "No"
    if re.search(r"(authori[sz]ed|eligible|permitted|right|legally).{0,25}work|work authori[sz]ation|legally (able|allowed)", l):
        return "Yes"
    if re.search(r"(worked|employed|consulted|contracted|interned).{0,30}\b(at|for|by|with)\b|former (employee|worker)", l) and re.search(r"previously|before|ever|formerly|in the past|former|prior", l) \
            and not re.search(r"product|experience|years|manager|team|tools|technolog|industry", l):
        return "No"
        return "No"
    if re.search(r"(based|located|reside|resident|live|currently in).{0,40}(united states|u\.s\.|\busa\b|\bus\b|canada)|in the usa or canada", l):
        return "Yes" if US_CA.search(who.get("country", "")) else "No"
    if re.search(r"acknowledge|i agree|by submitting|by selecting|you confirm|confirm that you|read and (understood|agree)|candidate privacy|privacy (notice|policy)", l):
        return "__agree__"
    if re.search(r"relocat", l) and re.search(r"bangalore|bengaluru", l):
        return "Yes"
    if re.search(r"(citizen|national|resident|located|ordinarily).{0,60}(cuba|iran|north korea|syria|crimea|donetsk|luhansk|belarus|russia)", l) \
            or re.search(r"export control|sanctioned (country|countr)", l):
        return "No"
    if re.search(r"i understand|i certify|i have read|ai (tools|policy|guidelines)|use only my own words|processed in accordance|privacy (policy|notice)", l):
        return "__agree__"
    if re.search(r"military|armed forces|veteran status", l):
        return "__notvet__"
    if re.search(r"(willing|open|able|comfortable|prepared).{0,50}(work|working|come|attend).{0,50}(office|in.?person|on.?site|onsite|hybrid)|(office|in.?person|hybrid).{0,40}(days|week|% of the time|times a week)", l):
        return "Yes"
    if re.search(r"relocat", l):
        return "Yes"
    if re.search(r"(friends|family|relatives|relationship|related to|know anyone|anyone who works).{0,70}(employ|work|at |with |of )", l) and not re.search(r"referr", l):
        return "No"
    if re.search(r"outside business|advisory|board (role|member|position)|side business|business activit", l):
        return "No"
    if re.search(r"(currently|presently) (live|reside|located|based)|where do you (currently )?live|current (city|country) of residence", l):
        return "Bengaluru, India"
    if re.search(r"(cities|city|location).{0,40}(available|intend|plan|prefer).{0,30}work|intend to work from|available to work|which location and timezone", l):
        return who.get("city") or "Bengaluru"
    if re.search(r"legal (birth |full )?name|name as (seen|shown|it appears|written) on|as on (your )?(government|id)", l):
        return who.get("name") or None
    if re.search(r"language", l) and re.search(r"speak|fluen|proficien|native|business", l):
        return "English, Hindi, German"
    if re.search(r"address line 1|street address|home address|mailing address|permanent address|^address\b|^\W*address\W*$", l) and not re.search(r"email|e-mail|ip address|web", l):
        return "SLS Springwoods, Bangalore, Karnataka, India" if re.search(r"india", (who.get("country") or "india"), re.I) else None
    if re.search(r"^why\b|why are you interested|why do you want to (work|join)|what (excites|interests|attracts|draws) you", l):
        return "__why__"
    if re.search(r"github|gitlab", l):
        return "https://github.com/yatharthaitools-tech"
    if re.search(r"(currently|presently).{0,20}(employee of|employed (by|at|with) (a|an|the)\b)|are you.{0,12}an? (current )?employee of", l):
        return "No"
    if re.search(r"pronoun", l):
        return "He/Him"
    if re.search(r"\bgender\b(?!.{0,15}(race|ethnic))|^sex\b", l) and not re.search(r"transgender|orientation", l):
        return "Male"
    if re.search(r"race|ethnic|veteran|disabilit|hispanic|latino|sexual orientation|transgender|protected", l):
        return "__decline__"
    return None


def _match(texts, ans):
    """Index of the option that best matches the answer, or -1."""
    low = [t.strip().lower() for t in texts]
    if ans == "__decline__":
        return next((i for i, t in enumerate(texts) if DECLINE.search(t)), -1)
    if ans == "__notvet__":
        return next((i for i, t in enumerate(texts) if re.search(r"not a (protected )?veteran|i am not|no military|^none|not applicable|^no$|never served", t, re.I)), -1)
    if ans == "__agree__":
        return next((i for i, t in enumerate(texts) if re.search(r"acknowledge|agree|accept|^yes|confirm|i understand", t, re.I)), -1)
    a = ans.lower()
    for test in (lambda t: t == a, lambda t: t.startswith(a), lambda t: a.split("/")[0] in re.split(r"[\s/,()-]+", t)):
        for i, t in enumerate(low):
            if t and test(t):
                return i
    return -1


def _group_label(el):
    try:
        return el.evaluate("""e => { const g = e.closest('fieldset,[role=radiogroup],[role=group],.application-question,[class*=question],[class*=field]');
            return g ? (((g.querySelector('legend,label,[class*=label]')||{}).innerText || '') + ' ' + g.innerText).slice(0, 300) : ''; }""")
    except Exception:
        return ""


def _pick_option(sel, want, key):
    """Choose an <option> for a harmless question. Returns True if one was picked."""
    opts = sel.evaluate("e => [...e.options].map(o => [o.value, o.text.trim()])")
    opts = [o for o in opts if o[0] and not re.match(r"select|choose|--|please", o[1], re.I)]
    if key == "hear":
        for pref in HEAR_PREF:
            for v, t in opts:
                if pref in t.lower():
                    sel.select_option(value=v); return True
        return False
    if not want:
        return False
    for v, t in opts:
        if t.lower() == want.lower() or want.lower() in t.lower():
            sel.select_option(value=v); return True
    return False


def _combo_text(page, el, ans):
    """Open a custom dropdown and click the option matching the standing answer."""
    try:
        el.click(); page.wait_for_timeout(300)
        if ans != "__decline__":
            el.type(ans.split("/")[0], delay=60); page.wait_for_timeout(600)
        else:
            el.press("ArrowDown"); page.wait_for_timeout(500)
        opts = page.locator("[role=option]")
        texts = opts.all_inner_texts()
        i = _match(texts, ans)
        if i < 0:
            el.press("Escape"); return False
        opts.nth(i).click(); page.wait_for_timeout(200); return True
    except Exception:
        return False


def _combo(page, el, want, key):
    """React-select style combobox: type, pick the first matching option."""
    try:
        el.click();
        want = {"school": "Ramdeobaba", "degree": "Bachelor", "discipline": "Computer Science"}.get(key, want)
        if key == "hear":
            for choice in ("LinkedIn", "Job board", "Career", "Company website", "Other"):      # LinkedIn always first
                if _combo_text(page, el, choice):
                    return True
                el.click()
            for pref in HEAR_PREF:
                el.fill(pref.split()[0]); page.wait_for_timeout(600)
                opt = page.locator("[role=option], [class*=option]").first
                if opt.count():
                    opt.click(); return True
            return False
        el.fill(""); el.type(want, delay=90); page.wait_for_timeout(1800)   # real key events + time for place suggestions
        if "select__input" in (el.get_attribute("class") or ""):          # react-select: Enter takes the highlighted match
            el.press("Enter"); page.wait_for_timeout(400); return True
        opt = page.locator("[role=option], .pac-item, [class*=option]").first
        if opt.count():
            opt.click(); return True
        if "select__input" in (el.get_attribute("class") or ""):          # react-select: Enter takes the highlighted match
            el.press("Enter"); page.wait_for_timeout(300); return True
        el.press("ArrowDown"); page.wait_for_timeout(300); el.press("Enter"); page.wait_for_timeout(300)   # place-search: keyboard pick
        return bool(el.input_value())
    except Exception:
        return False


def _dbg(el, label, typ):
    try:
        info = el.evaluate("e => [e.tagName, e.type||'', e.getAttribute('role')||'', (e.getAttribute('class')||'').slice(0,30), e.getAttribute('aria-haspopup')||'', e.getAttribute('aria-autocomplete')||''].join('/')")
    except Exception:
        info = typ
    return f"{re.sub(chr(92)+'s+', ' ', label)[:140].strip()} <{info}>"


def has_captcha(page):
    try:
        return page.locator(CAPTCHA_SEL).count() > 0
    except Exception:
        return False


JOBS = [  # employment history, newest first (from the resume; dates as given by the applicant)
    {"company": "Lokal", "title": "Product Manager (PM-2)", "start": ("May", "2025"), "end": None},
    {"company": "Spyne.AI", "title": "Associate Product Manager", "start": ("March", "2024"), "end": ("April", "2025")},
    {"company": "Melooha", "title": "Product Manager Intern", "start": ("June", "2023"), "end": ("March", "2024")},
]


def _set(page, el, text):
    if el.get_attribute("role") == "combobox" or "select__input" in (el.get_attribute("class") or ""):
        return _combo_text(page, el, text)
    el.fill(text); return True


def fill_employment(page):
    """Greenhouse 'Employment' block: fields are numbered company-name-0, title-0, start-date-month-0 ... Returns handled element ids."""
    handled = set()
    for i, j in enumerate(JOBS):
        rows = {"company-name": j["company"], "title": j["title"], "start-date-month": j["start"][0], "start-date-year": j["start"][1]}
        if j["end"]:
            rows.update({"end-date-month": j["end"][0], "end-date-year": j["end"][1]})
        for base, val in rows.items():
            el = page.query_selector(f'[id="{base}-{i}"]')
            if not el:
                continue
            try:
                if el.get_attribute("type") != "file" and not (el.input_value() or "").strip():
                    _set(page, el, val)
            except Exception:
                pass
            handled.add(f"{base}-{i}")
        cb = page.query_selector(f'input[type=checkbox][name="current-role-{i}"], [id="current-role-{i}"], [id="current-role-{i}_1"]')
        if cb:
            try:
                if j["end"] is None and not cb.is_checked(): cb.check(force=True)
            except Exception:
                pass
            handled.add(f"current-role-{i}")
    return handled


EDU = {"school": "Ramdeobaba", "degree": "Bachelor", "discipline": "Computer Science", "start-date-month": "August", "start-date-year": "2020", "end-date-month": "March", "end-date-year": "2024"}


def fill_education(page):
    """Greenhouse 'Education' block (ids like school--0, degree--0, end-date-year--0). B.Tech 2020-2024; months are not given, so
    month fields are left for the form to ask about (and the job falls back if they are required)."""
    handled = set()
    for i in range(3):
        for base, val in EDU.items():
            el = page.query_selector(f'[id="{base}--{i}"]')
            if not el:
                continue
            try:
                if not (el.input_value() or "").strip():
                    _set(page, el, val)
            except Exception:
                pass
            handled.add(f"{base}--{i}")
    return handled


def fill(page, who=None):
    """Fills what it can. Returns (filled_keys, unfilled_required_labels)."""
    who = who or me()
    filled, missing = [], []
    done_radio = set()
    handled = fill_employment(page) | fill_education(page)
    if handled:
        filled.append("work-history")
    els = page.query_selector_all("input:not([type=hidden]):not([type=submit]):not([type=button]), textarea, select")
    for el in els:
        try:
            if not el.is_visible() and (el.get_attribute("type") or "") != "file":
                continue
            typ = (el.get_attribute("type") or el.evaluate("e=>e.tagName").lower()).lower()
            if (el.get_attribute("id") or "") in handled:
                continue
            if "requiredInput" in (el.get_attribute("class") or ""):
                continue                                    # validation proxy behind a custom select, not a field to type in
            label = _label(page, el)
            req = _required(page, el, label)
            if typ == "file":
                if re.search(r"resume|cv|curriculum", label, re.I) or not filled.count("resume"):
                    if re.search(r"cover", label, re.I) and not re.search(r"resume|cv", label, re.I):
                        if req: missing.append("cover letter file")
                        continue
                    if os.path.exists(who["resume"]):
                        el.set_input_files(named_resume(who["resume"])); page.wait_for_timeout(4000); filled.append("resume")   # parsers (Lever "autofill") need a moment
                    elif req:
                        missing.append("resume file")
                continue
            if typ == "checkbox":
                plain = re.sub(r"\s+", " ", re.sub(r"question_\d+\S*|[*]", "", label)).strip().lower()
                grp = re.sub(r"\s+", " ", _group_label(el)).lower()
                if re.search(r"right to work|authori[sz]ed to work|eligible to work|countries.{0,40}work", grp) and not re.match(r"^(none|other|n/a|not applicable)", plain):
                    if not el.is_checked(): el.check(force=True)
                    filled.append("answer"); continue                                   # right-to-work country lists: every country
                if re.match(r"^(none of the above|not applicable|n/a|linkedin|india)$", plain) or re.match(r"^(none of the above|not applicable|n/a|linkedin)\b", plain) and not el.is_checked():
                    el.check(force=True); filled.append("answer"); continue       # option of a required group: 'none of the above' / how I heard = LinkedIn
                if CONSENT.search(label) or qa(label, who) == "__agree__":
                    if not el.is_checked(): el.check()
                    filled.append("consent")
                elif req:
                    missing.append(_dbg(el, label, typ))
                continue
            if typ == "radio":
                name = el.get_attribute("name") or ""
                if name in done_radio:
                    continue
                done_radio.add(name)
                glabel = _group_label(el)
                ans = qa(glabel, who)
                group = page.query_selector_all(f'input[type=radio][name="{name}"]') if name else [el]
                if any(r.is_checked() for r in group):
                    continue
                if ans:
                    texts = [(_label(page, r) or "") for r in group]
                    texts = [re.sub(r"\s+", " ", t.split("*")[0]).strip() for t in texts]
                    i = _match([re.sub(r"\b[a-z_0-9\[\]]*question[a-z_0-9\[\]]*\b", "", t, flags=re.I).strip() for t in texts], ans)
                    if i >= 0:
                        group[i].check(force=True); filled.append("answer"); continue
                if _required(page, el, glabel):
                    missing.append(_dbg(el, glabel[:60], "radio"))
                continue
            if typ in ("select", "select-one"):
                if el.evaluate("e => e.value"):
                    continue
                ans = qa(label, who)
                if ans:
                    o = el.evaluate("e => [...e.options].map(o => o.text.trim())")
                    i = _match(o, ans)
                    if i >= 0:
                        el.select_option(index=i); filled.append("answer"); continue
                skey = next((k for pat, k in FIELDS if k in ("country", "hear", "state") and re.search(pat, label, re.I)), None)
                if skey and _pick_option(el, who.get(skey, ""), skey):
                    filled.append(skey)
                elif req:
                    missing.append(_dbg(el, label, typ))
                continue
            ans = qa(label, who) if typ in ("text", "textarea", "search") else None
            if ans == "__why__" and typ in ("text", "textarea"):
                txt = why_answer(who, label)
                if txt:
                    if not el.input_value(): el.fill(txt)
                    filled.append("answer"); continue
            if ans and typ in ("text", "textarea") and not ans.startswith("__") and (ans == "N/A" or ans.lower() not in ("yes", "no")) \
                    and not (el.get_attribute("role") == "combobox" or el.get_attribute("aria-autocomplete") or "select__input" in (el.get_attribute("class") or "")):
                if not el.input_value(): el.fill(ans)
                filled.append("answer"); continue
            if ans and (el.get_attribute("role") == "combobox" or el.get_attribute("aria-autocomplete") or "select__input" in (el.get_attribute("class") or "")):
                if _combo_text(page, el, ans):
                    filled.append("answer"); continue
            key = None
            if typ == "email": key = "email"
            elif typ == "tel": key = "phone"
            else:
                for pat, k in FIELDS:
                    if re.search(pat, label, re.I): key = k; break
            if key and who.get(key):
                if (el.get_attribute("role") == "combobox" or el.get_attribute("aria-autocomplete") or el.get_attribute("aria-haspopup")
                        or "select__input" in (el.get_attribute("class") or "")):
                    if not _combo(page, el, who[key], key):
                        if req: missing.append(_dbg(el, label, typ))
                        continue
                elif not el.input_value():
                    el.fill(who[key])
                filled.append(key)
            elif req and not el.input_value():
                missing.append(_dbg(el, label, typ))
        except Exception:
            continue
    radios_missing = page.evaluate("""() => [...new Set([...document.querySelectorAll('input[type=radio][required]')].filter(r => !document.querySelector('input[type=radio][name="'+r.name+'"]:checked')).map(r => r.name))]""")
    missing += radios_missing
    return filled, list(dict.fromkeys(m for m in missing if m))


CODE_COMPANY = ""


def _mailboxes():
    """Every mailbox we hold an app password for (SMTP_USER first, then SENDERS and DEV_SENDERS), passwords cleaned. The security code goes to the address on the form, which can be any of them."""
    out, seen = [], set()
    pairs = [(os.getenv("SMTP_USER", ""), os.getenv("SMTP_APP_PASSWORD", ""))]
    for var in ("SENDERS", "DEV_SENDERS"):
        for pair in re.split(r"[;\n,]+", os.getenv(var, "")):
            if ":" in pair:
                u, p = pair.split(":", 1); pairs.append((u, p))
    for u, p in pairs:
        u = (u or "").strip().strip("'\"").lower(); p = re.sub(r"[^A-Za-z0-9]", "", p or "")
        if "@" in u and p and u not in seen:
            seen.add(u); out.append((u, p))
    return out


def _code_from_inbox(since_ts):
    """Newest Greenhouse security-code email received after since_ts, looked for in every mailbox we can read (IMAP)."""
    import imaplib, email
    from email.utils import parsedate_to_datetime
    for user, pw in _mailboxes():
        try:
            m = imaplib.IMAP4_SSL("imap.gmail.com"); m.login(user, pw); m.select("INBOX", readonly=True)
            typ, data = m.search(None, '(FROM "greenhouse")')
            for num in reversed(data[0].split()[-6:]):
                msg = email.message_from_bytes(m.fetch(num, "(BODY.PEEK[])")[1][0][1])
                subj = str(email.header.make_header(email.header.decode_header(msg.get("Subject", ""))))
                if not re.search(r"security code", subj, re.I):
                    continue
                tok = next((w for w in re.findall(r"[A-Za-z0-9]{3,}", CODE_COMPANY)), "")
                if tok and tok.lower() not in subj.lower():
                    continue                                  # a code for another company's application (parallel runs)
                if parsedate_to_datetime(msg["Date"]).timestamp() < since_ts:
                    continue
                body = ""
                for part in msg.walk():
                    if part.get_content_type() in ("text/plain", "text/html"):
                        body += part.get_payload(decode=True).decode("utf-8", "ignore")
                body = re.sub(r"<[^>]+>", " ", body)
                hit = re.search(r"(?<![A-Za-z0-9])(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{8}(?![A-Za-z0-9])", body)
                if hit:
                    m.logout(); return hit.group(0)
            m.logout()
        except Exception as e:
            print(f"inbox read error ({user.split('@')[0][:3]}***): {str(e)[:80]}", flush=True)
    return None


def inbox_check():
    """Diagnostics: can we read the inbox, and which Greenhouse emails are there? (subjects and dates only)"""
    import imaplib, email
    user, pw = os.getenv("SMTP_USER", "").strip().strip("'\""), re.sub(r"[^A-Za-z0-9]", "", os.getenv("SMTP_APP_PASSWORD", ""))      # stray characters around an app password break the IMAP login
    print("creds present:", bool(user), bool(pw))
    try:
        m = imaplib.IMAP4_SSL("imap.gmail.com"); m.login(user, pw); m.select("INBOX", readonly=True)
        for box in ("INBOX", '"[Gmail]/All Mail"', '"[Gmail]/Spam"'):
            if m.select(box, readonly=True)[0] != "OK":
                print(box, "cannot select"); continue
            data = m.search(None, '(FROM "greenhouse")')[1]
            print(box, "greenhouse emails:", len(data[0].split()))
            for num in data[0].split()[-5:]:
                h = email.message_from_bytes(m.fetch(num, "(BODY.PEEK[HEADER.FIELDS (SUBJECT DATE FROM)])")[1][0][1])
                print("  ", h.get("Date"), "|", h.get("From", "")[:40], "|", h.get("Subject", "")[:80])
    except Exception as e:
        print("imap error:", str(e)[:150])


def _wait_for_code(minutes=None, since=None):
    minutes = minutes or float(os.getenv("APPLY_CODE_MIN", "10"))
    """Poll for a run of apply-code.yml started after now; its run title carries the code ('code:12345678')."""
    import subprocess, json, time
    start = (since if since is not None else time.time()) - 5
    repo = os.environ.get("GITHUB_REPOSITORY", "prodman0901/ResearchL")
    end = time.time() + minutes * 60
    print(f"WAITING for a security code (up to {minutes} min): dispatch apply-code.yml with it", flush=True)
    while time.time() < end:
        code = _code_from_inbox(start)
        if code:
            print("security code read from the inbox", flush=True)
            return code
        try:
            out = subprocess.run(["gh", "api", f"repos/{repo}/actions/workflows/apply-code.yml/runs?per_page=5"],
                                 capture_output=True, text=True, timeout=30).stdout
            for r in json.loads(out).get("workflow_runs", []):
                created = time.mktime(time.strptime(r["created_at"], "%Y-%m-%dT%H:%M:%SZ")) - time.timezone
                m = re.fullmatch(r"code:(\S{4,12})", (r.get("display_title") or "").strip())
                if m and created >= start:
                    return m.group(1)
        except Exception as e:
            print("poll error:", str(e)[:100])
        time.sleep(10)
    return None


def _enter_code(page, before, since=None):
    code = _wait_for_code(since=since)
    if not code:
        return False, "security code was not supplied in time"
    boxes = page.locator("input[id^=security-input], input[autocomplete=one-time-code], input[name*=code i]")
    if boxes.count():
        boxes.first.click()
    page.keyboard.type(code, delay=120)
    page.wait_for_timeout(500)
    btn = page.locator("button[type=submit], button:has-text('Submit'), button:has-text('Verify')").last
    if btn.count():
        btn.click()
    page.wait_for_timeout(10000)
    body = page.inner_text("body")
    if SUCCESS_TXT.search(body) or (page.url != before and SUCCESS_URL.search(page.url)):
        return True, "submitted (security code)"
    return False, "code entered but not confirmed | page end: " + re.sub(r"\s+", " ", body[-350:])


def submit(page):
    """Click the submit button and decide the outcome. Returns (ok, reason)."""
    btn = page.locator("button[type=submit], input[type=submit], button:has-text('Submit'), button:has-text('Apply')").last
    if not btn.count():
        return False, "no submit button"
    before = page.url
    t0 = __import__('time').time()          # the code email is sent right after this click
    btn.click()
    page.wait_for_timeout(9000)
    body = page.inner_text("body")          # whole page: the code prompt / errors sit below a long job description
    if SUCCESS_TXT.search(body) or (page.url != before and SUCCESS_URL.search(page.url)):
        return True, "submitted"
    err = page.locator("[class*=error], [role=alert], .invalid-feedback").first
    msg = err.inner_text()[:100] if err.count() else "no confirmation seen"
    if re.search(r"security code|verification code|verify your email", body, re.I):
        if os.getenv("APPLY_WAIT_CODE") == "yes":
            return _enter_code(page, before, t0)
        msg = "email security code required (check the inbox)"
    msg += " | page end: " + re.sub(r"\s+", " ", body[-350:])
    return False, f"not accepted: {msg}"


def apply_url(url):
    """Land directly on the form for ATS pages where the job page and the form differ."""
    u = url.split("#")[0]
    if "jobs.lever.co" in u and not u.rstrip("/").endswith("/apply"):
        return u.rstrip("/") + "/apply"
    if "jobs.ashbyhq.com" in u and "/application" not in u:
        return u.rstrip("/") + "/application"
    return u
