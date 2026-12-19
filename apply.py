"""Auto-apply with a fallback.
  1. For each sheet row that has an apply link and no email, open the form in a headless browser and try to apply
     (standard fields + resume only).
  2. If that is not possible (captcha, unknown required questions, no form, job-board link, submit not accepted),
     the role goes to the 'assisted_apply' tab / assisted_apply.csv for one-click assisted applying (assist_apply.py).
APPLY_LIVE=false (default) fills the form but does not submit: a dry run that only reports what would happen."""
import csv, os, re, sys
from datetime import datetime, timezone
import formfill

LIVE = os.getenv("APPLY_LIVE", "false").lower() == "true"
MAX_PER_RUN = int(os.getenv("APPLY_MAX_PER_RUN", "40"))
BOARD_ONLY = re.compile(r"linkedin\.|naukri\.|indeed\.|iimjobs\.|instahyre\.|glassdoor\.|shine\.|bayt\.|gulftalent\.|cutshort\.|hirist\.|weworkremotely|ycombinator|remoteok|remotive|adzuna|jooble", re.I)
RULES_UPDATED = "2026-12-17 04:29"      # bump when formfill rules/answers change: question-blocked roles are retried after this time
LOG_H = ["when", "company", "role", "link", "result", "reason"]
ASSIST_H = ["company", "role", "link", "why not auto", "added", "resume"]


def tab(sp, name, header):
    try:
        return sp.worksheet(name)
    except Exception:
        try:
            t = sp.add_worksheet(name, 3000, len(header)); t.update(range_name="A1", values=[header]); return t
        except Exception:                                  # another shard created it a moment ago (or a quota hiccup)
            import time; time.sleep(5)
            return sp.worksheet(name)


def _unwrap(href):
    """LinkedIn-style redirect hrefs carry the real target in a url= / applyUrl= parameter."""
    from urllib.parse import urlparse, parse_qs, unquote
    q = parse_qs(urlparse(href).query)
    for k in ("url", "applyUrl", "redirect", "redirectUrl", "target"):
        for v in q.get(k, []):
            v = unquote(v)
            if v.startswith("http") and not BOARD_ONLY.search(v):
                return v
    return ""


LI_CACHE = {}    # LinkedIn job id -> employer apply url (tab li_employer_links, filled by li_resolver.py)


def external_apply_link(browser, url):
    """Public job page -> the employer's own apply page (what the 'Apply' button redirects to)."""
    if "linkedin.com" in url:
        import li_apply
        cached = LI_CACHE.get(li_apply.job_id(url))
        if cached:
            return cached
    pg = browser.new_page()
    try:
        pg.goto(url, wait_until="domcontentloaded", timeout=30000); pg.wait_for_timeout(2500)
        hrefs = pg.eval_on_selector_all("a[href^='http']", "e=>e.filter(a=>/apply|company site|employer|company website/i.test(a.innerText+a.title+a.getAttribute('data-tracking-control-name')+a.className+a.href)).map(a=>a.href)")
        for h in hrefs:
            if not BOARD_ONLY.search(h):
                return h
        for h in hrefs:                                    # e.g. linkedin.com/jobs/view/externalApply/123?url=<employer>
            real = _unwrap(h)
            if real:
                return real
        for h in hrefs:                                    # no url= parameter: follow the redirect and take where it lands
            if re.search(r"externalApply|/redirect|/apply", h, re.I):
                r = pg.context.request.get(h, max_redirects=8, timeout=20000)
                if r.url and not BOARD_ONLY.search(r.url):
                    return r.url
    except Exception:
        pass
    finally:
        pg.close()
    return ""


