"""Daily LinkedIn keyword post tracker: Apify -> Google Sheet (deduped by post URL)."""
import json, os, re, sys
from datetime import datetime, timezone

import gspread
from roles import ROLE_RE, blocked_company, excluded, role_type, too_senior, wrong_level
from apify_client import ApifyClient
from google.oauth2.service_account import Credentials

ACTOR = "harvestapi/linkedin-post-search"
# LEGACY is the order the row builders (to_row, job_to_row, intel.job_rows) produce; the sheet itself may use
# any column order: everything below reads the live header and reorders rows to it before appending.
LEGACY = ["scraped_at", "keyword", "posted_at", "author", "author_url",
          "reach_via", "emails", "phones", "apply_links", "contact_found",
          "text", "likes", "comments", "shares", "post_url", "quality", "role_type", "why_quality", "status", "company", "source", "resume_link", "city", "country", "fit_score", "company_size", "pay_lpa"]
# Preferred sheet order (used for a brand-new sheet and by migrate_columns.py).
HEADER = ["role_type", "source", "company", "reach_via", "apply_links", "resume_link", "post_url", "author_url",
          "fit_score", "pay_lpa", "contact_found", "emails", "phones", "city", "country", "quality", "keyword",
          "posted_at", "scraped_at", "author", "text", "likes", "comments", "shares", "why_quality", "status",
          "company_size"]
assert sorted(HEADER) == sorted(LEGACY)
POST_URL_COL = LEGACY.index("post_url")      # position inside builder rows only (not the sheet)


def reorder(rows, header):
    """Rows in LEGACY order -> rows in the sheet's actual column order (extra unknown columns left blank)."""
    pos = [LEGACY.index(h) if h in LEGACY else None for h in header]
    return [[r[p] if p is not None and p < len(r) else "" for p in pos] for r in rows]


def sheet_col(ws, name):
    return ws.row_values(1).index(name) + 1

def append_verified(ws, rows, tries=4):
    """Append rows and CONFIRM they are in the sheet (read the post_url column back). Concurrent appenders can overwrite each other's rows in Sheets;
    any row that did not stick is appended again. Returns how many rows had to be retried."""
    if not rows:
        return 0
    import time
    idx = ws.row_values(1).index("post_url")
    retried = 0
    for k in range(tries):
        ws.append_rows(rows, value_input_option="RAW", insert_data_option="INSERT_ROWS")      # INSERT, never overwrite: a misjudged table end can no longer replace existing rows
        time.sleep(3)
        have = set(ws.col_values(idx + 1))
        miss = [r for r in rows if len(r) > idx and r[idx] and r[idx] not in have]
        if not miss:
            return retried
        retried += len(miss)
        print(f"[warn] {len(miss)} appended rows missing after write (concurrent append?): retrying ({k + 1}/{tries})")
        rows = miss
        time.sleep(5 * (k + 1))
    return retried


EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# 10+ digits, optional +country code, spaces/dashes/dots/brackets allowed
PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{2,5}\)?[\s.-]?){2,4}\d{2,4}(?!\d)")
URL_RE = re.compile(r"https?://[^\s)>\]]+")


def extract_contacts(text):
    emails = sorted(set(EMAIL_RE.findall(text)))
    phones = sorted({re.sub(r"^[^\d+]+", "", re.sub(r"\s+", " ", m.strip())) for m in PHONE_RE.findall(text)
                     if 10 <= len(re.sub(r"\D", "", m)) <= 13})
    links = sorted({u.rstrip(".,") for u in URL_RE.findall(text)
                    if "linkedin.com/posts" not in u and "linkedin.com/feed" not in u})
    return emails, phones, links
RUN = {"apify_usd": 0.0, "fetched": 0, "kept": 0, "keywords": 0, "jobs_fetched": 0, "jobs_kept": 0}   # filled during the run, logged at the end
POSTED_LIMIT = os.getenv("POSTED_LIMIT", "24h")   # use "week" for the first backfill
MAX_POSTS = int(os.getenv("MAX_POSTS", "20"))     # per keyword, caps cost


