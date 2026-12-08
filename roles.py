"""One definition of 'a role worth applying to', shared by tracker.py and mailer.py.
Product roles plus the adjacent ones: strategy, founder's office, partnerships, consulting, investment,
business/growth. Pharma is excluded separately (mailer.PHARMA / tracker.NOISE_RE)."""
import re

ROLE_RE = re.compile(
    r"product manage|product\W+(?:\w+\W+){0,3}manager|product owner|\bPM-?2\b|\bGPM\b|\bAPM\b|associate product"
    r"|product (intern|lead|head|analyst|strateg|ops|operations)|\bproduct\b.{0,25}\b(intern|internship)\b"
    r"|founder.?s.? office|chief of staff|\bCoS\b|\bstrateg|corporate development|\bcorp ?dev\b"
    r"|partnership|alliances?|business development|\bBD\b|\bBizOps\b|business (head|lead|operations|analyst)"
    r"|growth (manager|lead|head)|head of growth|\bconsultan|\bconsulting\b|\bassociate\b.{0,20}\b(consult|strateg|invest)"
    r"|invest(ment|or relations)|venture|private equity|\bVC\b|equity research|\banalyst\b|program(me)? manager"
    r"|general manager|\bGM\b|\bAVP\b|operations manager|category manager", re.I)


def role_type(head):
    h = head
    if re.search(r"\bintern(ship)?s?\b|\btrainee\b", h, re.I): return "Intern"
    if re.search(r"founder.?s.? office|chief of staff|\bCoS\b", h, re.I): return "Founder's Office"
    if re.search(r"invest(ment|or relations)|venture|private equity|\bVC\b|equity research", h, re.I): return "Investment"
    if re.search(r"partnership|alliances?|business development|\bBD\b", h, re.I): return "Partnerships/BD"
    if re.search(r"\bconsultan|\bconsulting\b", h, re.I): return "Consulting"
    if re.search(r"\bstrateg|corporate development|corp ?dev|bizops|business (head|lead|operations)", h, re.I): return "Strategy"
    if re.search(r"associate product|\bAPM\b", h, re.I): return "APM"
    if re.search(r"senior|\bsr\.?\b|lead|\bPM-?2\b|principal|group product|\bGPM\b|\bAVP\b", h, re.I) \
            and re.search(r"product", h, re.I): return "Senior/Lead PM"
    if re.search(r"product manage|product\W+(?:\w+\W+){0,3}manager|product owner", h, re.I): return "PM"
    return "Other"
