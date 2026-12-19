"""Job detection: rule-based hiring-intent (keyword dictionaries, regex, exclusions). No model."""
import re
from roles import ROLE_RE, excluded, wrong_level

HIRING = re.compile(r"\b(we(?:'re| are)\s+hiring|is hiring|are hiring|now hiring|hiring\b|urgent(?:ly)? (?:hiring|required|looking)|job opening|opening for|vacanc|"
                    r"apply now|join (?:our|us)|looking for (?:a |an )?(?:\w+ ){0,3}(?:product|pm)|career|position|role)\b", re.I)
SEEKER = re.compile(r"open to work|looking for (?:a )?(?:new )?(?:job|role|opportunit)|seeking (?:a )?(?:job|employment|new)|available for hire|my resume|hire me", re.I)
NONPM = re.compile(r"program(me)? manager|project manager|product market|marketing|product design|product analyst|product support|product operations|solutions? (architect|engineer)|customer success|sales|recruit", re.I)
NEWS = re.compile(r"\b(layoffs?|lays? off|shuts? down|raises? \$|funding round|stock|shares fall|quarterly results|ipo)\b", re.I)


def is_job(item):
    """True when the entry reads as a live product opening for the target level."""
    head, body = item["title"], item["text"]
    both = f"{head}. {body[:600]}"
    if not ROLE_RE.search(head) and not ROLE_RE.search(body[:300]):
        return False, "no product role"
    if NONPM.search(head):
        return False, "not a product-manager role"
    if SEEKER.search(both):
        return False, "job seeker"
    if NEWS.search(head) and not re.search(r"hiring|opening|vacanc", head, re.I):
        return False, "news"
    if item["kind"] in ("alerts", "news") and not HIRING.search(both):
        return False, "no hiring intent"
    if excluded(head) or wrong_level(head):
        return False, "wrong level / excluded"
    return True, ""
