"""Watchdog for resume generation: if product roles are waiting for a resume and no resume run is active, start one.
GitHub often skips scheduled runs, so this is checked from a separate frequent workflow."""
import json, os
from datetime import datetime, timezone, timedelta
import gspread, requests
from google.oauth2.service_account import Credentials
import resume_scope

REPO = os.getenv("GITHUB_REPOSITORY", "prodman0901/ResearchL")
GH = {"Authorization": f"Bearer {os.environ.get('GITHUB_TOKEN', '')}", "Accept": "application/vnd.github+json"}


def main():
    sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
         scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
    rows = sp.sheet1.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
    waiting = 0
    for r in rows[1:]:
        r = r + [""] * len(h)
        if not r[ix["resume_link"]].strip() and r[ix["text"]].strip() and resume_scope.wanted(r[ix["role_type"]], r[ix["text"]], r[ix["source"]]):
            waiting += 1
    runs = requests.get(f"https://api.github.com/repos/{REPO}/actions/workflows/resumes.yml/runs?per_page=3", headers=GH, timeout=30).json().get("workflow_runs", [])
    active = any(r["status"] in ("in_progress", "queued", "pending") for r in runs)
    recent = bool(runs) and datetime.now(timezone.utc) - datetime.strptime(runs[0]["created_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) < timedelta(minutes=40)
    print(f"{waiting} product roles waiting for a resume; resume run active: {active}; started in the last 40 min: {recent}")
    if waiting and not active and not recent:
        r = requests.post(f"https://api.github.com/repos/{REPO}/actions/workflows/resumes.yml/dispatches", headers=GH,
                          json={"ref": "main", "inputs": {"limit": "0"}}, timeout=30)
        print("resume generation started:", r.status_code)


if __name__ == "__main__":
    main()