def find_emails(link):
    """Emails published on a job listing page (mailto links and visible text). Generic mailboxes are ignored."""
    import requests, tracker, mailer, sources
    try:
        r = requests.get(link, headers={"User-Agent": "Mozilla/5.0 (compatible; job-search-script)"}, timeout=15)
        if r.status_code != 200:
            return []
        txt = r.text
    except Exception:
        return []
    found = re.findall(r"mailto:([\w.+-]+@[\w-]+(?:\.[\w-]+)+)", txt, re.I) + tracker.extract_contacts(sources.strip_html(txt)[:60000])[0]
    out = []
    for e in found:
        e = e.lower()
        if e not in out and not mailer.SKIP.search(e) and not re.search(r"(example|sentry|wixpress|godaddy|domain)\.", e):
            out.append(e)
    return out[:3]


LAST = {"url": ""}   # the form page the last attempt actually reached (for the Telegram link)
def job_key(company, title):
    """One application per company + role title, however many listings (LinkedIn, WeWorkRemotely, the ATS...) carry the same job."""
    n = lambda t: re.sub(r"[^a-z0-9]+", "", (t or "").lower())
    t = re.sub(r"\(r?\d+\)|\b(remote|hybrid|india|bangalore|bengaluru)\b", "", (title or "").lower())
    return n(company) + "|" + n(t)[:60]


BOARDS = {}      # company (lower) -> (ats, token), filled from the 'boards' tab


def career_link(company, title):
    """Find the role on the company's own ATS board (Greenhouse/Lever/Ashby/SmartRecruiters/Workable/...) by name + title."""
    import difflib, ats, sources
    if not company or not title:
        return ""
    key = company.strip().lower()
    slugs = []
    if BOARDS.get(key, ("", ""))[1]:
        slugs.append(BOARDS[key][1])
    slugs += [x for x in sources.slugs(company) if x not in slugs]
    norm = lambda t: re.sub(r"[^a-z0-9 ]", " ", t.lower()).split()
    want = " ".join(norm(title))
    best, score = "", 0.0
    for slug in slugs[:3]:
        try:
            jobs = ats.one(slug)
        except Exception:
            continue
        for j in jobs:
            r = difflib.SequenceMatcher(None, want, " ".join(norm(j.get("title") or ""))).ratio()
            if r > score and j.get("url"):
                best, score = j["url"], r
        if score >= 0.85:
            break
    return best if score >= 0.72 else ""


def attempt(browser, url, who, company="", title=""):
    """-> (result, reason) where result is 'applied', 'dry-run ok' or 'fallback'."""
    if BOARD_ONLY.search(url):                    # public listing page: the employer's own apply page, else the role on its career board
        ext = external_apply_link(browser, url) or career_link(company, title)
        if not ext:
            return "fallback", "job-board link, role not found on the company's career page"
        url = ext
    m = re.search(r"[?&]gh_jid=(\d+)", url)
    if m and not re.search(r"greenhouse\.io", url):          # branded careers page (Cloudflare-protected): go to the Greenhouse form itself
        for slug in ([BOARDS.get(company.strip().lower(), ("", ""))[1]] if company else []) + (__import__("sources").slugs(company) if company else []):
            if slug and BOARDS.get(company.strip().lower(), ("gh",))[0] in ("greenhouse", "gh", ""):
                url = f"https://job-boards.greenhouse.io/embed/job_app?for={slug}&token={m.group(1)}"   # the embed form does not redirect to the branded page
                break
    pg = browser.new_page()
    pg.set_default_timeout(12000)                      # fail fast: a stuck click costs 12s, not 30s
    try:
        pg.goto(formfill.apply_url(url), wait_until="domcontentloaded", timeout=25000); pg.wait_for_timeout(2500)
        if not pg.query_selector("input[type=email], input[name*=email i], input[id*=email i], input[autocomplete=email], input[aria-label*=email i], input[placeholder*=email i], input[type=file]"):
            btn = pg.locator("a:has-text('Apply'), button:has-text('Apply')").first       # job page with an Apply button
            if btn.count():
                btn.click(); pg.wait_for_timeout(3500)
        EMAILSEL = "input[type=email], input[name*=email i], input[id*=email i], input[autocomplete=email], input[aria-label*=email i], input[placeholder*=email i]"
        if not pg.query_selector(EMAILSEL):                 # company careers page that embeds the ATS form in an iframe
            src = pg.evaluate("() => { const f = [...document.querySelectorAll('iframe')].map(i => i.src).find(s => /greenhouse\\.io|lever\\.co|ashbyhq\\.com|smartrecruiters|workable\\.com|recruitee/i.test(s)); return f || ''; }")
            if src:
                pg.goto(src, wait_until="domcontentloaded", timeout=40000); pg.wait_for_timeout(3500)
        if not pg.query_selector(EMAILSEL):
            try:
                if any("challenges.cloudflare.com" in f.url for f in pg.frames):
                    return "fallback", "cloudflare challenge blocks the browser"
                fr = [f.url[:90] for f in pg.frames][:6]
                btn = pg.eval_on_selector_all("a,button", "e=>e.map(x=>(x.innerText||'').trim()).filter(t=>/apply|submit/i.test(t)).slice(0,4)")
                print("  [probe]", pg.url[:100], "| frames:", fr, "| buttons:", btn, flush=True)
            except Exception:
                pass
            return "fallback", "no application form found"
        if formfill.has_captcha(pg):
            return "fallback", "captcha"
        filled, missing = formfill.fill(pg, who)
        if missing:
            return "fallback", "needs answers: " + "; ".join(missing[:4])
        if not ({"email"} <= set(filled)):
            return "fallback", "could not fill email"
        if "resume" not in filled:
            return "fallback", "no resume upload field (not a real application form)"
        if formfill.has_captcha(pg):
            return "fallback", "captcha"
        if not LIVE:
            return "dry-run ok", "filled " + ",".join(dict.fromkeys(filled))
        ok, why = formfill.submit(pg)
        return ("applied", why) if ok else ("fallback", why)
    except Exception as e:
        return "fallback", f"error: {str(e)[:80]}"
    finally:
        try:
            LAST["url"] = pg.url
        except Exception:
            pass
        pg.close()


