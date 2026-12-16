"""Shared application-form filler (used by apply.py on the runner and assist_apply.py on your own computer).
It fills the standard fields only: name, email, phone, LinkedIn, resume. It never solves captchas, never guesses answers to
screening questions, and reports anything required that it could not fill, so the caller can hand that job to you."""
import email.header, os, re

CAPTCHA_SEL = "iframe[src*='recaptcha/api2/bframe'], iframe[src*='hcaptcha.com/captcha'], iframe[title*='challenge' i], .h-captcha iframe, iframe[src*='turnstile']"
CONSENT = re.compile(r"agree|consent|privacy|terms|acknowledge|data processing|i have read|gdpr|by submitting|confirm (that )?you|you confirm|accept|certify|authori[sz]e us|read and understood", re.I)
SUCCESS_TXT = re.compile(r"thank you for (applying|your (application|interest))|application (has been )?(submitted|received|sent)|successfully (submitted|applied)|we.ve received your application", re.I)
SUCCESS_URL = re.compile(r"confirm|thank|submitted|success|applied", re.I)


def me():
    name = os.environ.get("MY_NAME", "").strip()
    parts = name.split()
    return {"name": name, "first": parts[0] if parts else "", "last": " ".join(parts[1:]) if len(parts) > 1 else (parts[0] if parts else ""),
            "email": os.environ.get("SMTP_USER", os.environ.get("MY_EMAIL", "")), "phone": os.environ.get("MY_PHONE", "") or "8951278334",
            "linkedin": (os.environ.get("MY_LINKEDIN", "") or "https://in.linkedin.com/in/yatharth-jain-"), "city": os.environ.get("MY_CITY", "") or "India",
            "company": os.environ.get("MY_COMPANY", "") or "Lokal",
            "title": os.environ.get("MY_TITLE", "Product Manager 2"), "exp": os.environ.get("MY_EXP_YEARS", "4"),
            "notice": os.environ.get("MY_NOTICE", "15 days"), "ctc": os.environ.get("MY_CTC", "31 LPA"),
            "country": os.environ.get("MY_COUNTRY", "India"), "state": os.environ.get("MY_STATE", ""),
            "hear": os.environ.get("MY_HEAR", "LinkedIn"),
            "ectc": os.environ.get("MY_EXPECTED_CTC", "42 LPA"), "resume": os.environ.get("RESUME_PATH", "resume.pdf")}


FIELDS = [  # (regex on label/name/placeholder, key)
    (r"first.?name|given.?name", "first"), (r"last.?name|sur.?name|family.?name", "last"),
    (r"full.?name|^name$|your name|legal name", "name"), (r"e-?mail", "email"), (r"phone|mobile|contact number|whatsapp", "phone"),
    (r"preferred (first )?name|nick.?name|name you go by", "first"),
    (r"how did you (hear|find|learn)|where did you (hear|find)|source of (application|referral)|referral source", "hear"),
    (r"country(?!.*code)|country of residence|nationality(?!x)", "country"),
    (r"^state\b|state/province|province|\bstate\*", "state"),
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


def _combo(page, el, want, key):
    """React-select style combobox: type, pick the first matching option."""
    try:
        el.click(); 
        if key == "hear":
            for pref in HEAR_PREF:
                el.fill(pref.split()[0]); page.wait_for_timeout(600)
                opt = page.locator("[role=option], [class*=option]").first
                if opt.count():
                    opt.click(); return True
            return False
        el.fill(""); el.press_sequentially(want, delay=90); page.wait_for_timeout(1800)   # real key events + time for place suggestions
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
    return f"{label[:45].strip()} <{info}>"


def has_captcha(page):
    try:
        return page.locator(CAPTCHA_SEL).count() > 0
    except Exception:
        return False


def fill(page, who=None):
    """Fills what it can. Returns (filled_keys, unfilled_required_labels)."""
    who = who or me()
    filled, missing = [], []
    els = page.query_selector_all("input:not([type=hidden]):not([type=submit]):not([type=button]), textarea, select")
    for el in els:
        try:
            if not el.is_visible() and (el.get_attribute("type") or "") != "file":
                continue
            typ = (el.get_attribute("type") or el.evaluate("e=>e.tagName").lower()).lower()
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
                        el.set_input_files(who["resume"]); filled.append("resume")
                    elif req:
                        missing.append("resume file")
                continue
            if typ == "checkbox":
                if CONSENT.search(label):
                    if not el.is_checked(): el.check()
                    filled.append("consent")
                elif req:
                    missing.append(_dbg(el, label, typ))
                continue
            if typ == "radio":
                continue
            if typ in ("select", "select-one"):
                if el.evaluate("e => e.value"):
                    continue
                skey = next((k for pat, k in FIELDS if k in ("country", "hear", "state") and re.search(pat, label, re.I)), None)
                if skey and _pick_option(el, who.get(skey, ""), skey):
                    filled.append(skey)
                elif req:
                    missing.append(_dbg(el, label, typ))
                continue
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


def _code_from_inbox(since_ts):
    """Newest Greenhouse security-code email received after since_ts (reads the applicant's own inbox via IMAP)."""
    import imaplib, email, time
    from email.utils import parsedate_to_datetime
    user, pw = os.getenv("SMTP_USER", ""), os.getenv("SMTP_APP_PASSWORD", "").replace(" ", "")
    if not user or not pw:
        return None
    try:
        m = imaplib.IMAP4_SSL("imap.gmail.com"); m.login(user, pw); m.select("INBOX", readonly=True)
        typ, data = m.search(None, '(FROM "greenhouse" SUBJECT "security code" NEWER_THAN 1)') if False else m.search(None, '(FROM "greenhouse")')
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
        print("inbox read error:", str(e)[:100], flush=True)
    return None


def inbox_check():
    """Diagnostics: can we read the inbox, and which Greenhouse emails are there? (subjects and dates only)"""
    import imaplib, email
    user, pw = os.getenv("SMTP_USER", ""), os.getenv("SMTP_APP_PASSWORD", "").replace(" ", "")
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
