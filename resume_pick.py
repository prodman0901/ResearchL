"""Per-role tailored resume for emails: looks up the role's resume_link in the sheet (by post_url), downloads the PDF once and
returns its path; falls back to the default resume. Only links on this repo's resumes branch are fetched."""
import os, re, tempfile
from datetime import datetime, timezone, timedelta

PREFIX = "https://github.com/" + os.getenv("GITHUB_REPOSITORY", "prodman0901/ResearchL") + "/raw/resumes/r/"
HOLD_HOURS = float(os.getenv("RESUME_HOLD_HOURS", "24"))     # wait this long for a resume that is still being generated


class Picker:
    def __init__(self, spreadsheet, default=None):
        self.default = default or os.getenv("RESUME_PATH", "resume.pdf")
        self.dir = tempfile.mkdtemp()
        self.by_url = {}
        try:
            rows = spreadsheet.sheet1.get_all_values()
            h = rows[0]; ix = {c: i for i, c in enumerate(h)}
            need = ("post_url", "resume_link", "role_type", "text", "source", "scraped_at")
            if all(c in ix for c in need):
                import resume_tailor
                for r in rows[1:]:
                    r = r + [""] * len(h)
                    u = r[ix["post_url"]]
                    if not u:
                        continue
                    want = resume_tailor.wanted(r[ix["role_type"]], r[ix["text"]], r[ix["source"]])
                    self.by_url[u] = (r[ix["resume_link"]].strip(), want, r[ix["scraped_at"]])
        except Exception as e:
            print("[warn] resume lookup failed, default resume will be used:", str(e)[:100])
        self.cache = {}

    def should_hold(self, post_url):
        """True while a resume for this (resume-eligible, recently found) role is still being generated."""
        link, want, scraped = self.by_url.get(post_url, ("", False, ""))
        if link or not want:
            return False
        try:
            t = datetime.strptime(scraped[:16], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
            return datetime.now(timezone.utc) - t < timedelta(hours=HOLD_HOURS)
        except ValueError:
            return False

    def path(self, post_url):
        link = self.by_url.get(post_url, ("",))[0]
        if not link.startswith(PREFIX) or not link.endswith(".pdf"):
            return self.default
        if link in self.cache:
            return self.cache[link]
        p = self.default
        try:
            import requests
            r = requests.get(link, timeout=30)
            if r.ok and r.content[:4] == b"%PDF":
                p = os.path.join(self.dir, re.sub(r"\W+", "_", link[-40:]) + ".pdf")
                open(p, "wb").write(r.content)
        except Exception as e:
            print("[warn] could not fetch the tailored resume, using the default:", str(e)[:80])
        self.cache[link] = p
        return p