HEAD = 300   # the role/title is almost always in the first lines of a hiring post
QUALITY_MIN = int(os.getenv("QUALITY_MIN", "20"))   # 0-100; raise for stricter, lower for more posts
PM_RE = ROLE_RE
SEEKER_RE = re.compile(r"open ?to ?work|looking for (a |my )?(new |next )?(role|job|opportunit)|hire me"
                       r"|if you(?:'re| are) hiring|open to opportunities|my portfolio", re.I)
NOISE_RE = re.compile(r"bootcamp|career coach|webinar|career mapping|job discovery platform"
                      r"|pharma|therapy area|gynecolog|cardio-?diabet|\bderma\b|b\.?pharm", re.I)

# What the saved "good" posts have in common: a real person says "we're hiring / I'm hiring", names ONE
# specific role + place + experience, and gives ONE clear way to apply. Spam is digests, lists, bots, bait.
FIRST_PERSON_RE = re.compile(r"\b(we(?:'|\u2019)?re|we are|i(?:'|\u2019)?m|i am|our team is|my team is)\b.{0,40}\b(hiring|looking (for|to)|onboard|adding)"
                             r"|come (work|build) with (me|us)|join (my|our) team|i(?:'|\u2019)?d love to hear", re.I)
PLACE_RE = re.compile(r"bengaluru|bangalore|mumbai|delhi|gurgaon|gurugram|noida|hyderabad|pune|chennai|kolkata"
                      r"|india|remote|hybrid|singapore|dubai|uae|london|\buk\b|europe|apac|usa|\bus\b|canada|berlin", re.I)
EXP_RE = re.compile(r"\d+\s*(?:[-\u2013]\s*\d+)?\s*\+?\s*(?:yrs?|years?)|\bPM-?2\b|senior|lead|immediate joiner", re.I)
APPLY_RE = re.compile(r"apply|dm\b|reach out|write to|send (your )?(cv|resume|profile)|mail|email|first comment|google form", re.I)
DIGEST_RE = re.compile(r"roles i found|openings (i|we) found|jobs? (of|for) the day|follow (me )?(for|to)|every day|daily"
                       r"|curated|top \d+|\d+ (jobs|roles|openings|startups|companies)|just raised|raised a \$|series [a-d]\b"
                       r"|repost|share this with|check current openings|before they hit the job boards|\bjobs? (alert|update)", re.I)
BAIT_RE = re.compile(r"comment (below )?(['\"]?interested|yes|\"?hi)|drop your (cv|resume|email)|dm me for|refer(ral)? (bonus|fee)", re.I)
BOT_RE = re.compile(r"is looking for a .{3,60} in .{2,40}\n+.*(salary|apply here)", re.I | re.S)


def quality(post):
    """(score 0-100, short reasons). Mirrors what good hiring posts look like."""
    text = post.get("content") or ""
    head, n = text[:HEAD], len(text)
    pts, why = 0, []

    def add(cond, p, label):
        nonlocal pts
        if cond:
            pts += p; why.append(("+" if p > 0 else "") + f"{p} {label}")

    add(FIRST_PERSON_RE.search(text), 20, "first-person hiring")
    add(PM_RE.search(head), 20, "role in headline")
    add(PLACE_RE.search(text), 10, "location")
    add(EXP_RE.search(text), 10, "experience/level")
    add(APPLY_RE.search(text), 10, "clear apply route")
    add(EMAIL_RE.search(text), 5, "email")
    add(re.search(r"visa sponsor|sponsorship (available|provided|offered)|we sponsor|relocation (support|assistance|package)|will sponsor|blue card|skilled worker visa", text, re.I)
        and not re.search(r"no (visa )?sponsorship|unable to sponsor|cannot sponsor|without sponsorship", text, re.I), 10, "visa/relocation support")
    add(200 <= n <= 3000, 10, "substantive")
    add(n < 120, -25, "too thin")
    add(len(re.findall(r"#\w+", text)) >= 8, -10, "hashtag-heavy")
    add(len(URL_RE.findall(text)) >= 4, -20, "many links")
    add(len(set(EMAIL_RE.findall(text))) > 3, -25, "many emails")
    add(len(re.findall(r"^\s*(?:\d+[.)]|[\u2460-\u2473]|\U0001D7CF)", text, re.M)) >= 5, -15, "numbered list of roles")
    add(DIGEST_RE.search(text), -30, "digest/roundup")
    add(BAIT_RE.search(text), -25, "engagement bait")
    add(BOT_RE.search(text) and not FIRST_PERSON_RE.search(text), -20, "job-bot template")
    return max(0, min(100, pts)), "; ".join(why)


