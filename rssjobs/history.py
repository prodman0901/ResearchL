"""Durable history in the Google Sheet (the runner's SQLite file is only a cache): tabs 'posts_history' and 'post_jobs', append-only.
Every discovered post is kept with its original text, hiring verdict, type, author and company fields; every job keeps its application route."""
import time

POST_COLS = ["post_id", "url", "author", "author_type", "company", "company_mentioned", "post_type", "is_hiring", "hiring_score", "hashtags", "posted_at", "collected_at", "status", "text"]
JOB_COLS = ["job_id", "post_id", "role", "company", "location", "experience", "skills", "employment_type", "application_method", "application_url", "application_email", "application_instructions", "relevant"]


def _tab(sp, name, cols):
    try:
        ws = sp.worksheet(name)
    except Exception:
        ws = sp.add_worksheet(name, 2000, len(cols)); ws.update(range_name="A1", values=[cols])
    return ws


def export(sp, c):
    try:
        w = _tab(sp, "posts_history", POST_COLS)
        have = set(w.col_values(1))
        rows = c.execute("SELECT post_id,url_original,author,author_type,company,company_mentioned,post_type,is_hiring,hiring_score,hashtags,posted_at,collected_at,status,text FROM posts "
                         "WHERE is_hiring=1 AND post_id IN (SELECT post_id FROM jobs WHERE relevant=1)").fetchall()    # only posts with a role you would apply to
        new = [[str(v)[:3000] if i == 13 else (time.strftime("%Y-%m-%d %H:%M", time.gmtime(v)) if i == 11 else v) for i, v in enumerate(r)] for r in rows if r[0] not in have]
        if new: w.append_rows(new, value_input_option="RAW")
        j = _tab(sp, "post_jobs", JOB_COLS)
        havej = set(j.col_values(1))
        jr = c.execute("SELECT job_id,post_id,role,company,location,experience,skills,employment_type,application_method,application_url,application_email,application_instructions,relevant FROM jobs WHERE relevant=1").fetchall()
        newj = [list(r) for r in jr if r[0] not in havej]
        if newj: j.append_rows(newj, value_input_option="RAW")
        print(f"history: +{len(new)} posts, +{len(newj)} jobs")
    except Exception as e:
        print(f"[warn] history export: {str(e)[:120]}")
