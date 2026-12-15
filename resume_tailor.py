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

import resume_layout as L

BASE = os.getenv("BASE_RESUME", "resume.pdf")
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
    nums = {n.rstrip(".,") for n in _NUM.findall(text)}
    words = {w.lower().strip(".'-") for w in _TOKEN.findall(text)}
    return nums, words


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
    sentence_start = True
    for m in _TOKEN.finditer(plain):
        w = m.group(0); lw = w.lower().strip(".'-")
        before = plain[:m.start()].rstrip()
        sentence_start = (not before) or before.endswith((".", ":", ";", "|"))
        if lw in words or not lw:
            continue
        if re.fullmatch(r"[A-Z0-9&/+]{2,}s?", w) or (w[0].isupper() and not sentence_start and len(w) > 2):
            return f"'{w}' is not in the resume; remove it"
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


def _prompt(jd, title, role_type, blocks, base, only=None, feedback=None):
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
    return (f"JOB TITLE: {title}\nROLE TYPE: {role_type}\n\nJOB DESCRIPTION:\n{jd[:3500]}\n\n"
            f"BLOCKS TO REWRITE (keep each one's line count):\n{json.dumps(items, ensure_ascii=False, indent=1)}")


def tailor(jd, title="", role_type="", ask=None, rounds=3):
    """-> ({block id: new markup} for blocks that changed, stats). `ask(prompt)->dict` is injectable for tests."""
    doc, blocks = L.read_blocks(BASE)
    doc.close()
    base = {b["id"]: L.to_markup(b["runs"]) for b in blocks}
    nums, words = _vocab(blocks)
    by_id = {b["id"]: b for b in blocks}
    ask = ask or (lambda p: _chat(_client(), p))
    cand = ask(_prompt(jd, title, role_type, blocks, base))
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
        cand = {**cand, **ask(_prompt(jd, title, role_type, blocks, base, only=pending, feedback=bad))}
    changed = {k: v for k, v in final.items() if v != base[k]}
    return changed, {"blocks": len(blocks), "changed": len(changed), "kept_original": len(pending)}


# ---------- files, links, git ----------
def slug(name):
    return re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_") or "Resume"


def row_id(key):
    return hashlib.sha1(("resume-v1|" + key).encode()).hexdigest()[:12]


def link_for(repo, rid, fname):
    return f"https://github.com/{repo}/raw/resumes/r/{rid}/{fname}"


def build_one(jd, title, role_type, out, ask=None):
    changed, st = tailor(jd, title, role_type, ask=ask)
    if not changed:
        return False, st
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    L.render(BASE, changed, out)
    return True, st


def _git(cwd, *a, check=True):
    return subprocess.run(["git", *a], cwd=cwd, check=check, capture_output=True, text=True)


def _prepare_branch(workdir, repo, token):
    url = os.getenv("RESUME_REMOTE") or f"https://x-access-token:{token}@github.com/{repo}.git"
    if os.path.isdir(os.path.join(workdir, ".git")):
        _git(workdir, "pull", "--rebase", "origin", "resumes", check=False)
        return
    os.makedirs(workdir, exist_ok=True)
    have = subprocess.run(["git", "ls-remote", "--exit-code", "--heads", url, "resumes"], capture_output=True).returncode == 0
    if have:
        subprocess.run(["git", "clone", "--depth", "1", "-b", "resumes", url, workdir], check=True, capture_output=True)
    else:
        _git(workdir, "init", "-b", "resumes"); _git(workdir, "remote", "add", "origin", url)
    _git(workdir, "config", "user.name", "resume-bot"); _git(workdir, "config", "user.email", "resume-bot@users.noreply.github.com")


def _publish(workdir, n):
    _git(workdir, "add", "-A")
    if not _git(workdir, "status", "--porcelain").stdout.strip():
        return
    _git(workdir, "commit", "-m", f"resumes: +{n}")
    for i in range(4):
        p = _git(workdir, "push", "origin", "resumes", check=False)
        if p.returncode == 0:
            return
        _git(workdir, "pull", "--rebase", "origin", "resumes", check=False); time.sleep(3 * (i + 1))
    raise RuntimeError("git push failed: " + p.stderr[-300:])


def _work(job):
    """One sheet row -> (row number, link or None, (openai tokens in, out)). Runs in its own process."""
    i, text, title, role_type, key, workdir, repo, fname, base_link = job
    USAGE["in"] = USAGE["out"] = 0
    rid = row_id(key)
    out = os.path.join(workdir, "r", rid, fname)
    try:
        ok, _ = build_one(text, title, role_type, out)
        link = link_for(repo, rid, fname) if ok else base_link
    except Exception as e:
        if "insufficient_quota" in str(e):
            print("[stop] OpenAI is out of credit", file=sys.stderr)
        else:
            print(f"[warn] row {i}: {type(e).__name__}: {e}", file=sys.stderr)
        link = None
    return i, link, (USAGE["in"], USAGE["out"])


