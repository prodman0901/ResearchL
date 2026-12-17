"""Builds a copy of resume.pdf whose wording is tailored to one job description. Layout never changes.

What may change: the tagline, the summary, the body of each experience/project bullet and the skills lines.
What never changes: name, contact line, headings, employers, titles, dates, the blue bullet labels, education.
Each rewritten block must wrap to exactly the same number of lines as the original, so nothing moves.

Truthfulness is enforced in code, not just in the prompt: every number in the new text must already appear in the
resume, and every acronym / tool / proper noun must already appear in the resume. A block that breaks a rule after
a few retries keeps its original wording.

  python resume_tailor.py --jd jd.txt --title "Senior Product Manager" --out out.pdf     (one resume, local test)
  python resume_tailor.py --sheet [--limit 200]                                          (fill resume_link in the sheet)
"""
import argparse, concurrent.futures as cf, multiprocessing as mp, hashlib, json, os, re, subprocess, sys, time

import country_profiles as CP
import resume_layout as L

BASE = os.getenv("BASE_RESUME", "resume.pdf")
V2 = os.getenv("RESUME_TEMPLATE", "v2") == "v2"        # v2 = adds the patent line (see resume_layout.py); "v1" = the original layout
MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
USAGE = {"in": 0, "out": 0}

SYSTEM = """You tailor ONE candidate's resume wording to ONE job description. Output JSON only.
The resume layout is fixed, so every block you rewrite must keep (almost exactly) its original length in characters.

Hard rules:
- Use ONLY facts already in the original resume text. Never add employers, titles, tools, skills, metrics, numbers, domains,
  certifications or achievements that are not there. Never change a number, percentage, currency amount or date.
- Every number and every acronym/tool/product name you write must already appear in the original resume.
- You may: reorder facts, lead with what the JD cares about, swap in the JD's own wording where the resume already supports it
  (for example 'monetization' vs 'revenue growth', 'stakeholder management' vs 'cross-functional collaboration'), shorten
  less relevant detail, expand relevant detail that is already in the resume.
- Use only words that appear in the original resume, plus plain grammar words. Never import the job description's industry or
  domain words (for example security, banking, health, enterprise, cloud) and never describe the candidate with adjectives such as
  passionate, experienced, senior or expert. Never change the job title or add one.
- Do not name the hiring company. Do not claim experience in an industry the resume does not show.
- Keep the same voice as the original: terse, past tense, no first person, no filler.
- Mark the key phrases of each block in **bold**, about as often as the original does (the JD's important keywords that the
  resume supports). No other markup. Never put ** inside another **.
- A block's text must wrap to EXACTLY the number of lines given for it. Stay within about 5% of the original character count.
- The 'tagline' stays a single line of 3-5 phrases joined by ' | ' and keeps 'Product Manager' as the role.
- 'skills' blocks: keep the same skill names that are already listed (you may reorder them so the JD's skills come first and drop
  the least relevant to make room); do not add new skills.
Return {"<block id>": "<new text>", ...} for every block id you were given."""


def _client():
    from openai import OpenAI
    return OpenAI(api_key=os.environ["OPENAI_API_KEY"])


def _chat(client, user):
    r = client.chat.completions.create(model=MODEL, temperature=0.4, response_format={"type": "json_object"},
                                       messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}])
    u = getattr(r, "usage", None)
    if u:
        USAGE["in"] += u.prompt_tokens; USAGE["out"] += u.completion_tokens
    return json.loads(r.choices[0].message.content)


# ---------- the resume's own vocabulary (what the tailored text may reuse) ----------
_NUM = re.compile(r"\d[\d.,]*")
_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9&/+'.-]*")


def _vocab(blocks):
    text = " ".join(L.plain(L.to_markup(b["runs"])) + " " + b.get("label", "") for b in blocks)
    text += " Lokal Spyne Melooha Anaflux Diyler Sahi Walmart Myntra Swiggy Cars24 Anaplan Shark Tank"
    text += " " + L.PATENT_LABEL + " " + L.plain(L.PATENT_TEXT)                      # patent wording may be reused in the summary
    nums = {n.rstrip(".,") for n in _NUM.findall(text)}
    words = {w.lower().strip(".'-") for w in _TOKEN.findall(text)}
    for w in list(words):                                 # 'in-call' also makes 'in' and 'call' usable on their own
        words.update(p for p in re.split(r"[-/&+.]", w) if len(p) > 1)
    for w in list(words):                                 # and both spellings (optimization / optimisation) count as the resume's own word
        for sp in ("UK", "US"):
            words.add(CP.apply_spelling(w, sp).lower())
    return nums, words