def keep(post):
    """Keep quality hiring posts for product, strategy, partnerships and
    investment roles, any location (India, remote, abroad). Drop job seekers, coaching ads, off-domain noise and low-quality digests."""
    text = post.get("content") or ""
    return (bool(PM_RE.search(text[:HEAD])) and not excluded(text) and not blocked_company(post.get("author", {}).get("name") if isinstance(post.get("author"), dict) else "", text[:600], "\n".join(EMAIL_RE.findall(text))) and not SEEKER_RE.search(text)
            and not NOISE_RE.search(text) and not too_senior(text[:3000]) and not wrong_level(text[:160]) and quality(post)[0] >= QUALITY_MIN)


def load_keywords(path="keywords.txt"):
    with open(path) as f:
        return [l.strip() for l in f if l.strip() and not l.startswith("# ") and l.strip() != "#"]      # '#hiring ...' is a hashtag query, '# text' a comment


def g(d, *path, default=""):
    for p in path:
        if not isinstance(d, dict):
            return default
        d = d.get(p)
    return default if d is None else d


def fetch(keyword):
    client = ApifyClient(os.environ["APIFY_TOKEN"])
    run = client.actor(ACTOR).call(run_input={
        "searchQueries": [keyword], "maxPosts": MAX_POSTS,
        "postedLimit": POSTED_LIMIT, "sortBy": "date",
    })
    ds = getattr(run, "default_dataset_id", None) or run["defaultDatasetId"]  # client >=2 returns an object
    usd = getattr(run, "usage_total_usd", None)
    if usd is None and isinstance(run, dict):
        usd = run.get("usageTotalUsd")
    RUN["apify_usd"] += float(usd or 0)
    return list(client.dataset(ds).iterate_items())


def to_row(keyword, p, now):
    # Field names are defensive: verify against a real item on first run.
    text = g(p, "content") or ""
    emails, phones, links = extract_contacts(text)
    q, why = quality(p)
    reach = ("Email" if emails else "Call/WhatsApp" if phones
             else "Apply link" if links else "DM author on LinkedIn")
    return [now, keyword,
            g(p, "postedAt", "date") or g(p, "postedAt"),
            g(p, "author", "name"), g(p, "author", "linkedinUrl"),
            reach, ", ".join(emails), ", ".join(phones), ", ".join(links),
            "yes" if (emails or phones) else "no",
            text[:5000],
            g(p, "engagement", "likes", default=0),
            g(p, "engagement", "comments", default=0),
            g(p, "engagement", "shares", default=0),
            g(p, "linkedinUrl"), q, role_type(text[:HEAD]), why,
            "Queued: email" if 0 < len(emails) <= 3 else "To do: manual (many emails)" if emails else "To do: call/WhatsApp" if phones
            else "To do: apply via link" if links else "To do: DM author on LinkedIn",
            "", "LinkedIn post"]


def open_sheet():
    info = json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
    creds = Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    try:                                         # back off and retry on Google's per-minute read quota (many parallel jobs share it)
        client = gspread.authorize(creds, http_client=gspread.BackOffHTTPClient)
    except Exception:
        client = gspread.authorize(creds)
    ws = client.open_by_key(os.environ["GOOGLE_SHEET_ID"]).sheet1
    first = ws.row_values(1)
    if ws.col_count < len(HEADER):
        ws.add_cols(len(HEADER) - ws.col_count)
    if set(first) >= set(HEADER):
        return ws                            # any order is fine: all code finds columns by name
    if first and first == LEGACY[:len(first)]:
        ws.update(range_name="A1", values=[LEGACY])      # older header: just add the new columns
        ws.freeze(rows=1)
    elif first and first == HEADER[:len(first)]:
        ws.update(range_name="A1", values=[HEADER]); ws.freeze(rows=1)
    elif not any(c.strip() for c in first):
        ws.update(range_name="A1", values=[HEADER]); ws.freeze(rows=1)
    else:
        ws.insert_row(HEADER, 1); ws.freeze(rows=1)       # data already there: push it down
    return ws