# Only these rows get a tailored resume: Product Management roles (role_type column) in India or remote.
PM_TYPES = {"PM", "Senior/Lead PM"}
INDIA_OR_REMOTE = re.compile(
    r"\bindia\b|bengaluru|bangalore|mumbai|navi mumbai|thane|delhi|\bncr\b|gurgaon|gurugram|noida|ghaziabad|faridabad|hyderabad|"
    r"secunderabad|pune|chennai|kolkata|ahmedabad|jaipur|kochi|cochin|trivandrum|thiruvananthapuram|chandigarh|mohali|indore|"
    r"nagpur|coimbatore|lucknow|bhubaneswar|vadodara|surat|visakhapatnam|mysuru|mysore|remote|work from home|\bwfh\b|anywhere", re.I)


def wanted(role_type, text, source):
    """Product role AND (India or remote). Job rows carry 'title | company | location' on line 1; for LinkedIn posts the
    place is somewhere in the opening of the post."""
    if role_type not in PM_TYPES:
        return False
    first = text.split("\n")[0]
    zone = first if (source != "LinkedIn post" and first.count("|") >= 2) else text[:700]
    loc = first.split("|")[-1] if (source != "LinkedIn post" and first.count("|") >= 2) else zone
    return bool(INDIA_OR_REMOTE.search(loc))


def run_sheet(limit, budget_min, workers):
    import tracker
    from gspread.utils import rowcol_to_a1
    repo, token = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"]
    name = os.getenv("MY_NAME", "Resume")
    fname = f"{slug(name)}_Resume.pdf"
    workdir = os.getenv("RESUME_REPO_DIR", "resumes_out")
    _prepare_branch(workdir, repo, token)
    ws = tracker.open_sheet()
    head = ws.row_values(1)
    col = {h: i for i, h in enumerate(head)}
    rows = ws.get_all_values()
    link_col = col["resume_link"]
    todo = []
    for i, r in enumerate(rows[1:], start=2):
        r = r + [""] * (len(head) - len(r))
        if r[link_col].strip() or not r[col["text"]].strip():
            continue
        if not wanted(r[col["role_type"]], r[col["text"]], r[col["source"]] if "source" in col else ""):
            continue
        todo.append((i, r))
    print(f"{len(rows) - 1} rows in the sheet, {len(todo)} are PM roles in India/remote without a resume link")
    deadline = time.time() + budget_min * 60
    done, empty = 0, 0
    base_dir = os.path.join(workdir, "r", "base"); os.makedirs(base_dir, exist_ok=True)
    base_file = os.path.join(base_dir, fname)
    if not os.path.exists(base_file):
        open(base_file, "wb").write(open(BASE, "rb").read())
    base_link = link_for(repo, "base", fname)
    todo = todo[:limit] if limit else todo
    for s in range(0, len(todo), 40):
        if time.time() > deadline:
            print("time budget used up; the next run continues"); break
        batch = todo[s:s + 40]
        jobs = []
        for i, r in batch:
            text = r[col["text"]]
            jobs.append((i, text, text.split("\n")[0].split("|")[0].strip()[:150], r[col["role_type"]],
                         r[col["post_url"]] or f"row{i}", workdir, repo, fname, base_link))
        with cf.ProcessPoolExecutor(workers, mp_context=mp.get_context("spawn")) as ex:     # PyMuPDF is not thread-safe
            out = list(ex.map(_work, jobs))
        res = [(i, u) for i, u, _ in out if u]
        for _, _, (ti, to) in out:
            USAGE["in"] += ti; USAGE["out"] += to
        if not res:
            empty += 1
            if empty >= 2:
                print("two batches in a row produced nothing (OpenAI out of credit or failing); stopping"); break
            continue
        empty = 0
        _publish(workdir, len(res))
        ws.batch_update([{"range": rowcol_to_a1(i, link_col + 1), "values": [[u]]} for i, u in res], value_input_option="RAW")
        done += len(res)
        usd = (USAGE["in"] * float(os.getenv("OPENAI_IN_PER_M", "0.15")) + USAGE["out"] * float(os.getenv("OPENAI_OUT_PER_M", "0.60"))) / 1e6
        print(f"{done}/{len(todo)} linked (OpenAI ~${usd:.2f})", flush=True)
    print(f"done: {done} resume links written; {max(len(todo) - done, 0)} left")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--jd"); ap.add_argument("--title", default=""); ap.add_argument("--out", default="tailored.pdf")
    ap.add_argument("--sheet", action="store_true"); ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--budget-min", type=int, default=int(os.getenv("BUDGET_MIN", "300")))
    ap.add_argument("--workers", type=int, default=int(os.getenv("RESUME_WORKERS", "4")))
    a = ap.parse_args()
    if a.sheet:
        run_sheet(a.limit, a.budget_min, a.workers)
    else:
        ok, st = build_one(open(a.jd).read(), a.title, "", a.out)
        print(st, "->", a.out if ok else "no change")