def run(sp):
    from playwright.sync_api import sync_playwright
    import tracker
    ws = sp.sheet1
    rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
    log = tab(sp, "apply_log", LOG_H); assist = tab(sp, "assisted_apply", ASSIST_H)
    done = {r[3] for r in log.get_all_values()[1:] if len(r) > 3}
    who = formfill.me()
    if not who["email"] or not who["name"]:
        print("MY_NAME / SMTP_USER missing: cannot fill forms"); return
    todo = []
    for n, r in enumerate(rows[1:], start=2):
        r = r + [""] * len(h)
        st = r[ix["status"]]
        if not st.startswith("To do: apply via link"):
            continue
        link = next((l.strip() for l in r[ix["apply_links"]].split(",") if l.strip().startswith("http")), "")
        if link and link not in done:
            todo.append((n, link, r[ix["company"]], (r[ix["text"]].split("|")[0] or "").strip()[:80]))
    # Step A: open each job listing page; if it publishes a contact email, queue an email application instead
    from concurrent.futures import ThreadPoolExecutor
    scan = todo[:60]
    with ThreadPoolExecutor(8) as ex:
        found = list(ex.map(lambda t: find_emails(t[1]), scan))
    new_rows, cells, hit = [], [], set()
    from gspread.utils import rowcol_to_a1
    for (n, link, comp, role), ems in zip(scan, found):
        if not ems:
            continue
        r = (rows[n - 1] + [""] * len(h))[:len(h)]
        r[ix["emails"]] = ", ".join(ems); r[ix["reach_via"]] = "Email"; r[ix["contact_found"]] = "yes"
        r[ix["status"]] = "Queued: email"; r[ix["why_quality"]] = "email found on job listing page"
        new_rows.append(r); hit.add(n)
        for k in ("emails", "reach_via", "contact_found", "status", "why_quality"):
            cells.append({"range": rowcol_to_a1(n, ix[k] + 1), "values": [[r[ix[k]]]]})
    if new_rows:
        os.environ.setdefault("MAIL_MODE", "queue")
        import mailer
        mailer.send_applications(sp, new_rows, h)
        ws.batch_update(cells)
    print(f"Listing pages scanned: {len(scan)}; {len(new_rows)} published a contact email and were queued for email")
    todo = [t for t in todo if t[0] not in hit]
    print(f"Apply candidates: {len(todo)} (live={LIVE}, cap {MAX_PER_RUN} tries)")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    res = {"applied": 0, "dry-run ok": 0, "fallback": 0}
    logrows, assistrows, status_updates, tries = [], [], [], 0
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for n, link, comp, role in todo:
            if tries >= MAX_PER_RUN:
                continue                                  # over today's try cap: leave for the next run
            else:
                tries += 1; result, why = attempt(b, link, who)
            res[result] += 1
            logrows.append([now, comp, role, link, result, why])
            if result == "applied":
                status_updates.append((n, "Applied (auto)"))
            elif result == "fallback":
                assistrows.append([comp, role, link, why, now]); status_updates.append((n, "To do: assisted apply"))
        b.close()
    if logrows: log.append_rows(logrows, value_input_option="RAW", insert_data_option="INSERT_ROWS")
    if assistrows: assist.append_rows(assistrows, value_input_option="RAW", insert_data_option="INSERT_ROWS")
    col = ix["status"] + 1
    if LIVE and status_updates:                           # a dry run leaves the statuses alone
        from gspread.utils import rowcol_to_a1
        ws.batch_update([{"range": rowcol_to_a1(n, col), "values": [[s]]} for n, s in status_updates])
    allq = [r for r in assist.get_all_values()]
    with open("assisted_apply.csv", "w", newline="") as f:
        csv.writer(f).writerows(allq)
    print(f"Auto-apply: {res['applied']} applied, {res['dry-run ok']} dry-run ok (would apply), {res['fallback']} sent to assisted apply")
    for r in logrows[:12]:
        print("  ", r[1], "|", r[2], "|", r[4], "-", r[5])


