"""Read-only: how many roles are held back by unanswered form questions, and how many would be unlocked by answering the top N."""
import collections, re
import tracker, tg_questions as tq, formfill
sp = tracker.open_sheet().spreadsheet
rows = sp.sheet1.get_all_values(); h = rows[0]; ix = {c: i for i, c in enumerate(h)}
g = lambda r, c: (r + [""] * len(h))[ix[c]] if c in ix else ""
by_link = {}
for r in rows[1:]:
    for l in (g(r, "apply_links").split(",")[0].strip(), g(r, "post_url").strip()):
        if l: by_link[l] = r
answered = {k for k, _ in tq.load_answers(sp)}
latest, applied = {}, set()
for r in sp.worksheet("apply_log").get_all_values()[1:]:
    if len(r) > 5 and r[4] != "dry-run ok":
        latest[r[3]] = r
        if r[4] == "applied": applied.add(r[3])
SHOW = {}
need = {}                                                        # link -> set of normalised questions still unanswered
for link, r in latest.items():
    if link in applied or "needs answers" not in r[5]: continue
    row = by_link.get(link)
    if row and g(row, "status").startswith(("Applied", "Emailed", "Follow", "Replied", "Opted", "Not interested")): continue
    who = formfill.me()
    for q in tq.questions_from_reason(r[5]):
        if formfill.qa(q, who) is None: SHOW.setdefault(formfill.norm_q(q), q)
    qs = {formfill.norm_q(q) for q in tq.questions_from_reason(r[5]) if formfill.qa(q, who) is None}      # a question the built-in rules answer now is not a blocker any more
    qs = {q for q in qs if q and not any(a and a in q for a in answered)}
    if qs: need[link] = qs
india = lambda l: bool(by_link.get(l)) and "india" in g(by_link[l], "country").lower()
cnt = collections.Counter(q for qs in need.values() for q in qs)
print(f"PQI roles stopped on unanswered form questions: {len(need)} (India: {sum(1 for l in need if india(l))}); distinct questions: {len(cnt)}; already-answered keys: {len(answered)}")
top = [q for q, _ in cnt.most_common(40)]
for n in (1, 3, 5, 10, 20, 40):
    s = set(top[:n]); un = [l for l, qs in need.items() if qs <= s]
    print(f"PQI answer the top {n:>2} questions -> {len(un)} roles unlocked ({sum(1 for l in un if india(l))} in India)")
print("PQI most blocking questions (roles stuck on it):")
for q, c in cnt.most_common(12): print(f"PQI | {c} | {q[:110]}")
ind = collections.Counter(q for l, qs in need.items() if india(l) for q in qs)
print("PQI india-roles questions (readable):")
for q, c in ind.most_common(40): print(f"PQI-IN | {c} | {SHOW.get(q, q)[:160]}")
print("PQI top overall (readable):")
for q, c in cnt.most_common(40): print(f"PQI-ALL | {c} | {SHOW.get(q, q)[:160]}")
