"""Permanent do-not-contact list: private sheet tab `suppressed` (address, reason, added_at, source).

An address lands here when its owner asks to stop (opt-out), is hostile, or the reply is ambiguous between 'stop' and 'no roles right now'.
Once listed it is never contacted again: mailer.send_due / mailer.send_applications, dev_send.run, devleads.save and replies.py all check it
at the moment an address is chosen or a message is about to be sent. Addresses only (never message text) are stored.
"""
import re
from datetime import datetime, timezone

TAB = "suppressed"
HEADER = ["address", "reason", "added_at", "source"]
_ADDR = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def _norm(a):
    m = _ADDR.search(a or "")
    return m.group(0).lower() if m else ""


def load(sp):
    """Set of suppressed addresses (lower case). An unreadable tab returns an empty set; callers never fail because of it."""
    try:
        return {_norm(r[0]) for r in sp.worksheet(TAB).get_all_values()[1:] if r and _norm(r[0])}
    except Exception:
        return set()


def add(sp, entries, source="reply"):
    """entries: [(address, reason)]. Appends the ones not already listed; returns how many were added."""
    entries = [(_norm(a), (why or "")[:80]) for a, why in entries if _norm(a)]
    if not entries:
        return 0
    try:
        ws = sp.worksheet(TAB)
    except Exception:
        ws = sp.add_worksheet(TAB, 2000, len(HEADER))
        ws.update(range_name="A1", values=[HEADER]); ws.freeze(rows=1)
    have = {_norm(r[0]) for r in ws.get_all_values()[1:] if r}
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    new, seen = [], set()
    for a, why in entries:
        if a not in have and a not in seen:
            seen.add(a); new.append([a, why, stamp, source])
    if new:
        ws.append_rows(new, value_input_option="RAW")
    return len(new)


def blocked(addr, sup):
    return _norm(addr) in sup
