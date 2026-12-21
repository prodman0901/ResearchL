"""Fill Google Forms that recruiters ask you to fill (and any docs.google.com/forms / forms.gle link you give).
Answers come from the same place as job applications: formfill.qa (your standing answers + built-in rules) and the profile fields (name, email, phone, CTC, notice...).
Never invents: a REQUIRED question with no known answer, a file upload or a Google sign-in wall stops the form (nothing is submitted) and the question goes to you on Telegram.
Links come from the command line / LINKS, and from replies in tab reply_drafts that contain a form link and still say 'needs you'. Outcomes: tab form_fills. Logs hold counts and question labels only."""
import json, os, re, sys, time
import gspread
from google.oauth2.service_account import Credentials

LINK = re.compile(r"https?://(?:docs\.google\.com/forms/[^\s<>\")']+|forms\.gle/[A-Za-z0-9]+)", re.I)
TAB, HEAD = "form_fills", ["url", "company", "status", "filled", "unknown_required", "time"]
APPLY = os.getenv("APPLY", "yes") == "yes"


def answer_for(label, who):
    import formfill
    a = formfill.qa(label, who)
    if a == "__why__":
        return formfill.why_answer(who, label)
    if a:
        return a
    for pat, key in formfill.FIELDS:
        if re.search(pat, label, re.I) and who.get(key):
            return str(who[key])
    return None


def fill_one(page, who):
    """-> (status, filled, unknown_required[]) ; submits only when APPLY and nothing required is unknown."""
    import formfill
    filled, unknown = 0, []
    for step in range(12):                                                  # multi-page forms: fill, Next, fill ... Submit
        page.wait_for_timeout(1500)
        if re.search(r"sign in to (continue|your google)|accounts\\.google\\.com", page.url) or page.query_selector('input[type=email][autocomplete=username]'):
            return "needs Google sign-in", filled, unknown
        if page.query_selector('div[role=listitem]') is None:
            body = page.inner_text("body")[:400]
            return ("submitted" if re.search(r"response has been recorded|your response was recorded", body, re.I) else "no questions found"), filled, unknown
        for it in page.query_selector_all('div[role=listitem]'):
            h = it.query_selector('div[role=heading]')
            if not h: continue
            raw = (h.inner_text() or "").strip()
            label = re.sub(r"\\s*\\*\\s*$", "", raw.replace("\\n", " ")).strip()
            required = raw.rstrip().endswith("*") or bool(it.query_selector('[aria-required=true]'))
            if it.query_selector('div[role=button]:has-text("Add file"), [aria-label*="Add file"]'):
                if required: unknown.append(label + " (file upload)")
                continue
            ans = answer_for(label, who)
            txt = it.query_selector('input[type=text], input[type=email], input[type=url], input[type=tel], input[type=number], textarea')
            radios, checks, lst = it.query_selector_all('div[role=radio]'), it.query_selector_all('div[role=checkbox]'), it.query_selector('div[role=listbox]')
            if not ans:
                if required: unknown.append(label)
                continue
            try:
                if txt:
                    txt.fill(ans if not ans.startswith("__") else "Yes"); filled += 1
                elif radios or checks:
                    opts = radios or checks
                    names = [(o.get_attribute("data-value") or o.get_attribute("aria-label") or o.inner_text() or "").strip() for o in opts]
                    i = formfill._match(names, ans)
                    if i < 0 and ans.lower() in ("yes", "no"):
                        i = next((k for k, n in enumerate(names) if n.lower().startswith(ans.lower())), -1)
                    if i >= 0:
                        opts[i].click(); filled += 1
                    elif required: unknown.append(label + " (no matching option)")
                elif lst:
                    lst.click(); page.wait_for_timeout(500)
                    ops = page.query_selector_all('div[role=option]')
                    names = [(o.get_attribute("data-value") or o.inner_text() or "").strip() for o in ops]
                    i = formfill._match(names, ans)
                    if i >= 0: ops[i].click(); filled += 1
                    elif required: unknown.append(label + " (no matching option)")
                    page.keyboard.press("Escape")
            except Exception:
                if required: unknown.append(label)
        if unknown:
            return "needs you: answers missing", filled, unknown
        nxt = page.query_selector('div[role=button]:has-text("Next")')
        sub = page.query_selector('div[role=button]:has-text("Submit")')
        if nxt and not sub:
            nxt.click(); continue
        if sub:
            if not APPLY:
                return "preview (not submitted)", filled, unknown
            sub.click(); page.wait_for_timeout(3500)
            body = page.inner_text("body")[:400]
            return ("submitted" if re.search(r"response has been recorded|your response was recorded|submitted", body, re.I) else "submit clicked, no confirmation seen"), filled, unknown
    return "too many pages", filled, unknown


def main():
    from playwright.sync_api import sync_playwright
    import formfill, tg_questions
    sp = gspread.authorize(Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),
         scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(os.environ["GOOGLE_SHEET_ID"])
    try:
        tab = sp.worksheet(TAB)
    except gspread.WorksheetNotFound:
        tab = sp.add_worksheet(TAB, 1000, len(HEAD)); tab.update(range_name="A1", values=[HEAD])
    tg_questions.load_answers(sp)
    done = {r[0] for r in tab.get_all_values()[1:] if r and r[2] in ("submitted",)}
    todo = []                                                                   # (url, company)
    for u in LINK.findall(os.getenv("LINKS", "") + " " + " ".join(sys.argv[1:])): todo.append((u, "shared by you"))
    try:
        dv = sp.worksheet("reply_drafts").get_all_values(); h = dv[0]; ix = {c: i for i, c in enumerate(h)}
        for r in dv[1:]:
            r = r + [""] * len(h)
            if "needs you" in r[ix["status"]] or r[ix["status"]].startswith("draft"):
                for u in LINK.findall(r[ix["their_reply"]]): todo.append((u, (r[ix["company"]] or r[ix["from"]].split("@")[-1])[:40]))
    except Exception as e:
        print(f"FORMS reply_drafts unreadable: {type(e).__name__}")
    seen, todo = set(), [(u.rstrip(".,)"), c) for u, c in todo]
    todo = [(u, c) for u, c in todo if not (u in seen or seen.add(u)) and u not in done][:int(os.getenv("FORMS_MAX", "10"))]
    print(f"FORMS {len(todo)} form links to fill (apply={APPLY})")
    if not todo: return
    who = formfill.me(); out, ask = [], {}
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context(locale="en-IN")
        for u, c in todo:
            pg = ctx.new_page()
            try:
                pg.goto(u, timeout=45000, wait_until="domcontentloaded")
                status, filled, unk = fill_one(pg, dict(who, company_applied=c if c != "shared by you" else ""))
            except Exception as e:
                status, filled, unk = f"error {type(e).__name__}", 0, []
            finally:
                pg.close()
            print(f"FORMS | {c} | {status} | {filled} answered | unknown required: {'; '.join(unk)[:200] or '-'}")
            out.append([u, c, status, filled, "; ".join(unk)[:300], time.strftime("%Y-%m-%d %H:%M", time.gmtime())])
            for q in unk: ask.setdefault(re.sub(r" \\(.*\\)$", "", q), set()).add(c)
        b.close()
    tab.append_rows(out, value_input_option="RAW", insert_data_option="INSERT_ROWS")
    if ask and APPLY:
        print(f"FORMS {tg_questions.register(sp, ask)} question(s) sent to you on Telegram; the form is retried after you answer")


if __name__ == "__main__":
    main()
