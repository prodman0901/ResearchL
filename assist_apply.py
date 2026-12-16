"""Assisted apply, on YOUR computer. Opens each role from assisted_apply.csv in a visible browser, fills your standard details
and resume, then waits: you answer any questions, solve any captcha and click Submit yourself, then press Enter for the next one.
  pip install playwright && playwright install chromium
  MY_NAME="Your Name" SMTP_USER=you@gmail.com MY_PHONE=... MY_LINKEDIN=... RESUME_PATH=resume.pdf python assist_apply.py assisted_apply.csv"""
import csv, sys
import formfill

def main(path):
    from playwright.sync_api import sync_playwright
    rows = list(csv.DictReader(open(path)))
    who = formfill.me()
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=False)
        ctx = b.new_context()
        for i, r in enumerate(rows, 1):
            link = r.get("link") or ""
            if not link.startswith("http"):
                continue
            print(f"[{i}/{len(rows)}] {r.get('company')} | {r.get('role')} | {r.get('why not auto')}\n   {link}")
            pg = ctx.new_page()
            try:
                pg.goto(formfill.apply_url(link), wait_until="domcontentloaded", timeout=45000); pg.wait_for_timeout(3000)
                who_r = who
                if (r.get("resume") or "").startswith("https://github.com/"):          # this role's own tailored resume
                    import requests, tempfile, os
                    p = os.path.join(tempfile.gettempdir(), "assist_" + r["resume"].split("/")[-2] + ".pdf")
                    if not os.path.exists(p):
                        open(p, "wb").write(requests.get(r["resume"], timeout=30).content)
                    who_r = dict(who, resume=p)
                filled, missing = formfill.fill(pg, who_r)
                print("   filled:", ", ".join(dict.fromkeys(filled)) or "nothing", "| still needed:", "; ".join(missing[:5]) or "-")
            except Exception as e:
                print("   could not open the form automatically:", str(e)[:80])
            if input("   Submit it yourself, then press Enter for the next (s = skip, q = quit): ").strip().lower() == "q":
                break
            pg.close()
        b.close()

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "assisted_apply.csv")
