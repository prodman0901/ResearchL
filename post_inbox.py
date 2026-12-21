"""Post inbox: the one place every LinkedIn post you find ends up, whatever way it arrives.
  - paste a link (or the post text) into the sheet tab 'post_inbox'  (works from the Sheets phone app)
  - send / share a link to the Telegram bot                           (telegram_poll.py adds it here)
  - import the CSV written by tools/li_posts_local.py                  (your own logged-in browser)
Every few hours this reads each new row, opens the post (or uses the text you gave), checks it is a live opening for a role you would apply to,
adds only those to Sheet1 + the history tabs, and writes the outcome back on the row. Emails are queued only when POST_INBOX_EMAILS=yes."""
import json, os, re, sys
from datetime import datetime, timezone
import gspread
from google.oauth2.service_account import Credentials

HEADER = ["url", "text", "status", "result", "added_at", "processed_at", "source"]
URL = re.compile(r"https?://(?:[a-z0-9-]+\.)?(?:linkedin\.com|lnkd\.in)/[^\s<>\"')\]]+", re.I)
MAX_PER_RUN = int(os.getenv("INBOX_MAX", "25"))


def tab(sp):
    try:
        return sp.worksheet("post_inbox")
    except gspread.WorksheetNotFound:
        ws = sp.add_worksheet("post_inbox", 500, len(HEADER)); ws.update(range_name="A1", values=[HEADER]); return ws


def add(sp, urls, source="telegram", text=""):
    """Append links to the inbox (skipping ones already there). Returns how many were new."""
    ws = tab(sp)
    have = {m.group(0).rstrip(".,;)").split("?")[0] for c in ws.col_values(1)[1:] for m in [URL.search(c)] if m}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    new = [[u, text, "", "", now, "", source] for u in dict.fromkeys(x.rstrip(".,;)").split("?")[0] for x in urls) if u not in have]
    if new: ws.append_rows(new, value_input_option="RAW", insert_data_option="INSERT_ROWS")
    return len(new)


def main():
    import add_posts
    sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
         scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
    ws = tab(sp)
    seed = URL.findall(os.getenv("SEED_LINKS", ""))
    if seed:
        print("INBOX seeded", add(sp, seed, "manual"))
    rows = ws.get_all_values()
    todo = []
    for i, r in enumerate(rows[1:], start=2):
        r = r + [""] * (len(HEADER) - len(r))
        m = URL.search(r[0])
        if r[2] or not m:
            continue                                           # already handled, or no link (a link is the post's identity)
        todo.append((i, m.group(0).rstrip(".,;)").split("?")[0], r[1]))
    todo = todo[:MAX_PER_RUN]
    print(f"INBOX {len(todo)} new rows to read")
    if not todo:
        return
    posts, by_src = [], {}
    need = [u for _, u, t in todo if len(t) < 80]        # a link with no text: open it
    opened = {x["src"]: x for x in add_posts.read(need)} if need else {}
    for i, u, t in todo:
        if u in opened:
            x = opened[u]
        elif len(t) >= 80:                                                                # text given: no need to open the page
            first = t.strip().split("\n")[0][:45]
            x = {"src": u, "url": u, "title": "", "text": re.sub(r"\s+", " ", t), "author": first if len(first.split()) <= 4 else "", "profile": ""}
        else:
            continue
        x["src"] = f"row{i}"
        posts.append(x); by_src[f"row{i}"] = i
    os.environ.setdefault("LENIENT_ADD", "yes")
    verdicts = add_posts.process(posts, os.getenv("WRITE", "yes") == "yes", len(todo)) or {}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    upd = []
    for i, u, t in todo:
        v = verdicts.get(f"row{i}")
        if v is None:
            status, result = "unreadable", "could not open the post (LinkedIn wall); paste the post text in column B and clear this status"
        elif v[0] == "KEEP":
            status, result = "added", "added to Sheet1"
        else:
            status, result = "skipped", v[1]
        upd.append({"range": f"C{i}:D{i}", "values": [[status, result]]}); upd.append({"range": f"F{i}", "values": [[now]]})
    counts = {s: sum(1 for u in upd if u["range"].startswith("C") and u["values"][0][0] == s) for s in ("added", "skipped", "unreadable")}
    ws.batch_update(upd, value_input_option="RAW")
    print("INBOX", counts)


if __name__ == "__main__":
    main()