def job_to_row(j, now, careers_emails=()):
    """A job-board / careers-page listing as a sheet row (same columns as a post)."""
    desc = j["desc"][:3500]
    text = (f"{j['title']} | {j['company']} | {j['location']}\n{j['exp']}\n{desc}\n"
            f"Apply: {j['apply_url'] or j['url']}")
    emails, phones, _ = extract_contacts(desc)
    why = "job listing"
    if not emails and careers_emails:
        emails, why = list(careers_emails), "job listing; hiring address published on company site"
    links = [u for u in (j["apply_url"], j["url"]) if u]
    reach = "Email" if emails else "Apply link"
    return [now, j["source"], j["posted"], "", j["company_url"], reach, ", ".join(emails), ", ".join(phones),
            ", ".join(dict.fromkeys(links)), "yes" if emails else "no", text, "", "", "", j["url"] or j["apply_url"],
            70, role_type(j["title"]), why, "To do: apply via link" if not emails else "Queued: email",
            j["company"], j["source"]]


def add_jobs(seen, seen_text, now, spreadsheet=None):
    """Fetch every job source, keep matching roles, return new rows."""
    try:
        import sources
        jobs = sources.collect_jobs(spreadsheet)
    except Exception as e:
        print(f"[warn] job sources failed: {e}", file=sys.stderr)
        return []
    kept, rows = [], []
    for j in jobs:                                   # 1) filter + dedupe
        if not sources.keep_job(j):
            continue
        key = re.sub(r"\W+", "", f"{j['title']}{j['company']}".lower())[:150]
        url = j["url"] or j["apply_url"]
        if not url or url in seen or key in seen_text:
            continue
        seen.add(url); seen_text.add(key)
        kept.append(j)
    try:                                             # 2) read LinkedIn descriptions (emails hide there), re-filter
        n = sources.fetch_linkedin_descriptions(kept)
        kept = [j for j in kept if sources.keep_job(j)]
        print(f"LinkedIn descriptions fetched: {n}")
    except Exception as e:
        print(f"[warn] description fetch failed: {e}", file=sys.stderr)
    try:                                             # 2b) open external apply links for published hiring emails
        sources.fetch_apply_pages(kept)
    except Exception as e:
        print(f"[warn] apply page fetch failed: {e}", file=sys.stderr)
    contacts = {}
    try:                                             # 3) company sites: published careers/jobs/hr addresses
        need = [(j["company"], j["website"]) for j in kept
                if j["company"] and not extract_contacts(j["desc"][:3500])[0]]
        contacts = sources.company_contacts(spreadsheet, need)
    except Exception as e:
        print(f"[warn] company lookup failed: {e}", file=sys.stderr)
    for j in kept:
        rows.append(job_to_row(j, now, contacts.get(j["company"].strip().lower(), [])))
    RUN["apify_usd"] += sources.COST["usd"]
    RUN["jobs_fetched"] = sources.STATS["fetched"]; RUN["jobs_kept"] = len(rows)
    by = {}
    for r in rows:
        by[r[-1].split(":")[0]] = by.get(r[-1].split(":")[0], 0) + 1
    print(f"Jobs: {len(jobs)} fetched, {len(rows)} new matching roles {by}")
    print(f"Emails found: {sum(1 for r in rows if r[6])} of {len(rows)} new job rows have an email")
    return rows


AUTO_STATUS_RE = re.compile(r"^(to do|queued|emailed|follow-up \d|opted out|suppressed|no roles now|not interested|replied|bounced|stopped|drafted|skipped|send failed|applied \(auto\))", re.I)


def is_auto_status(cur):
    """True when a status cell is blank or was written by automation. Anything else (e.g. 'Applied', 'Reached out') was typed by hand and is never overwritten."""
    cur = (cur or "").strip()
    return not cur or bool(AUTO_STATUS_RE.match(cur))


def write_auto_statuses(ws, ST, updates):
    """updates: {row_number: new_status}. Re-reads the live status column and writes only where the cell is blank or automation-made."""
    from gspread.utils import rowcol_to_a1
    cur = ws.col_values(ST)
    data = [{"range": rowcol_to_a1(n, ST), "values": [[s]]} for n, s in updates.items()
            if is_auto_status(cur[n - 1] if n - 1 < len(cur) else "") and (cur[n - 1] if n - 1 < len(cur) else "") != s]
    if data:
        ws.batch_update(data, value_input_option="RAW")
    return len(data), len(updates) - len(data)


