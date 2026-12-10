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
MAX_PER_RUN = int(os.getenv("APPLY_MAX_PER_RUN", "15"))
BOARD_ONLY = re.compile(r"linkedin\.|naukri\.|indeed\.|iimjobs\.|instahyre\.|glassdoor\.|shine\.|bayt\.|gulftalent\.|cutshort\.|hirist\.|weworkremotely|ycombinator|remoteok|remotive|adzuna|jooble", re.I)
LOG_H = ["when", "company", "role", "link", "result", "reason"]
ASSIST_H = ["company", "role", "link", "why not auto", "added"]


def tab(sp, name, header):
    try:
        return sp.worksheet(name)
    except Exception:
        t = sp.add_worksheet(name, 3000, len(header)); t.update(range_name="A1", values=[header]); return t


def attempt(browser, url, who):
    """-> (result, reason) where result is 'applied', 'dry-run ok' or 'fallback'."""
    if BOARD_ONLY.search(url):
        return "fallback", "job-board link (apply on the board)"
    pg = browser.new_page()
    try:
        pg.goto(formfill.apply_url(url), wait_until="domcontentloaded", timeout=40000); pg.wait_for_timeout(3500)
        if not pg.query_selector("input[type=email], input[type=file], input[name*=email i]"):
            btn = pg.locator("a:has-text('Apply'), button:has-text('Apply')").first       # job page with an Apply button
            if btn.count():
                btn.click(); pg.wait_for_timeout(3500)
        if not pg.query_selector("input[type=email], input[name*=email i]"):
            return "fallback", "no application form found"
        if formfill.has_captcha(pg):
            return "fallback", "captcha"
        filled, missing = formfill.fill(pg, who)
        if missing:
            return "fallback", "needs answers: " + "; ".join(missing[:4])
        if not ({"email"} <= set(filled)):
            return "fallback", "could not fill email"
        if formfill.has_captcha(pg):
            return "fallback", "captcha"
        if not LIVE:
            return "dry-run ok", "filled " + ",".join(dict.fromkeys(filled))
        ok, why = formfill.submit(pg)
        return ("applied", why) if ok else ("fallback", why)
    except Exception as e:
        return "fallback", f"error: {str(e)[:80]}"
    finally:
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
    print(f"Apply candidates: {len(todo)} (live={LIVE}, cap {MAX_PER_RUN} tries)")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    res = {"applied": 0, "dry-run ok": 0, "fallback": 0}
    logrows, assistrows, status_updates, tries = [], [], [], 0
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for n, link, comp, role in todo:
            if BOARD_ONLY.search(link):
                result, why = "fallback", "job-board link (apply on the board)"
            elif tries >= MAX_PER_RUN:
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
    if logrows: log.append_rows(logrows, value_input_option="RAW")
    if assistrows: assist.append_rows(assistrows, value_input_option="RAW")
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


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "demo":
        demo()
    else:
        import tracker
        run(tracker.open_sheet().spreadsheet)