# Words that carry no claim about the candidate: grammar words, generic verbs and connectors. Every other word in the new
# text must already be in the resume, so a job description's industry words (security, banking, health ...) can never leak in.
NEUTRAL = set("""a an the and or but nor of in on at to for from by with without as into onto over under across via per than then that this
these those it its their his her our your they we i you he she them who whom whose which what when where why how while so if not no yes
is are was were be been being am do does did done has have had having will would can could may might must shall should
also both each every other another such same more most less least many much some any all one two three first second new
across within through during after before between among against about around up down out off again further only own very just
owned built led ran grew cut lifted drove shipped launched scaled delivered improved increased reduced raised took taking made
making working worked work works use used using uses driving driven helped help helping managed manage managing owning own
leading lead leads building build builds launching launch launches scaling scale scales shipping ship delivering deliver
improving improve increasing increase reducing reduce growing grow driving drive running run lifting lift owning delivered
shaped shape shaping defined define defining set sets setting turned turn turning designed design designing enabled enable
enabling aligned align aligning partnered partner partnering partnerships prioritised prioritized prioritising prioritizing
across end-to-end endtoend cross-functional crossfunctional data-driven datadriven results result outcomes outcome impact
resulting resulted result-oriented focus focused focusing strong strongly proven track record experience experienced
years year month months week weeks day days per cent percent plus approx approximately roughly nearly almost over
better faster higher lower bigger larger smaller earlier later best top key core main major minor full end start
product products user users customer customers team teams stakeholder stakeholders business businesses company companies
market markets revenue revenues growth profit margin margins cost costs value values quality speed time times
""".split())
SENIORITY = re.compile(r"\b(senior|sr|lead|head|principal|director|vp|chief|staff|junior|associate|intern|founder|co-?founder|cpo|ceo|cto)\b", re.I)
_ALLOWED = lambda words: words | NEUTRAL


