"""Daily learner for auto-apply: reads apply_log and works out, per site, what worked and what did not.
Writes two tabs the next batch uses / you can read:
  apply_learnings  host | attempts | applied | success% | top failure | action   (action: prefer / try / pause / retry-later)
  question_gaps    question | times | note                                       (screening questions that stopped forms: candidates for new standing answers)
apply.py reads apply_learnings: it tries hosts that work first and pauses hosts that never work for reasons it cannot fix
(no form / captcha / no employer link) for 14 days, so the attempt budget goes where applications actually go through.
Sends one short Telegram summary per day."""
import collections, json, os, re
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse
import gspread
from google.oauth2.service_account import Credentials
import notify
from apply_watch import cat

HOST_H = ["host", "attempts", "applied", "success_pct", "top_failure", "last_attempt", "action"]
Q_H = ["question", "times", "note"]
HARD = {"no_form", "captcha", "no_link"}          # failures a code fix on our side cannot change quickly


def host_of(link):
    h = urlparse(link).netloc.lower()
    return re.sub(r"^(www\.|jobs\.|careers\.|job-boards\.|boards\.|apply\.)", "", h)


def learn(rows, today):
    by = collections.defaultdict(lambda: {"n": 0, "ok": 0, "why": collections.Counter(), "last": ""})
    gaps = collections.Counter()
    for r in rows:
        if len(r) < 6 or r[4] == "dry-run ok": continue          # test runs (nothing submitted) say nothing about what works
        h = host_of(r[3]); c = cat(r[4], r[5])
        d = by[h]; d["n"] += 1; d["ok"] += c == "applied"; d["why"][c] += 1; d["last"] = max(d["last"], r[0][:10])
        if c == "questions":
            q = re.sub(r"\s+", " ", re.sub(r"<[^>]*>|question_\d+\S*|[*]", "", r[5].split("needs answers:")[-1]).split(";")[0]).strip().lower()[:70]
            if q: gaps[q] += 1
    out = []
    for h, d in by.items():
        top = d["why"].most_common(2)
        top_fail = next((k for k, _ in top if k != "applied"), "")
        pct = round(100 * d["ok"] / d["n"])
        if d["ok"] >= 1 and pct >= 20: action = "prefer"
        elif d["n"] >= 6 and d["ok"] == 0 and top_fail in HARD and d["last"] >= (today - timedelta(days=14)).strftime("%Y-%m-%d"): action = "pause"
        elif d["n"] >= 6 and d["ok"] == 0: action = "retry-later"
        else: action = "try"
        out.append([h, d["n"], d["ok"], pct, top_fail, d["last"], action])
    out.sort(key=lambda x: (-x[3], -x[1]))
    return out, gaps


def write(sp, name, header, rows):
    try:
        t = sp.worksheet(name); t.clear()
    except Exception:
        t = sp.add_worksheet(name, max(len(rows) + 50, 200), len(header))
    t.update(range_name="A1", values=[header] + rows, value_input_option="RAW")


def main():
    sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
         scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
    today = datetime.now(timezone.utc)
    log = sp.worksheet("apply_log").get_all_values()[1:]
    hosts, gaps = learn(log, today)
    write(sp, "apply_learnings", HOST_H, hosts[:600])
    qrows = [[q, n, "add a standing answer (formfill.qa) if it is safe to answer the same way everywhere"] for q, n in gaps.most_common(40)]
    write(sp, "question_gaps", Q_H, qrows)
    ok = sum(h[2] for h in hosts); n = sum(h[1] for h in hosts)
    best = [f"{h[0]} ({h[2]}/{h[1]})" for h in hosts if h[2]][:5]
    paused = sum(1 for h in hosts if h[6] == "pause")
    print(f"learned from {n} attempts: {ok} applied; {len(hosts)} sites; {paused} paused; best: {best}; top gaps: {gaps.most_common(3)}")
    msg = [f"Daily apply learning: {ok} applied of {n} attempts so far.", f"Working best: {', '.join(best) or 'nothing yet'}.",
           f"Paused for 14 days (always fail, not fixable): {paused} sites."]
    if gaps:
        msg.append("Questions stopping most forms: " + "; ".join(f"{q} ({k})" for q, k in gaps.most_common(3)))
    notify.send("\n".join(msg))


if __name__ == "__main__":
    main()
