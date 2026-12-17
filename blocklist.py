"""Addresses that must never receive mail from this system (hashes only: the repository is public).
Add more with the BLOCKED_RECIPIENTS env var (comma separated). Every send_message in the project goes through send()."""
import hashlib, os, re

HASHES = {"9ea93278d0bec572f4b7596233c48c04d2877822b58b5f0097482608e4c9a08f"}


def blocked(addr):
    a = (addr or "").strip().lower()
    if not a:
        return False
    if hashlib.sha256(a.encode()).hexdigest() in HASHES:
        return True
    return a in {x.strip().lower() for x in os.getenv("BLOCKED_RECIPIENTS", "").split(",") if x.strip()}


def recipients(msg):
    out = []
    for h in ("To", "Cc", "Bcc"):
        out += re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", str(msg.get(h, "")))
    return out


def guard(msg):
    """True if the message is addressed to a blocked address."""
    return any(blocked(a) for a in recipients(msg))


def send(server, msg):
    """server.send_message(msg), unless a recipient is blocked (then nothing is sent)."""
    if guard(msg):
        print("[blocked recipient] message not sent")
        return {}
    return server.send_message(msg)