def sync_status(ws, log_rows):
    """Write each emailed post's status (Emailed / Follow-up / Replied / Skipped...) into the status column.
    Posts without an email keep their 'To do' status, which you can edit by hand (e.g. 'Applied')."""
    from mailer import status_text
    from gspread.utils import rowcol_to_a1
    by_url = {r["post_url"]: status_text(r) for r in log_rows if r.get("post_url")}
    PU, ST = sheet_col(ws, "post_url"), sheet_col(ws, "status")
    urls = ws.col_values(PU)
    upd = {i + 1: by_url[u] for i, u in enumerate(urls) if i and u in by_url}
    done, kept = write_auto_statuses(ws, ST, upd)
    print(f"Status updated on {done} rows (left {kept} unchanged or hand-set)")


DAILY_HEADER = ["run_at_utc", "keywords", "posts_fetched", "roles_kept", "new_roles_added", "emails_sent",
                "followups_sent", "skipped", "apify_usd", "openai_usd", "total_usd", "total_inr_approx",
                "jobs_fetched", "jobs_new_roles"]


def log_run(spreadsheet, new_roles):
    """One row per run in the 'daily_log' tab: how many roles, what it cost."""
    try:
        try:
            tab = spreadsheet.worksheet("daily_log")
            if tab.row_values(1) != DAILY_HEADER:
                tab.update(range_name="A1", values=[DAILY_HEADER])
        except Exception:
            tab = spreadsheet.add_worksheet("daily_log", 1000, len(DAILY_HEADER))
            tab.update(range_name="A1", values=[DAILY_HEADER]); tab.freeze(rows=1)
        try:
            import mailer
            ms, ai_usd = mailer.STATS, mailer.OPENAI["usd"]
        except Exception:
            ms, ai_usd = {}, 0.0
        total = RUN["apify_usd"] + ai_usd
        inr = float(os.getenv("USD_INR", "88"))
        tab.append_row([datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), RUN["keywords"], RUN["fetched"],
                        RUN["kept"], new_roles, ms.get("first", 0), ms.get("f1", 0) + ms.get("f2", 0),
                        ms.get("skipped", 0), round(RUN["apify_usd"], 3), round(ai_usd, 4), round(total, 3),
                        round(total * inr, 1), RUN["jobs_fetched"], RUN["jobs_kept"]], value_input_option="RAW")
        print(f"Run cost: Apify ${RUN['apify_usd']:.3f} + OpenAI ${ai_usd:.4f} = ${total:.3f}; "
              f"{RUN['kept']} roles kept, {new_roles} new")
    except Exception as e:
        print(f"[warn] could not write daily_log: {e}", file=sys.stderr)


