"""Shared application-form filler (used by apply.py on the runner and assist_apply.py on your own computer).
It fills the standard fields only: name, email, phone, LinkedIn, resume. It never solves captchas, never guesses answers to
screening questions, and reports anything required that it could not fill, so the caller can hand that job to you."""
import os, re

CAPTCHA_SEL = "iframe[src*='recaptcha/api2/bframe'], iframe[src*='hcaptcha.com/captcha'], iframe[title*='challenge' i], .h-captcha iframe, iframe[src*='turnstile']"
CONSENT = re.compile(r"agree|consent|privacy|terms|acknowledge|data processing|i have read|gdpr", re.I)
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
            "ectc": os.environ.get("MY_EXPECTED_CTC", "42 LPA"), "resume": os.environ.get("RESUME_PATH", "resume.pdf")}


FIELDS = [  # (regex on label/name/placeholder, key)
    (r"first.?name|given.?name", "first"), (r"last.?name|sur.?name|family.?name", "last"),
    (r"full.?name|^name$|your name|legal name", "name"), (r"e-?mail", "email"), (r"phone|mobile|contact number|whatsapp", "phone"),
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
                    missing.append(label[:60])
                continue
            if typ == "radio":
                continue
            if typ in ("select", "select-one"):
                if req and not el.evaluate("e => e.value"):
                    missing.append(label[:60])
                continue
            key = None
            if typ == "email": key = "email"
            elif typ == "tel": key = "phone"
            else:
                for pat, k in FIELDS:
                    if re.search(pat, label, re.I): key = k; break
            if key and who.get(key):
                if not el.input_value(): el.fill(who[key])
                filled.append(key)
            elif req and not el.input_value():
                missing.append(label[:60])
        except Exception:
            continue
    radios_missing = page.evaluate("""() => [...new Set([...document.querySelectorAll('input[type=radio][required]')].filter(r => !document.querySelector('input[type=radio][name="'+r.name+'"]:checked')).map(r => r.name))]""")
    missing += radios_missing
    return filled, list(dict.fromkeys(m for m in missing if m))


def submit(page):
    """Click the submit button and decide the outcome. Returns (ok, reason)."""
    btn = page.locator("button[type=submit], input[type=submit], button:has-text('Submit'), button:has-text('Apply')").last
    if not btn.count():
        return False, "no submit button"
    before = page.url
    btn.click()
    page.wait_for_timeout(9000)
    body = page.inner_text("body")[:6000]
    if SUCCESS_TXT.search(body) or (page.url != before and SUCCESS_URL.search(page.url)):
        return True, "submitted"
    err = page.locator("[class*=error], [role=alert], .invalid-feedback").first
    msg = err.inner_text()[:100] if err.count() else "no confirmation seen"
    if re.search(r"security code|verification code|verify your email", body, re.I):
        msg = "email security code required (check the inbox)"
    msg += " | page: " + re.sub(r"\s+", " ", body[:250])
    return False, f"not accepted: {msg}"


def apply_url(url):
    """Land directly on the form for ATS pages where the job page and the form differ."""
    u = url.split("#")[0]
    if "jobs.lever.co" in u and not u.rstrip("/").endswith("/apply"):
        return u.rstrip("/") + "/apply"
    if "jobs.ashbyhq.com" in u and "/application" not in u:
        return u.rstrip("/") + "/application"
    return u