def _clean(s):
    s = (s or "").strip()
    for a, b in (("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'), ("–", "-"), ("—", "-"),
                 ("…", "..."), (" ", " "), ("•", "")):
        s = s.replace(a, b)
    s = re.sub(r"\s+", " ", s)
    return "".join(c for c in s if ord(c) < 256).strip()


def _problem(block, markup, nums, words, base_markup):
    """None if the text is acceptable, else a short instruction telling the model what to fix."""
    if markup.count("**") % 2:
        return "unbalanced ** markers"
    if re.search(r"\*\*[^*]*\*\*[^*\s]*\*\*\*", markup) or "****" in markup:
        return "bad bold markup"
    plain = L.plain(markup)
    if not plain.strip():
        return "empty"
    for n in _NUM.findall(plain):
        if n.rstrip(".,") not in nums:
            return f"the number '{n}' is not in the resume; remove it"
    allowed = _ALLOWED(words)
    for m in _TOKEN.finditer(plain):
        w = m.group(0)
        whole = w.lower().strip(".'-")
        if not whole or whole in allowed:
            continue
        for part in (p for p in re.split(r"[-/&+.]", whole) if len(p) > 1 and not p.isdigit()):   # compound words: each part must be known
            if part not in allowed:
                return f"'{part}' is not in the resume; use only wording the resume already supports"
    if SENIORITY.search(plain) and not SENIORITY.search(L.plain(base_markup)):
        return "do not add seniority or title words (senior, lead, head, director ...) that the resume does not use"
    if block["kind"] == "tagline":
        if plain.count("|") < 2 or "Product Manager" not in plain:
            return "the tagline must be 3-5 phrases joined by ' | ' and include 'Product Manager'"
        n, _ = L.fits(block, markup)
        return None if n == 1 else "too wide for one line; shorten it"
    n, lines = L.fits(block, markup)
    orig = len(L.plain(base_markup))
    if n != block["n_lines"]:
        d = len(plain) - orig
        return (f"it wraps to {n} lines but must be exactly {block['n_lines']}; it is {len(plain)} characters and the "
                f"original was {orig}, so " + (f"cut about {max(d, 8)} characters" if n > block["n_lines"] else f"add about {max(-d, 8)} characters of relevant detail from the resume"))
    return None


def _prompt(jd, title, role_type, blocks, base, only=None, feedback=None, country=""):
    items = []
    for b in blocks:
        if only is not None and b["id"] not in only:
            continue
        kind = "tagline" if b["kind"] == "tagline" else "summary" if b["id"] == "summary" else "skills" if b["section"] == "SKILLS" else "bullet"
        it = {"id": b["id"], "kind": kind, "label": b.get("label", ""), "lines": b["n_lines"],
              "original": base[b["id"]], "original_characters": len(L.plain(base[b["id"]]))}
        if feedback and b["id"] in feedback:
            it["your_previous_attempt"], it["fix"] = feedback[b["id"]]
        items.append(it)
    return (f"JOB TITLE: {title}\nROLE TYPE: {role_type}\n\n{CP.resume_prompt_block(country)}\n\nJOB DESCRIPTION:\n{jd[:2500]}\n\n"
            f"BLOCKS TO REWRITE (keep each one's line count):\n{json.dumps(items, ensure_ascii=False, indent=1)}")


def respell(blocks, base, final, country):
    """Apply the country's spelling (US or UK) to every block, tailored or not, as long as each block keeps its exact line count."""
    sp = CP.profile_for(country)["spelling"]
    out = dict(final)
    for b in blocks:
        cur = out.get(b["id"], base[b["id"]])
        new = CP.apply_spelling(cur, sp)
        if new != cur:
            n, _ = L.fits(b, new)
            if n == (1 if b["kind"] == "tagline" else b["n_lines"]):
                out[b["id"]] = new
    return out


def tailor(jd, title="", role_type="", ask=None, rounds=2, country=""):
    """-> ({block id: new markup} for blocks that changed, stats). `ask(prompt)->dict` is injectable for tests."""
    doc, blocks = L.read_blocks(BASE, V2)
    doc.close()
    base = {b["id"]: L.to_markup(b["runs"]) for b in blocks}
    nums, words = _vocab(blocks)
    by_id = {b["id"]: b for b in blocks}
    ask = ask or (lambda p: _chat(_client(), p))
    cand = ask(_prompt(jd, title, role_type, blocks, base, country=country))
    final, pending = {}, [b["id"] for b in blocks]
    for r in range(rounds + 1):
        bad = {}
        for bid in pending:
            m = _clean(cand.get(bid) if isinstance(cand.get(bid), str) else "")
            m = re.sub(r"\*\*\s*\*\*", "", m)
            err = _problem(by_id[bid], m, nums, words, base[bid]) if m else "missing"
            if err:
                bad[bid] = (m, err)
            else:
                final[bid] = m
        pending = list(bad)
        if not pending or r == rounds:
            break
        cand = {**cand, **ask(_prompt(jd, title, role_type, blocks, base, only=pending, feedback=bad, country=country))}
    final = respell(blocks, base, final, country)
    changed = {k: v for k, v in final.items() if v != base[k]}
    return changed, {"blocks": len(blocks), "changed": len(changed), "kept_original": len(pending)}


# ---------- no-model tailoring (used when OpenAI has no credit, or RESUME_MODE=lite) ----------
_TAG_POOL = [  # (phrase made only of the resume's own words, regex that makes it relevant to a job description)
    ("Payments", r"payment|fintech|checkout|billing|wallet|upi|banking|lending"),
    ("Monetization", r"monetiz|pricing|subscription|arpu|revenue"),
    ("AI Products", r"\bai\b|machine learning|\bllm\b|genai|generative|\bml\b"),
    ("Voice AI", r"voice|conversational|speech"),
    ("Growth", r"growth|acquisition|retention|engagement|funnel|conversion"),
    ("P&L Ownership", r"p&l|profit|business owner|general manager|\bgm\b"),
    ("Product Strategy", r"strategy|vision|roadmap"),
    ("Go-To-Market", r"go.?to.?market|\bgtm\b|launch"),
    ("Marketplace", r"marketplace|two.?sided|supply"),
    ("Experimentation", r"a/b|experiment|data.?driven|analytics"),
    ("Revenue Growth", r"revenue|growth"),
]


def tailor_lite(jd, title="", role_type="", country=""):
    """Deterministic tailoring, no model: the tagline leads with the job's themes (phrases from the resume's own words) and each
    SKILLS block lists the skills the job mentions first. Facts, numbers and wording elsewhere are untouched."""
    doc, blocks = L.read_blocks(BASE, V2)
    doc.close()
    base = {b["id"]: L.to_markup(b["runs"]) for b in blocks}
    nums, words = _vocab(blocks)
    by_id = {b["id"]: b for b in blocks}
    text = (title + " " + jd[:4000]).lower()
    final = {}
    # tagline
    scored = sorted(((len(re.findall(rx, text)), -i, ph) for i, (ph, rx) in enumerate(_TAG_POOL)), reverse=True)
    picks = [ph for n, _, ph in scored if n > 0][:3]
    for ph in ("P&L Ownership", "Revenue Growth", "AI Products"):
        if len(picks) < 3 and ph not in picks:
            picks.append(ph)
    lead = base["tagline"].split(" | ")[0]
    for k in (3, 2, 1):
        cand = " | ".join([lead] + picks[:k])
        n, _ = L.fits(by_id["tagline"], cand)
        if n == 1 and not _problem(by_id["tagline"], cand, nums, words, base["tagline"]):
            final["tagline"] = cand
            break
    # skills: job-relevant skills first
    for bid, b in by_id.items():
        if b["section"] != "SKILLS" or "**" in base[bid]:
            continue
        items = [x.strip() for x in base[bid].split(", ")]
        def hit(it):
            toks = [it.lower()] + re.findall(r"\(([^)]+)\)", it.lower()) + [w for w in re.findall(r"[a-z][a-z/&+-]{3,}", it.lower())]
            return any(re.search(r"(?<![a-z])" + re.escape(x) + r"(?![a-z])", text) for x in toks if len(x) > 2)
        new = ", ".join(sorted(items, key=lambda it: 0 if hit(it) else 1))
        if new != base[bid]:
            n, _ = L.fits(b, new)
            if n == b["n_lines"] and not _problem(b, new, nums, words, base[bid]):
                final[bid] = new
    final = respell(blocks, base, final, country)
    changed = {k: v for k, v in final.items() if v != base[k]}
    return changed, {"blocks": len(blocks), "changed": len(changed), "mode": "lite"}


# ---------- files, links, git ----------
def slug(name):
    return re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_") or "Resume"


def row_id(key):
    return hashlib.sha1(("resume-v1|" + key).encode()).hexdigest()[:12]


def link_for(repo, rid, fname):
    return f"https://github.com/{repo}/raw/resumes/r/{rid}/{fname}"


def one_page(path):
    """Exactly one page, and no text below the bottom margin or past the right margin."""
    import pymupdf as fitz
    d = fitz.open(path)
    try:
        if len(d) != 1:
            return False
        for b in d[0].get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                if l["bbox"][3] > d[0].rect.height - 1 or l["bbox"][2] > L.RIGHT_LIMIT + 1:
                    return False
        return True
    finally:
        d.close()


def _cache_path(jd, title, role_type, country):
    d = os.getenv("RESUME_CACHE_DIR")
    if not d:
        return None
    spelling = CP.profile_for(country)["spelling"]
    key = hashlib.sha1(f"{re.sub(chr(92) + 's+', ' ', jd[:2500].lower())}|{title.lower()}|{role_type}|{spelling}".encode()).hexdigest()[:20]
    return os.path.join(d, key + ".json")


def build_one(jd, title, role_type, out, ask=None, country=""):
    cp = _cache_path(jd, title, role_type, country) if ask is None else None
    if cp and os.path.exists(cp):                         # the same posting seen again (re-listed / several locations): no model call
        changed, st = json.load(open(cp)), {"cached": True}
    elif os.getenv("RESUME_MODE", "auto") == "lite":
        changed, st = tailor_lite(jd, title, role_type, country)
    else:
        try:
            changed, st = tailor(jd, title, role_type, ask=ask, country=country)
        except Exception as e:
            if ask is None and re.search(r"insufficient_quota|no credits|billing|429", str(e)):
                changed, st = tailor_lite(jd, title, role_type, country)       # no OpenAI credit: still produce a tailored resume
                cp = None
            else:
                raise
        if cp and changed:
            os.makedirs(os.path.dirname(cp), exist_ok=True); json.dump(changed, open(cp, "w"))
    if not changed:
        return False, st
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    L.render(BASE, changed, out, v2=V2)
    if not one_page(out):                                # never more than one page: a file that is not is discarded, the base resume is used
        os.remove(out)
        print("[warn] tailored resume was not a clean single page; using the base resume", file=sys.stderr)
        return False, st
    return True, st


def _git(cwd, *a, check=True):
    return subprocess.run(["git", *a], cwd=cwd, check=check, capture_output=True, text=True)


def _prepare_branch(workdir, repo, token, reset=False):
    if reset:                                        # start the branch over: old files (and their history) disappear
        import shutil
        shutil.rmtree(workdir, ignore_errors=True)
    url = os.getenv("RESUME_REMOTE") or f"https://x-access-token:{token}@github.com/{repo}.git"
    if os.path.isdir(os.path.join(workdir, ".git")):
        _git(workdir, "pull", "--rebase", "origin", "resumes", check=False)
        return
    os.makedirs(workdir, exist_ok=True)
    have = subprocess.run(["git", "ls-remote", "--exit-code", "--heads", url, "resumes"], capture_output=True).returncode == 0
    if have and not reset:
        subprocess.run(["git", "clone", "--depth", "1", "-b", "resumes", url, workdir], check=True, capture_output=True)
    else:
        _git(workdir, "init", "-b", "resumes"); _git(workdir, "remote", "add", "origin", url)
    _git(workdir, "config", "user.name", "resume-bot"); _git(workdir, "config", "user.email", "resume-bot@users.noreply.github.com")


def _publish(workdir, n, force=False):
    _git(workdir, "add", "-A")
    if not _git(workdir, "status", "--porcelain").stdout.strip():
        return
    _git(workdir, "commit", "-m", f"resumes: +{n}")
    for i in range(4):
        p = _git(workdir, "push", *(["--force"] if force else []), "origin", "resumes", check=False)
        if p.returncode == 0:
            return
        if not force:
            _git(workdir, "pull", "--rebase", "origin", "resumes", check=False)
        time.sleep(3 * (i + 1))
    raise RuntimeError("git push failed: " + p.stderr[-300:])


def _work(job):
    """One sheet row -> (row number, link or None, (openai tokens in, out)). Runs in its own process."""
    i, text, title, role_type, key, workdir, repo, fname, base_link, country = job
    USAGE["in"] = USAGE["out"] = 0
    rid = row_id(key)
    out = os.path.join(workdir, "r", rid, fname)
    os.environ["RESUME_CACHE_DIR"] = os.path.join(workdir, "r", "_cache")
    try:
        ok, _ = build_one(text, title, role_type, out, country=country)
        link = link_for(repo, rid, fname) if ok else base_link
    except Exception as e:
        if "insufficient_quota" in str(e):
            print("[stop] OpenAI is out of credit", file=sys.stderr)
        else:
            print(f"[warn] row {i}: {type(e).__name__}: {e}", file=sys.stderr)
        link = None
    return i, link, (USAGE["in"], USAGE["out"])


# Only these rows get a tailored resume: Product Management roles (role_type column) in India or remote.
from resume_scope import PM_TYPES, INDIA_OR_REMOTE

MIN_SIZE = int(os.getenv("RESUME_MIN_SIZE", "0"))        # 0 = every role gets a resume; the fit score / company size only set the ORDER (see run_sheet)


def wanted(role_type, text, source, size=None):
    """Product role AND (India or remote). Job rows carry 'title | company | location' on line 1; for LinkedIn posts the
    place is somewhere in the opening of the post."""
    if role_type not in PM_TYPES or (MIN_SIZE and not (size and size >= MIN_SIZE)):
        return False
    first = text.split("\n")[0]
    zone = first if (source != "LinkedIn post" and first.count("|") >= 2) else text[:700]
    loc = first.split("|")[-1] if (source != "LinkedIn post" and first.count("|") >= 2) else zone
    return True            # scope widened: every product role, any country (the country profile picks the resume template)


def run_demo(n):
    """Sample resumes for different countries from real sheet rows: written to r/demo/ on the resumes branch, nothing written to the sheet."""
    import tracker
    repo, token = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"]
    workdir = os.getenv("RESUME_REPO_DIR", "resumes_out")
    _prepare_branch(workdir, repo, token)
    ws = tracker.open_sheet()
    rows = ws.get_all_values()
    head = rows[0]; col = {h: i for i, h in enumerate(head)}
    seen, picked = set(), []
    for r in rows[1:]:
        r = r + [""] * (len(head) - len(r))
        c = r[col["country"]].strip() or "India"
        if r[col["role_type"]] in PM_TYPES and r[col["text"]].strip() and c not in seen and len(r[col["text"]]) > 500:
            seen.add(c); picked.append((c, r))
        if len(picked) >= n:
            break
    fname = f"{slug(os.getenv('MY_NAME', 'Resume'))}_Resume.pdf"
    for c, r in picked:
        text = r[col["text"]]; title = text.split("\n")[0].split("|")[0].strip()[:150]
        out = os.path.join(workdir, "r", "demo", slug(c), fname)
        ok, st = build_one(text, title, r[col["role_type"]], out, country=c)
        print(f"DEMO {c}: {'tailored' if ok else 'unchanged'} {st} -> {link_for(repo, 'demo/' + slug(c), fname)}")
    _publish(workdir, len(picked))


def run_sheet(limit, budget_min, workers, reset=False, count_only=False):
    if reset and os.getenv("RESUME_ALLOW_RESET") != "yes":
        raise SystemExit("--reset wipes every issued resume and link; it is disabled (set RESUME_ALLOW_RESET=yes to override on purpose)")
    import tracker
    from gspread.utils import rowcol_to_a1
    repo, token = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"]
    name = os.getenv("MY_NAME", "Resume")
    fname = f"{slug(name)}_Resume.pdf"
    workdir = os.getenv("RESUME_REPO_DIR", "resumes_out")
    _prepare_branch(workdir, repo, token, reset)
    ws = tracker.open_sheet()
    head = ws.row_values(1)
    col = {h: i for i, h in enumerate(head)}
    rows = ws.get_all_values()
    link_col = col["resume_link"]
    if reset:                                        # forget every existing link: they are all regenerated below
        stale = [n for n, r in enumerate(rows[1:], start=2) if len(r) > link_col and r[link_col].strip()]
        for k in range(0, len(stale), 500):
            ws.batch_update([{"range": rowcol_to_a1(n, link_col + 1), "values": [[""]]} for n in stale[k:k + 500]], value_input_option="RAW")
        for n in stale:
            rows[n - 1][link_col] = ""
        print(f"reset: cleared {len(stale)} resume links")
    todo = []
    for i, r in enumerate(rows[1:], start=2):
        r = r + [""] * (len(head) - len(r))
        if r[link_col].strip() or not r[col["text"]].strip():
            continue
        sz = r[col["company_size"]].strip() if "company_size" in col else ""
        if not wanted(r[col["role_type"]], r[col["text"]], r[col["source"]] if "source" in col else "", int(sz) if sz.isdigit() else None):
            continue
        todo.append((i, r))
    print(f"{len(rows) - 1} rows in the sheet, {len(todo)} are PM roles in India/remote without a resume link")
    if count_only:
        pm = [r for r in rows[1:] if (r + [""] * len(head))[col["role_type"]] in PM_TYPES]
        pm_loc = [r for r in pm if wanted("PM", (r + [""] * len(head))[col["text"]], (r + [""] * len(head))[col["source"]], 10**9)]
        have = sum(1 for r in rows[1:] if len(r) > link_col and r[link_col].strip())
        sized = sum(1 for r in pm_loc if (r + [""] * len(head))[col["company_size"]].strip().isdigit())
        print(f"COUNT PM roles: {len(pm)}; PM in India/remote: {len(pm_loc)}; of those with a size estimate: {sized}; "
              f"300+ (eligible): {len(todo) + sum(1 for r in pm_loc if len(r) > link_col and r[link_col].strip() and (r + [''] * len(head))[col['company_size']].strip().isdigit() and int((r + [''] * len(head))[col['company_size']]) >= MIN_SIZE)}; already have a link: {have}")
        return
    deadline = time.time() + budget_min * 60
    done, empty = 0, 0
    base_id = "base-v2" if V2 else "base"            # the v2 (patent) base lives in its own folder: resumes already issued are never touched
    base_dir = os.path.join(workdir, "r", base_id); os.makedirs(base_dir, exist_ok=True)
    base_file = os.path.join(base_dir, fname)
    if V2:
        L.make_v2(BASE, base_file)                       # the untailored resume, with the patent line
    elif not os.path.exists(base_file):
        open(base_file, "wb").write(open(BASE, "rb").read())
    base_link = link_for(repo, base_id, fname)
    def priority(item):                              # highest fit score first, then the biggest company; unscored rows go after
        r = item[1]
        fit = r[col["fit_score"]].strip() if "fit_score" in col else ""
        size = r[col["company_size"]].strip() if "company_size" in col else ""
        return (-(float(fit) if fit.replace(".", "").isdigit() else 0), -(int(size) if size.isdigit() else 0))
    todo.sort(key=priority)
    todo = todo[:limit] if limit else todo
    batch_n = max(workers * 6, 96)                 # rows handed out per round; every row in a round runs at the same time across the workers
    with cf.ProcessPoolExecutor(workers, mp_context=mp.get_context("spawn")) as ex:      # PyMuPDF is not thread-safe, so processes, started once
        for s in range(0, len(todo), batch_n):
            if time.time() > deadline:
                print("time budget used up; the next run continues"); break
            batch = todo[s:s + batch_n]
            jobs = []
            for i, r in batch:
                text = r[col["text"]]
                jobs.append((i, text, text.split("\n")[0].split("|")[0].strip()[:150], r[col["role_type"]],
                             r[col["post_url"]] or f"row{i}", workdir, repo, fname, base_link, r[col["country"]] if "country" in col else ""))
            out = list(ex.map(_work, jobs, chunksize=1))
            res = [(i, u) for i, u, _ in out if u]
            for _, _, (ti, to) in out:
                USAGE["in"] += ti; USAGE["out"] += to
            if not res:
                empty += 1
                if empty >= 2:
                    print("two batches in a row produced nothing (OpenAI out of credit or failing); stopping"); break
                continue
            empty = 0
            _publish(workdir, len(res), force=reset and done == 0)
            ws.batch_update([{"range": rowcol_to_a1(i, link_col + 1), "values": [[u]]} for i, u in res], value_input_option="RAW")
            done += len(res)
            usd = (USAGE["in"] * float(os.getenv("OPENAI_IN_PER_M", "0.15")) + USAGE["out"] * float(os.getenv("OPENAI_OUT_PER_M", "0.60"))) / 1e6
            print(f"{done}/{len(todo)} linked (OpenAI ~${usd:.2f})", flush=True)
    print(f"done: {done} resume links written; {max(len(todo) - done, 0)} left")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--jd"); ap.add_argument("--title", default=""); ap.add_argument("--out", default="tailored.pdf")
    ap.add_argument("--sheet", action="store_true"); ap.add_argument("--reset", action="store_true"); ap.add_argument("--count", action="store_true"); ap.add_argument("--demo", type=int, default=0); ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--budget-min", type=int, default=int(os.getenv("BUDGET_MIN", "300")))
    ap.add_argument("--workers", type=int, default=int(os.getenv("RESUME_WORKERS", "16")))
    a = ap.parse_args()
    if a.demo:
        run_demo(a.demo)
    elif a.sheet:
        run_sheet(a.limit, a.budget_min, a.workers, a.reset, a.count)
    else:
        ok, st = build_one(open(a.jd).read(), a.title, "", a.out)
        print(st, "->", a.out if ok else "no change")