def main():
    ws = open_sheet()
    seen = set(ws.col_values(sheet_col(ws, "post_url")))
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    new_rows, seen_text = [], set()
    import apify_posts
    stats_sp = ws.spreadsheet
    results = {}
    parsed_ok = []
    use_apify = os.getenv("USE_APIFY", "false").lower() == "true" and bool(os.getenv("APIFY_TOKEN"))
    if use_apify and apify_posts.remaining_today(stats_sp) < 0.03:
        print(f"Apify daily cap ${apify_posts.DAILY_USD:.2f} reached: no Apify post search in this run"); use_apify = False
    elif use_apify:
        apify_posts.BUDGET_USD = min(apify_posts.BUDGET_USD, apify_posts.remaining_today(stats_sp))
    kws = apify_posts.plan(stats_sp, load_keywords()) if (use_apify and os.getenv("POST_QUERIES_OFF") != "yes") else []   # Apify is OFF by default (USE_APIFY=true turns the LinkedIn post search back on); posts come from the free hunt
    if not use_apify:
        print("Apify is off (USE_APIFY!=true): LinkedIn posts come from the free post hunt")
    print(f"LinkedIn post queries this run: {len(kws)}")
    for kw in kws:
        if RUN["apify_usd"] >= apify_posts.BUDGET_USD:
            print(f"[warn] Apify post budget ${apify_posts.BUDGET_USD} reached: stopping the post searches", file=sys.stderr); break
        try:
            posts = fetch(kw)
        except Exception as e:  # one bad keyword shouldn't kill the run
            print(f"[warn] {kw!r} failed: {e}", file=sys.stderr)
            if re.search(r"monthly usage|credit|limit|402|payment|quota|insufficient", str(e), re.I):
                print("[warn] Apify credit exhausted: skipping the remaining post searches; job boards continue", file=sys.stderr)
                break
            continue
        added = 0
        RUN["keywords"] += 1; RUN["fetched"] += len(posts)
        raw_n = len(posts)
        posts = [p for p in posts if keep(p)]
        good = []
        for p in posts:                                                   # India + at least one apply-worthy role, judged by the post parser
            ok, P, rel = apify_posts.check(p)
            if ok:
                good.append(p); parsed_ok.append(P)
        posts = good
        results[kw] = (raw_n, len(posts))
        RUN["kept"] += len(posts)
        for p in posts:
            key = re.sub(r"\W+", "", (p.get("content") or "").lower())[:150]
            if key in seen_text:             # same text re-posted by someone else
                continue
            seen_text.add(key)
            row = to_row(kw, p, now)
            url = row[POST_URL_COL]
            if url and url not in seen:
                seen.add(url); new_rows.append(row); added += 1
        print(f"{kw!r}: {len(posts)} kept, {added} new")
    apify_posts.record(stats_sp, results)
    apify_posts.record_spend(stats_sp, RUN["apify_usd"], "nightly search")
    if parsed_ok:
        apify_posts.archive(stats_sp, parsed_ok)
    if os.getenv("ENABLE_LINKEDIN_FREE", "true").lower() == "true":      # LinkedIn guest job search, no Apify (li_free.py)
        try:
            import li_free
            free = li_free.fetch_all(role_filter=lambda t: bool(ROLE_RE.search(t)) and not excluded(t))
            added = 0
            for p in free:
                if not keep(p):
                    continue
                key = re.sub(r"\W+", "", (p.get("content") or "").lower())[:150]
                if key in seen_text:
                    continue
                seen_text.add(key)
                row = to_row("linkedin-free", p, now)
                url = row[POST_URL_COL]
                if url and url not in seen:
                    seen.add(url); new_rows.append(row); added += 1
            print(f"linkedin-free: {len(free)} fetched, {added} new")
        except Exception as e:
            print(f"[warn] free LinkedIn search failed: {e}", file=sys.stderr)
    if os.getenv("ENABLE_JOBS", "true").lower() == "true":
        new_rows += add_jobs(seen, seen_text, now, ws.spreadsheet)
    if os.getenv("ENABLE_INTEL", "true").lower() == "true":      # funding news + newsletters (intel_sources.txt)
        try:
            import intel
            intel.collect(ws.spreadsheet)
            new_rows += intel.job_rows(ws.spreadsheet, seen, now)
        except Exception as e:
            print(f"[warn] intel feeds failed: {e}", file=sys.stderr)
    import geo
    TEXT, SRC, LINK = LEGACY.index("text"), LEGACY.index("source"), LEGACY.index("resume_link")
    new_rows = [r[:LINK] + [""] * (LINK - len(r)) + [""] + list(geo.locate(r[TEXT], r[SRC])) + ["", "", ""] for r in new_rows]   # resume_link (filled later), city, country, fit_score, company_size, pay_lpa (scoring.py fills the last three)
    new_rows.sort(key=lambda r: -r[LEGACY.index("quality")])   # best posts first in the sheet
    sheet_header = ws.row_values(1)
    new_rows = reorder(new_rows, sheet_header)       # builders use LEGACY order; the sheet may differ
    if new_rows:
        append_verified(ws, new_rows)
    if os.getenv("ENABLE_MAILER", "false").lower() == "true":  # runs even with no new rows (follow-ups)
        from mailer import send_applications
        rows = send_applications(ws.spreadsheet, new_rows, sheet_header)
        sync_status(ws, rows)
    log_run(ws.spreadsheet, len(new_rows))
    print(f"Appended {len(new_rows)} rows")


if __name__ == "__main__":
    main()