def batch(sp, shard, shards):
    """Apply to sheet roles that have a tailored resume, with each role's own resume. One shard of N runs in parallel.
    Rows are ordered by fit_score; links already in apply_log are skipped. Needs APPLY_LIVE=true to submit."""
    import requests, tempfile, time
    from playwright.sync_api import sync_playwright
    from gspread.utils import rowcol_to_a1
    time.sleep(shard * 4)                                  # stagger the shards: Google allows ~60 sheet reads a minute in total
    ws = sp.sheet1
    rows = ws.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
    log = tab(sp, "apply_log", LOG_H); assist = tab(sp, "assisted_apply", ASSIST_H)
    try:
        if (assist.row_values(1) + [""] * 6)[5] != "resume":
            assist.update_acell("F1", "resume")                 # assisted rows now carry the role's own resume
    except Exception:
        pass
    logrows_all = log.get_all_values()[1:]
    done = {r[3] for r in logrows_all if len(r) > 4 and r[4] == "applied"}
    cool = {}                                                                               # failed tries are retried, but not within 12 h unless it was waiting for an answer
    try:
        for r in sp.worksheet("li_employer_links").get_all_values()[1:]:
            if len(r) > 1 and r[1]: LI_CACHE[r[0]] = r[1]
        print(f"LinkedIn employer links cached: {len(LI_CACHE)}", flush=True)
    except Exception:
        pass
    try:                                                   # newest standing answer: a question failure is only worth retrying after a newer answer exists
        _sa = [x[3] for x in sp.worksheet("standing_answers").get_all_values()[1:] if len(x) > 3]
        newest_answer = max(_sa + [RULES_UPDATED]) if _sa else RULES_UPDATED
    except Exception:
        newest_answer = RULES_UPDATED
    for r in logrows_all:
        if len(r) > 5 and r[4] == "fallback" and ("needs answers" not in r[5] or r[0] >= newest_answer):
            cool[r[3]] = max(cool.get(r[3], ""), r[0])
    _cut = (datetime.now(timezone.utc) - __import__("datetime").timedelta(hours=12)).strftime("%Y-%m-%d %H:%M")
    if os.getenv("APPLY_IGNORE_COOLDOWN") != "yes":
        done |= {l for l, t in cool.items() if t >= _cut}
    applied_keys = {job_key(r[1], r[2]) for r in logrows_all if len(r) > 4 and r[4] == "applied"}
    who0 = formfill.me()
    if not who0["email"] or not who0["name"]:
        print("MY_NAME / SMTP_USER missing: cannot fill forms"); return
    cand = []
    for n, r in enumerate(rows[1:], start=2):
        r = r + [""] * len(h)
        st = r[ix["status"]]
        if st and not st.startswith("To do"):
            continue                                      # already emailed / applied / replied / skipped
        res = r[ix["resume_link"]].strip()
        _sz = re.search(r"\d+", r[ix["company_size"]] if "company_size" in ix else "")
        if _sz and 0 < int(_sz.group(0)) < int(os.getenv("MIN_COMPANY_SIZE", "50")):
            continue                                       # a known size under 50 employees; unknown sizes are kept
        link = next((l.strip() for l in re.split(r"[,\s]+", r[ix["apply_links"]]) if l.startswith("http")), "") or \
            (r[ix["post_url"]] if r[ix["post_url"]].startswith("http") and not st.startswith("To do: DM") else "")
        if res.startswith("https://github.com/prodman0901/ResearchL/raw/resumes/r/") and link and link not in done:
            try:
                fs = float(r[ix["fit_score"]] or 0)
            except ValueError:
                fs = 0
            ttl = (r[ix["text"]].split("|")[0] or "").strip()[:90] if "text" in ix else ""
            cand.append((-fs, n, link, res, r[ix["company"]], ttl, r[ix["country"]] if "country" in ix else ""))
    cand.sort()
    def _region(c):                                        # India first, then remote / unknown, then everywhere else
        ctry = (c[6] or "").strip().lower()
        return 0 if ctry == "india" else 1 if ctry in ("", "remote") else 2
    cand.sort(key=lambda c: (_region(c), c[0]))
    seen_keys, uniq = set(applied_keys), []
    for c in cand:                                         # c = (-fit, row, link, resume, company, title, country)
        k = job_key(c[4], c[5])
        if k in seen_keys and c[5]:
            continue                                       # already applied to (or another row in this pass is the same job)
        seen_keys.add(k); uniq.append(c)
    print(f"dedupe: {len(cand) - len(uniq)} duplicate listings skipped", flush=True)
    cand = uniq
    try:
        import tg_questions
        tg_questions.load_answers(sp)                      # standing answers you gave over Telegram
    except Exception as e:
        print("[warn] standing answers not loaded:", str(e)[:80])
    try:                                                   # what the daily learner found: try sites that work first, pause hopeless ones
        import learner
        act = {r[0]: r[6] for r in sp.worksheet("apply_learnings").get_all_values()[1:] if len(r) > 6}
        paused = [c for c in cand if act.get(learner.host_of(c[2])) == "pause"]
        cand = [c for c in cand if act.get(learner.host_of(c[2])) != "pause"]
        cand.sort(key=lambda c: (_region(c), 0 if act.get(learner.host_of(c[2])) == "prefer" else 1, c[0]))
        print(f"learner: {len(paused)} roles skipped on paused sites, preferred sites first", flush=True)
    except Exception:
        pass
    blocked = []
    try:
        for b in sp.worksheet("boards").get_all_values()[1:]:
            if len(b) > 2 and b[1]:
                BOARDS[b[0].strip().lower()] = (b[1], b[2])
    except Exception:
        pass
    mine = [c for i, c in enumerate(cand) if i % shards == shard][:MAX_PER_RUN]
    print(f"shard {shard}/{shards}: {len(cand)} candidates overall, {len(mine)} for this shard (live={LIVE})", flush=True)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    logrows, assistrows, upd = [], [], []
    tmp = tempfile.mkdtemp()
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for _, n, link, res, comp, role, ctry in mine:
            try:
                path = os.path.join(tmp, f"{n}.pdf")
                open(path, "wb").write(requests.get(res, timeout=30).content)
                formfill.CODE_COMPANY = comp
                result, why = attempt(b, link, dict(who0, resume=path, company_applied=comp, role_applied=role, **formfill.location_answers(ctry)), comp, role)
            except Exception as e:
                result, why = "fallback", f"error: {str(e)[:80]}"
            print(f"  {comp[:30]} | {result} - {why[:70]}", flush=True)
            logrows.append([now, comp, role, link, result, why])
            if result == "fallback" and re.search(r"captcha|cloudflare|security code|code entered|error:|not confirmed|not accepted: *(\||$)", why):
                blocked.append((comp, role or "role", LAST["url"] or link, why, res))          # exception: needs a human, other jobs carry on
            if result == "applied":
                upd.append((n, "Applied (auto)"))
            elif result == "fallback":
                assistrows.append([comp, role, link, why, now, res]); upd.append((n, "To do: assisted apply"))
            if LIVE and result == "applied":              # record every submission at once: a cancelled run must not lose it
                try:
                    log.append_rows([logrows[-1]], value_input_option="RAW", insert_data_option="INSERT_ROWS")
                    ws.update_cell(n, ix["status"] + 1, "Applied (auto)")
                    logrows.pop(); upd.pop()
                except Exception as e:
                    print("  [warn] could not record immediately:", str(e)[:80])
        b.close()
    if logrows: log.append_rows(logrows, value_input_option="RAW", insert_data_option="INSERT_ROWS")
    if assistrows: assist.append_rows(assistrows, value_input_option="RAW", insert_data_option="INSERT_ROWS")
    if LIVE and upd:
        ws.batch_update([{"range": rowcol_to_a1(n, ix["status"] + 1), "values": [[s]]} for n, s in upd])
    import notify
    notify.blocked_digest(blocked)
    c = {}
    for r in logrows: c[r[4]] = c.get(r[4], 0) + 1
    print("shard done:", c)


