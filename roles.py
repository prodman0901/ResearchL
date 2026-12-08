"""One definition of 'a role worth applying to', shared by tracker.py and mailer.py.
Product roles plus the adjacent ones: strategy, founder's office, partnerships, consulting, investment,
business/growth. Pharma is excluded separately (mailer.PHARMA / tracker.NOISE_RE)."""
import re

# Too junior: never applied to (checked on the post headline).
JUNIOR_RE = re.compile(r"\bintern(ship)?s?\b|\btrainee\b|\bfreshers?\b|associate product|\bAPM\b", re.I)

ROLE_RE = re.compile(
    r"product manage|product\W+(?:\w+\W+){0,3}manager|product owner|\bPM-?2\b|\bGPM\b"
    r"|product (lead|head|analyst|strateg|ops|operations)"
    r"|founder.?s.? office|chief of staff|\bCoS\b|\bstrateg|corporate development|\bcorp ?dev\b"
    r"|partnership|alliances?|business development|\bBD\b|\bBizOps\b|business (head|lead|operations|analyst)"
    r"|growth (manager|lead|head)|head of growth|\bconsultan|\bconsulting\b"
    r"|invest(ment|or relations)|venture|private equity|\bVC\b|equity research|\banalyst\b|program(me)? manager"
    r"|general manager|\bGM\b|\bAVP\b|operations manager|category manager", re.I)


def role_type(head):
    h = head
    if re.search(r"founder.?s.? office|chief of staff|\bCoS\b", h, re.I): return "Founder's Office"
    if re.search(r"invest(ment|or relations)|venture|private equity|\bVC\b|equity research", h, re.I): return "Investment"
    if re.search(r"partnership|alliances?|business development|\bBD\b", h, re.I): return "Partnerships/BD"
    if re.search(r"\bconsultan|\bconsulting\b", h, re.I): return "Consulting"
    if re.search(r"\bstrateg|corporate development|corp ?dev|bizops|business (head|lead|operations)", h, re.I): return "Strategy"
    if re.search(r"senior|\bsr\.?\b|lead|\bPM-?2\b|principal|group product|\bGPM\b|\bAVP\b", h, re.I) \
            and re.search(r"product", h, re.I): return "Senior/Lead PM"
    if re.search(r"product manage|product\W+(?:\w+\W+){0,3}manager|product owner", h, re.I): return "PM"
    return "Other"
