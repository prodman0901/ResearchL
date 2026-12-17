"""Hourly watchdog + log for auto-apply: writes a stats row to the 'apply_stats' tab and sends a Telegram alert (once per problem)
when the last apply batch failed / was cancelled / is stuck, when nothing has been submitted for many attempts, or when
Telegram itself is not configured. It never re-runs a live batch by itself (that would submit applications unattended)."""
import json, os, re, collections
from datetime import datetime, timezone, timedelta
import gspread, requests
from google.oauth2.service_account import Credentials
import notify

REPO = os.getenv("GITHUB_REPOSITORY", "prodman0901/ResearchL")
STATS_H = ["run_at_utc", "attempts_24h", "applied_24h", "applied_total", "no_link_or_role_missing", "no_form", "captcha_challenge",
           "unanswered_questions", "not_confirmed", "other", "open_roles", "last_batch"]


def cat(res, why):
    why = why.lower()
    if res == "applied": return "applied"
    if res == "dry-run ok": return "dry_run"
    if "role not found" in why or "job-board link" in why: return "no_link"
    if "no application form" in why or "no resume upload" in why or "could not fill email" in why: return "no_form"
    if "cloudflare" in why or "captcha" in why: return "captcha"
    if "needs answers" in why: return "questions"
    if "not accepted" in why or "security code" in why or "code entered" in why: return "not_confirmed"
    return "other"


def tab(sp, name, header):
    try:
        return sp.worksheet(name)
    except Exception:
        t = sp.add_worksheet(name, 3000, len(header)); t.update(range_name="A1", values=[header]); return t


def main():
    sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
         scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
    now = datetime.now(timezone.utc)
    log = sp.worksheet("apply_log").get_all_values()[1:]
    since = (now - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M")
    day = [r for r in log if len(r) > 5 and r[0] >= since and r[4] != "dry-run ok"]
    c = collections.Counter(cat(r[4], r[5]) for r in day)
    total_applied = sum(1 for r in log if len(r) > 4 and r[4] == "applied")
    rows = sp.sheet1.get_all_values(); h = rows[0]; ix = {x: i for i, x in enumerate(h)}
    open_roles = sum(1 for r in rows[1:] if (r + [""] * 40)[ix["resume_link"]].startswith("http") and ((r + [""] * 40)[ix["status"]] or "To do").startswith("To do"))
    hdr = {"Authorization": f"Bearer {os.environ.get('GITHUB_TOKEN', '')}", "Accept": "application/vnd.github+json"}
    runs = requests.get(f"https://api.github.com/repos/{REPO}/actions/workflows/apply-batch.yml/runs?per_page=3", headers=hdr, timeout=30).json().get("workflow_runs", [])
    last = runs[0] if runs else {}
    last_txt = f"{last.get('status', 'none')}/{last.get('conclusion') or '-'} {last.get('created_at', '')}"
    tab(sp, "apply_stats", STATS_H).append_row([now.strftime("%Y-%m-%d %H:%M"), len(day), c["applied"], total_applied, c["no_link"], c["no_form"], c["captcha"],
                                                c["questions"], c["not_confirmed"], c["other"], open_roles, last_txt], value_input_option="RAW")
    print("stats:", dict(c), "total applied", total_applied, "open", open_roles, "| last batch", last_txt)

    problems = []
    if last.get("conclusion") in ("failure", "cancelled", "timed_out"):
        problems.append(f"Last apply batch {last['conclusion']} ({last['created_at']}): {last.get('html_url', '')}")
    if last.get("status") == "in_progress":
        started = datetime.strptime(last["created_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        if now - started > timedelta(hours=5):
            problems.append(f"Apply batch running for over 5 hours (stuck?): {last.get('html_url', '')}")
    if len(day) >= 50 and c["applied"] == 0:
        problems.append(f"{len(day)} attempts in 24h and 0 submitted: check the failure mix {dict(c)}")
    try:                                               # OpenAI credit: resumes, company sizes, email wording and "why this company" answers all need it
        from openai import OpenAI
        OpenAI(api_key=os.environ["OPENAI_API_KEY"]).chat.completions.create(model="gpt-4o-mini", max_tokens=1, messages=[{"role": "user", "content": "hi"}])
    except Exception as e:
        if re.search(r"insufficient_quota|no credits|billing|429", str(e)):
            problems.append("OpenAI has no credits left: no new resumes, company sizes, personalised emails or 'why this company' answers until you add credit at platform.openai.com/settings/organization/billing")
    if not notify.enabled():
        problems.append("Telegram is not configured (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID): blocked jobs only go to assisted_apply")
    key = " | ".join(sorted(re.sub(r"\d{4}-\d\d-\d\d.*?(?=:|$)", "", p)[:80] for p in problems))
    al = tab(sp, "apply_alerts", ["when", "key"])
    prev = (al.get_all_values()[1:] or [["", ""]])[-1][1]
    if problems and key != prev:
        notify.send("Auto-apply watchdog:\n- " + "\n- ".join(problems))
        al.append_row([now.strftime("%Y-%m-%d %H:%M"), key], value_input_option="RAW")
    elif not problems and prev:
        al.append_row([now.strftime("%Y-%m-%d %H:%M"), ""], value_input_option="RAW")       # cleared: a later problem alerts again
    print("problems:", problems or "none")


if __name__ == "__main__":
    main()