def demo():
    """Dry run on one live job per ATS type, to see what the filler does. No submission."""
    import ats
    from playwright.sync_api import sync_playwright
    global LIVE
    LIVE = False
    who = formfill.me()
    urls = []
    for sl in ("airbnb", "razorpay", "jupiter", "zetwerk", "swiggy", "ramp", "notion"):
        for j in ats.one(sl)[:1]:
            urls.append(j["url"])
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for u in urls[:8]:
            print("LIVE", u[:90], "->", attempt(b, u, who), flush=True)
        b.close()


def single(url):
    """One link, as given: reports the page, what the filler could fill and what it could not. Submits only when APPLY_LIVE=true."""
    from playwright.sync_api import sync_playwright
    who = formfill.me()
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page()
        try:
            pg.goto(formfill.apply_url(url), wait_until="domcontentloaded", timeout=40000); pg.wait_for_timeout(3500)
            print("PAGE title:", pg.title()[:120], "| url:", pg.url[:120])
            labels = pg.eval_on_selector_all("label, legend", "e=>e.map(x=>x.innerText.trim().replace(/\\s+/g,' ')).filter(x=>x&&x.length<110)")
            print("PAGE fields:", " | ".join(dict.fromkeys(labels))[:900])
            print("PAGE captcha present:", formfill.has_captcha(pg))
        except Exception as e:
            print("PAGE error:", str(e)[:150])
        finally:
            pg.close()
        print("RESULT", "live" if LIVE else "dry run (nothing submitted)", "->", attempt(b, url, who), flush=True)
        b.close()


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "url" and sys.argv[2] == "inbox-test":
        formfill.inbox_check()
    elif len(sys.argv) > 2 and sys.argv[1] == "url":
        single(sys.argv[2])
    elif len(sys.argv) > 3 and sys.argv[1] == "batch":
        import tracker
        batch(tracker.open_sheet().spreadsheet, int(sys.argv[2]), int(sys.argv[3]))
    elif len(sys.argv) > 1 and sys.argv[1] == "demo":
        demo()
    else:
        import tracker
        run(tracker.open_sheet().spreadsheet)
