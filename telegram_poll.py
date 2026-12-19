"""Reads your Telegram replies (only from your chat) and acts on them:
   '<id> <answer>'  or  '/a <id> <answer>'  -> saves a standing answer for question <id>, then starts an apply batch
   '/status'                                -> replies with applied / open counts
   '/pending'                               -> lists unanswered questions
   a LinkedIn / lnkd.in link (or several)   -> added to the 'post_inbox' tab and read right away
Runs every few minutes on GitHub Actions; the update offset is kept in the 'tg_state' tab."""
import json, os, re
from datetime import datetime, timezone
import gspread, requests
from google.oauth2.service_account import Credentials
import notify, tg_questions as tq

TOK, CHAT = os.environ.get("TELEGRAM_BOT_TOKEN", ""), str(os.environ.get("TELEGRAM_CHAT_ID", ""))
API = f"https://api.telegram.org/bot{TOK}"
REPO = os.getenv("GITHUB_REPOSITORY", "prodman0901/ResearchL")


def main():
    if not TOK or not CHAT:
        print("telegram not configured"); return
    sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
         scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
    st = tq._tab(sp, "tg_state", ["key", "value"])
    srows = st.get_all_values()[1:]
    offset = int(next((r[1] for r in srows if r and r[0] == "offset"), "0") or 0)
    ups = requests.get(f"{API}/getUpdates", params={"offset": offset + 1, "timeout": 0}, timeout=30).json().get("result", [])
    pq = tq._tab(sp, "pending_questions", tq.PQ_H); sa = tq._tab(sp, "standing_answers", tq.SA_H)
    saved = 0; inbox_added = 0; last = offset
    for u in ups:
        last = max(last, u["update_id"])
        m = u.get("message") or {}
        if str((m.get("chat") or {}).get("id")) != CHAT:                 # only the owner can instruct the system
            continue
        text = (m.get("text") or "").strip()
        links = re.findall(r"https?://(?:[a-z0-9-]+\.)?(?:linkedin\.com|lnkd\.in)/[^\s<>\"')\]]+", text + " " + " ".join(e.get("url", "") for e in (m.get("entities") or [])), re.I)
        if links and not text.startswith("/"):                          # a LinkedIn post shared to the bot -> post inbox (read + filtered every couple of hours)
            import post_inbox
            n = post_inbox.add(sp, links, "telegram", text if len(text) > 120 else "")
            inbox_added += n
            notify.send(f"Got {len(links)} LinkedIn link(s), {n} new. I'll check them now and add only the roles you would apply to." if n else "Those links are already in the inbox.")
            continue
        if text.startswith("/status"):
            log = sp.worksheet("apply_log").get_all_values()[1:]
            ok = sum(1 for r in log if len(r) > 4 and r[4] == "applied")
            notify.send(f"Applied so far: {ok}. Attempts logged: {len(log)}. Pending questions: {sum(1 for r in pq.get_all_values()[1:] if len(r) > 4 and r[4] == 'open')}.")
            continue
        if text.startswith("/pending"):
            op = [r for r in pq.get_all_values()[1:] if len(r) > 4 and r[4] == "open"]
            notify.send("Open questions:\n" + "\n".join(f"Q{r[0]}: {r[2]}" for r in op[:15]) if op else "No open questions.")
            continue
        mm = re.match(r"^/?a?\s*q?(\d+)\s+(.+)$", text, re.I | re.S)
        if not mm:
            continue
        qid, answer = mm.group(1), mm.group(2).strip()
        rows = pq.get_all_values()
        hit = next((i for i, r in enumerate(rows) if i and r and r[0] == qid), None)
        if hit is None:
            notify.send(f"No question Q{qid}."); continue
        key, q = rows[hit][1], rows[hit][2]
        sa.append_row([key, answer, q, datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")], value_input_option="RAW")
        pq.update_cell(hit + 1, 5, "answered")
        saved += 1
        notify.send(f"Saved: Q{qid} -> {answer[:60]}. Used for every form that asks this; those roles are retried now.")
    if last != offset:
        if any(r and r[0] == "offset" for r in srows):
            st.update_cell(1 + next(i for i, r in enumerate(srows) if r and r[0] == "offset") + 1, 2, str(last))
        else:
            st.append_row(["offset", str(last)])
    # ask about new blocking questions found in apply_log since the last scan (one poller = no duplicate questions)
    log = sp.worksheet("apply_log").get_all_values()
    seen = int(next((r[1] for r in tq._tab(sp, "tg_state", ["key", "value"]).get_all_values()[1:] if r and r[0] == "log_rows"), "0") or 0)
    found = {}
    for r in log[1 + seen:] if seen else log[1:]:
        if len(r) > 5 and r[4] == "fallback" and "needs answers" in r[5]:
            for q in tq.questions_from_reason(r[5]):
                found.setdefault(q, set()).add(r[1])
    if found:
        print("new questions asked:", tq.register(sp, found))
    st2 = tq._tab(sp, "tg_state", ["key", "value"]); rows2 = st2.get_all_values()[1:]
    idx = next((i for i, r in enumerate(rows2) if r and r[0] == "log_rows"), None)
    if idx is None: st2.append_row(["log_rows", str(len(log) - 1)])
    else: st2.update_cell(idx + 2, 2, str(len(log) - 1))
    if inbox_added:                                                      # start the inbox reader now
        gh = {"Authorization": f"Bearer {os.environ.get('GITHUB_TOKEN', '')}", "Accept": "application/vnd.github+json"}
        r = requests.post(f"https://api.github.com/repos/{REPO}/actions/workflows/post-inbox.yml/dispatches", headers=gh, json={"ref": "main"}, timeout=30)
        print("post inbox started:", r.status_code)
    if saved:                                                           # new answers: retry the roles they were blocking
        gh = {"Authorization": f"Bearer {os.environ.get('GITHUB_TOKEN', '')}", "Accept": "application/vnd.github+json"}
        runs = requests.get(f"https://api.github.com/repos/{REPO}/actions/workflows/apply-batch.yml/runs?status=in_progress&per_page=1", headers=gh, timeout=30).json()
        if not runs.get("workflow_runs"):
            r = requests.post(f"https://api.github.com/repos/{REPO}/actions/workflows/apply-batch.yml/dispatches", headers=gh,
                              json={"ref": "main", "inputs": {"max_tries": "40", "shards": "10"}}, timeout=30)
            print("apply batch started:", r.status_code)
    print("updates:", len(ups), "answers saved:", saved)


if __name__ == "__main__":
    main()
