"""Learn what is working. Joins what we emailed (sent_log) with what each role was (Sheet1: source, role type, city, company size, reach, the search query that found it)
and what came back (replies, and which were real interest). Outputs:
  tab learnings        reply rate and 'interested' rate by source / role type / city / company size / reach / query / send hour / weekday / account
  tab learn_weights    a weight per (city, source, role type, query): above 1 = replies better than average -> the hunts and the Apify planner search those more
  tab learn_summary    the plain-English headlines (also added to the daily digest)
Run daily (learn.yml, 07:30 IST). Small groups (fewer than MIN_N sent) are not ranked: chance would dominate."""
import collections, re
from datetime import datetime, timedelta, timezone

MIN_N = 8
HUMAN = {"interested_asks_info", "not_interested", "no_roles_now", "opt_out", "other"}     # a person wrote back (not a robot, not out-of-office)
POSITIVE = {"interested_asks_info"}


def _ist(ts):
    try:
        return datetime.strptime(ts[:16], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc) + timedelta(hours=5, minutes=30)
    except Exception:
        return None


def build(sp):
    import mailer
    s1 = sp.sheet1.get_all_values(); h = s1[0]; ix = {c: i for i, c in enumerate(h)}
    g = lambda r, c: (r + [""] * len(h))[ix[c]].strip() if c in ix else ""
    by_url = {}
    for r in s1[1:]:
        u = g(r, "post_url").split("#")[0]
        if u: by_url[u] = r
    log = mailer.load_log_rows(sp.worksheet(mailer.LOG_TAB))
    stats = collections.defaultdict(lambda: [0, 0, 0])            # (dimension, value) -> [sent, human replies, interested]
    tot = [0, 0, 0]
    for r in log:
        if not r.get("first_sent"):
            continue
        s = by_url.get((r.get("post_url") or "").split("#")[0])
        human = (r.get("reply_class") or "") in HUMAN or str(r.get("status", "")).startswith("replied")
        pos = (r.get("reply_class") or "") in POSITIVE
        dims = {"send hour (IST)": None, "weekday": None, "account": (r.get("sender") or "").split("@")[0][:4] + "***"}
        t = _ist(r["first_sent"])
        if t: dims["send hour (IST)"] = f"{t.hour:02d}:00"; dims["weekday"] = t.strftime("%a")
        sub = (r.get("subject") or "")
        dims["subject mentions company"] = "yes" if s and g(s, "company") and g(s, "company").split()[0].lower() in sub.lower() else "no"
        dims["body length"] = "short (<700)" if len(r.get("body") or "") < 700 else "medium" if len(r.get("body") or "") < 1100 else "long"
        if s:
            dims.update({"source": g(s, "source")[:24], "role type": g(s, "role_type")[:28], "city": g(s, "city")[:20] or "?", "company size": g(s, "company_size")[:14] or "?",
                         "reach": g(s, "reach_via")[:18], "found by query": re.sub(r"\s+", " ", g(s, "keyword"))[:50]})
        tot[0] += 1; tot[1] += human; tot[2] += pos
        for d, v in dims.items():
            if v:
                a = stats[(d, v)]; a[0] += 1; a[1] += human; a[2] += pos
    base = (tot[1] + 1) / (tot[0] + 10)
    rows = []
    for (d, v), (n, rep, pos) in stats.items():
        w = max(0.3, min(3.0, ((rep + 1) / (n + 10)) / base)) if n >= 5 else 1.0
        rows.append([d, v, n, rep, round(100 * rep / n, 1), pos, round(100 * pos / n, 1), round(w, 2)])
    rows.sort(key=lambda x: (x[0], -x[4], -x[2]))
    return tot, rows


def headlines(tot, rows):
    out = [f"Overall: {tot[0]} first emails sent, {tot[1]} people wrote back ({100 * tot[1] / max(tot[0], 1):.1f}%), {tot[2]} showed interest."]
    big = [r for r in rows if r[2] >= MIN_N]
    for d in ("role type", "city", "source", "company size", "reach", "send hour (IST)", "weekday", "found by query"):
        grp = sorted((r for r in big if r[0] == d), key=lambda r: -r[4])
        if len(grp) >= 2:
            out.append(f"By {d}: best {grp[0][1]} ({grp[0][4]}% of {grp[0][2]}), weakest {grp[-1][1]} ({grp[-1][4]}% of {grp[-1][2]}).")
    return out


def write(sp, tot, rows):
    import gspread
    def tab(name, header, data):
        try: ws = sp.worksheet(name); ws.clear()
        except gspread.WorksheetNotFound: ws = sp.add_worksheet(name, max(len(data) + 20, 100), len(header))
        ws.update(range_name="A1", values=[header] + data, value_input_option="RAW")
    tab("learnings", ["dimension", "value", "sent", "replied", "reply_%", "interested", "interested_%", "weight"], [r for r in rows if r[2] >= 3])
    tab("learn_weights", ["kind", "key", "sent", "replied", "weight"], [[r[0], r[1], r[2], r[3], r[7]] for r in rows if r[0] in ("city", "source", "role type", "found by query") and r[2] >= 5])
    tab("learn_summary", ["headline"], [[x] for x in headlines(tot, rows)])


def weights(sp):
    """{(kind, key_lower): weight} for the hunts and the Apify planner; {} when nothing has been learned yet."""
    try:
        return {(r[0], r[1].lower()): float(r[4]) for r in sp.worksheet("learn_weights").get_all_values()[1:] if len(r) > 4 and r[4]}
    except Exception:
        return {}


def summary_lines(sp):
    try:
        return [r[0] for r in sp.worksheet("learn_summary").get_all_values()[1:] if r]
    except Exception:
        return []


def main():
    import tracker
    sp = tracker.open_sheet().spreadsheet
    tot, rows = build(sp)
    write(sp, tot, rows)
    for line in headlines(tot, rows): print("LEARN", line)
    best = sorted((r for r in rows if r[2] >= MIN_N and r[0] in ("city", "role type", "source")), key=lambda r: -r[7])[:6]
    for r in best: print(f"LEARN weight {r[7]}: {r[0]} = {r[1]} ({r[3]} replies of {r[2]} sent)")


if __name__ == "__main__":
    main()
