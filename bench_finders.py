"""Head-to-head of open-source name+domain email finders on the same real people (read-only). `export` writes the sample to a file (names never printed: logs are public), `run` calls every installed
tool for every person in parallel, `score` verifies every address a tool returned over SMTP and prints counts only: people with a confirmed mailbox, addresses returned, and wrong addresses (would bounce)."""
import collections, json, os, re, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
P = os.getenv("BENCH_DIR", "/tmp/bench"); os.makedirs(P, exist_ok=True)
EM = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

def export():
    import tracker
    v = tracker.open_sheet().spreadsheet.worksheet("product_leaders").get_all_values(); h = v[0]; ix = {c: i for i, c in enumerate(h)}
    out = []
    for r in v[1:]:
        r = r + [""] * len(h); nm = re.sub(r"[^A-Za-z .'-]", " ", r[ix["person"]]).split(); dom = r[ix["domain"]].strip().lower()
        if len(nm) >= 2 and dom: out.append({"first": nm[0], "last": nm[-1], "name": f"{nm[0]} {nm[-1]}", "domain": dom})
    json.dump(out[:int(os.getenv("BENCH_N", "60"))], open(f"{P}/people.json", "w")); print("BENCH people exported:", min(len(out), int(os.getenv("BENCH_N", "60"))))

DBG = {}
def sh(cmd, cwd=None, t=45):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=t, cwd=cwd)
        tool = cmd.split()[0] if not cmd.startswith(("python", "npx")) else cmd.split()[0] + " " + cmd.split()[1]
        d = DBG.setdefault(tool, {"n": 0, "empty": 0, "rc": {}, "err": ""}); d["n"] += 1; d["empty"] += (not r.stdout.strip()); d["rc"][r.returncode] = d["rc"].get(r.returncode, 0) + 1
        if not d["err"] and r.stderr.strip(): d["err"] = re.sub(r"[A-Za-z0-9._%+-]+@[\w.-]+|\b[A-Z][a-z]+ [A-Z][a-z]+\b", "***", r.stderr.strip().splitlines()[-1])[:140]
        return r.stdout
    except Exception as e:
        tool = cmd.split()[0]; d = DBG.setdefault(tool, {"n": 0, "empty": 0, "rc": {}, "err": ""}); d["n"] += 1; d["empty"] += 1; d["err"] = type(e).__name__; return ""

def run():
    people = json.load(open(f"{P}/people.json")); tools = {}
    only = set(filter(None, os.getenv("BENCH_TOOLS", "").split(",")))
    if shutil.which("open-hunter") and not only: tools["open-hunter"] = lambda p: sh(f'open-hunter email find --domain {p["domain"]} --first {p["first"]} --last {p["last"]} --output jsonl')
    if os.path.isdir("/tmp/email-finder"): tools["email-finder"] = lambda p: sh(f'python -m email_finder.cli find --name "{p["name"]}" --domain "{p["domain"]}"', cwd="/tmp/email-finder")
    es_best = {}
    def es_batch():                                                  # one batch call, runs at the same time as the other tools
        json.dump([{"first_name": p["first"], "last_name": p["last"], "domain": p["domain"]} for p in people], open(f"{P}/es_in.json", "w"))
        sh(f"es -i {P}/es_in.json -o {P}/es_out.json", t=int(os.getenv("BENCH_ES_TIMEOUT", "420")))
        txt = open(f"{P}/es_out.json").read() if os.path.exists(f"{P}/es_out.json") else ""
        try:
            data = json.loads(txt); data = data if isinstance(data, list) else data.get("results", data.get("data", []))
            for d in data:
                a = (d.get("email") or d.get("best_email") or "") if isinstance(d, dict) else ""
                if a: es_best.setdefault((str(d.get("domain") or a.split("@")[-1]).lower(), str(d.get("first_name", "")).lower()), []).append(a)
        except Exception as e: print("BENCH email-sleuth output not parsed:", type(e).__name__)
    es_thread = None
    if shutil.which("es"):
        import threading; es_thread = threading.Thread(target=es_batch); es_thread.start()
        tools["email-sleuth"] = lambda p: " ".join(es_best.get((p["domain"], p["first"].lower()), []))
    if shutil.which("npx") and not only: tools["openenrich"] = lambda p: sh(f'npx -y openenrich find "{p["name"]}" {p["domain"]}', t=120)
    print("BENCH tools installed:", sorted(tools))
    res = collections.defaultdict(dict)
    jobs = [(t, i) for t in tools for i in range(len(people))]
    def one(j):
        t, i = j; res[t][i] = EM.findall(tools[t](people[i]) or "")
    jobs = [j for j in jobs if j[0] != "email-sleuth"]                 # the batch tool is read after its thread finishes
    with ThreadPoolExecutor(max_workers=int(os.getenv("BENCH_PAR", "10"))) as ex: list(ex.map(one, jobs))
    if es_thread:
        es_thread.join()
        for i in range(len(people)): res["email-sleuth"][i] = EM.findall(tools["email-sleuth"](people[i]))
    json.dump(res, open(f"{P}/raw.json", "w"))
    for t, d in DBG.items(): print("BENCH debug", t, d)

def score():
    import contact_finder, emailverify
    people = json.load(open(f"{P}/people.json")); raw = json.load(open(f"{P}/raw.json")); ver = emailverify.Verifier(None)
    raw["ours (name patterns)"] = {str(i): [a for _, a in contact_finder.cands(p["name"], p["domain"], None)] for i, p in enumerate(people)}
    allad = {a.lower() for t in raw.values() for l in t.values() for a in l}; ver.prefetch(list(allad), workers=14, limit=1500)
    truth = {}                                                     # people for whom SOME tool or pattern hit a confirmed mailbox
    for i, p in enumerate(people):
        v = {a.lower() for t in raw.values() for a in t.get(str(i), []) if ver.verify(a)[0] == "valid"}; truth[i] = v
    print(f"BENCH people {len(people)} | people with any confirmed mailbox found by anyone: {sum(1 for v in truth.values() if v)}")
    for t, d in raw.items():
        dom_ok = lambda i, a: a.lower().endswith("@" + people[int(i)]["domain"])
        ppl = [i for i, l in d.items() if any(dom_ok(i, a) for a in l)]
        hit = [i for i, l in d.items() if any(dom_ok(i, a) and ver.verify(a)[0] == "valid" for a in l)]
        bad = sum(1 for i, l in d.items() for a in set(l) if dom_ok(i, a) and ver.verify(a)[0] == "invalid")
        risky = sum(1 for i, l in d.items() for a in set(l) if dom_ok(i, a) and ver.verify(a)[0] == "risky")
        n = sum(len({a for a in l if dom_ok(i, a)}) for i, l in d.items())
        print(f"BENCH {t}: returned an address for {len(ppl)} people ({n} addresses) | confirmed mailbox for {len(hit)} people | addresses the server says do not exist: {bad} | unverifiable: {risky}")
    ver.summary()

if __name__ == "__main__": {"export": export, "run": run, "score": score}[sys.argv[1]]()
