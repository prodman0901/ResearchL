"""Watchdog: makes sure every daily job really ran. GitHub's own cron is the first layer; this runs every 15 minutes (also on cron) and starts
whatever is missing or failed (max MAX_RETRIES per workflow per IST day), then re-enables any workflow GitHub switched off for inactivity.
Needs GH_TOKEN (the workflow's token, actions: write) and GITHUB_REPOSITORY. Times are IST."""
import json, os, sys, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

REPO, TOKEN = os.environ["GITHUB_REPOSITORY"], os.environ["GH_TOKEN"]
IST = timezone(timedelta(hours=5, minutes=30))
MAX_RETRIES = int(os.getenv("WATCHDOG_MAX_RETRIES", "4"))
LIVE = ("queued", "in_progress", "waiting", "requested", "pending")
BAD = ("failure", "cancelled", "timed_out", "startup_failure")


def api(path, method="GET", data=None):
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/{path}", method=method,
                                 data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read().decode()
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        print(f"[warn] {method} {path}: {e.code} {e.read().decode()[:150]}")
        return None


def runs_since(wf, since):
    q = urllib.parse.quote(">=" + since.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    d = api(f"actions/workflows/{wf}/runs?per_page=50&created={q}") or {}
    return d.get("workflow_runs", [])


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def ensure(wf, since, due_after, now, good, inputs=None, min_gap_min=20):
    """since: run must exist at/after this time; due_after: only act once now is past this; good(run) says whether a run counts as done/in progress."""
    if now < due_after:
        return f"{wf}: not due yet"
    runs = runs_since(wf, since)
    if any(good(r) for r in runs):
        return f"{wf}: ok ({len(runs)} run(s) since {since.strftime('%H:%M')} IST)"
    bad = [r for r in runs if r["status"] == "completed" and r["conclusion"] in BAD]
    if len(bad) >= MAX_RETRIES:
        return f"{wf}: MISSING, {len(bad)} failed attempts today, giving up until tomorrow (check Actions billing / logs)"
    if runs and now - ts(max(r["created_at"] for r in runs)).astimezone(IST) < timedelta(minutes=min_gap_min):
        return f"{wf}: last attempt is recent, waiting"
    r = api(f"actions/workflows/{wf}/dispatches", "POST", {"ref": "main", **({"inputs": inputs} if inputs else {})})
    return f"{wf}: MISSING or failed -> dispatched" + (" (dispatch refused)" if r is None else "")


def collect_ok(r):
    if r["status"] in LIVE:
        return True
    if r["conclusion"] != "success":
        return False
    jobs = (api(f"actions/runs/{r['id']}/jobs") or {}).get("jobs", [])
    return any(j["name"] == "tenders" and j["conclusion"] == "success" for j in jobs)


def main():
    now = datetime.now(IST)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    at = lambda h, m=0: day + timedelta(hours=h, minutes=m)
    ok = lambda r: r["status"] in LIVE or r["conclusion"] == "success"
    out = []
    out.append(ensure("daily.yml", at(0, 1), at(0, 20), now, ok))                                  # job search once after 00:01 IST
    out.append(ensure("digest.yml", at(8), at(8, 25), now, ok))                                     # digest email at 08:00 IST
    out.append(ensure("devleads.yml", at(9, 10), at(9, 40), now, collect_ok, {"mode": "collect"}))  # dev-lead collection once after 09:10 IST
    if 8 <= now.hour < 21 and now >= at(8, 10):                                                     # sending: a run in the last 35 minutes, 08:00-21:00 IST
        out.append(ensure("send.yml", now - timedelta(minutes=35), at(8, 10), now, ok, min_gap_min=10))
    if now.weekday() < 5 and at(8, 50) <= now < at(21):                                              # dev-lead emails (weekdays 08:50-21:00 IST): a run in the last 70 minutes
        out.append(ensure("devleads.yml", now - timedelta(minutes=70), at(8, 50), now, ok, {"mode": "send"}, min_gap_min=15))
    out.append(ensure("sent-dump.yml", at(21), at(21, 10), now, ok))                                 # daily per-account report, after 21:00 IST
    out.append(ensure("apply-batch.yml", now - timedelta(minutes=250), day, now, ok, min_gap_min=30))  # auto-apply runs every 4 hours
    out.append(ensure("post-hunt.yml", now - timedelta(minutes=40), day, now, ok, min_gap_min=15))   # LinkedIn post hunt: a run in the last 40 minutes, all day
    out.append(ensure("apify-posts.yml", now - timedelta(minutes=200), day, now, ok, min_gap_min=30))    # Apify LinkedIn PM-post search: a run in the last 3h20m, all day
    out.append(ensure("dev-hunt.yml", now - timedelta(minutes=80), day, now, ok, min_gap_min=20))      # dev-lead LinkedIn hunt: a run in the last 80 minutes, all day
    # GitHub switches scheduled workflows off after 60 days without repo activity: switch them back on
    for w in (api("actions/workflows") or {}).get("workflows", []):
        if w["state"] != "active" and w["path"].endswith(".yml") and w["state"].startswith("disabled_inactivity"):
            api(f"actions/workflows/{w['id']}/enable", "PUT")
            out.append(f"{w['path']}: was disabled for inactivity -> re-enabled")
    print(f"watchdog {now.strftime('%d %b %H:%M')} IST")
    for o in out:
        print(" ", o)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a").write("\n".join(f"- {o}" for o in out) + "\n")


if __name__ == "__main__":
    main()
