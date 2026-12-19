"""Questions that stop application forms -> Telegram -> your reply becomes a standing answer used by every later form.
Tabs: pending_questions (id | key | question | forms | status | asked_at)   standing_answers (key | answer | question | added)"""
import re
from datetime import datetime, timezone
import formfill, notify

PQ_H = ["id", "key", "question", "forms", "status", "asked_at"]
SA_H = ["key", "answer", "question", "added"]


def _tab(sp, name, header):
    try:
        return sp.worksheet(name)
    except Exception:
        t = sp.add_worksheet(name, 2000, len(header)); t.update(range_name="A1", values=[header]); return t


def load_answers(sp):
    """-> [(key, answer)] longest key first, and installs them into formfill."""
    rows = _tab(sp, "standing_answers", SA_H).get_all_values()[1:]
    ans = sorted(((r[0], r[1]) for r in rows if len(r) > 1 and r[0] and r[1]), key=lambda x: -len(x[0]))
    formfill.ANSWERS[:] = ans
    return ans


def questions_from_reason(why):
    """'needs answers: Label <INPUT/..>; Label2 <..>' -> list of readable question texts."""
    out = []
    for part in why.split("needs answers:")[-1].split(";"):
        q = re.sub(r"\s+", " ", re.sub(r"<[^>]*>|question_\d+\S*", " ", part)).strip(" *")
        if len(formfill.norm_q(q)) >= 6:
            out.append(q[:160])
    return out


def register(sp, found, max_new=8):
    """found: {question text: set(company)}. Asks about questions not yet answered or pending; returns how many were sent."""
    answered = {k for k, _ in load_answers(sp)}
    pq = _tab(sp, "pending_questions", PQ_H)
    rows = pq.get_all_values()[1:]
    known = {r[1]: r for r in rows if len(r) > 1}
    nid = max([int(r[0]) for r in rows if r and r[0].isdigit()] + [0])
    new, lines = [], []
    for q, comps in sorted(found.items(), key=lambda kv: -len(kv[1])):
        key = formfill.norm_q(q)
        if not key or key in known or any(a and a in key for a in answered):
            continue
        if len(new) >= max_new:
            break
        nid += 1
        forms = ", ".join(sorted(comps))[:120]
        new.append([nid, key, q, forms, "open", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")])
        lines.append(f"Q{nid}: {q}\n   stopped: {forms}")
    if new:
        pq.append_rows(new, value_input_option="RAW", insert_data_option="INSERT_ROWS")
        notify.send("A form needs your answer. Reply with the number and your answer, e.g.  " + str(new[0][0]) + " No\n"
                    "(it is then used for every form that asks this):\n\n" + "\n\n".join(lines))
    return len(new)
