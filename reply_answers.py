"""Answer routine recruiter questions yourself, from facts you have given. Nothing is ever invented:
  * built in (from the repo settings): where you are based, willingness to relocate, years of experience;
  * everything else (notice period, current / expected CTC, when you are free for a call) comes from tab standing_answers,
    the same answers Telegram collects for application forms. A question we have no answer for is asked once on Telegram
    (tab pending_questions) and the reply waits; after you answer, the next run sends it.
Forms, documents, offers, legal and background-check wording are never handled here: those stay 'needs you'."""
import os, re

TOPICS = {   # topic: (what the message must match, the question we ask you, phrase that finds your answer in standing_answers, sentence)
    "notice_period": (r"notice period|when can you join|how soon can you join|joining (date|time)|serving notice|last working day", "What is your notice period?", "notice period", "My notice period is {a}."),
    "current_ctc": (r"current (ctc|salary|compensation|pay|package)|present (ctc|salary)|what are you (earning|drawing)|(ctc|salary) (currently|at present)", "What is your current CTC?", "current ctc", "My current CTC is {a}."),
    "expected_ctc": (r"expected (ctc|salary|compensation|pay|package)|salary expectation|expectation|expecting", "What is your expected CTC?", "expected ctc", "My expected CTC is {a}."),
    "availability": (r"when are you (free|available)|(your|what) availab|which (day|time|slot)|what time|good time|call (slot|time)|schedule (a |the )?(call|interview|discussion)|available for (a )?(call|interview|discussion)", "When are you free for a call (days / times, IST)?", "free for a call", "{a}"),
    "location": (r"where are you (based|located)|current (location|city)|which city|are you (based|located)|\blocation\b", "", "", "I am based in {city}."),
    "relocation": (r"relocat", "", "", "{reloc}"),
    "experience": (r"how many years|years of experience|total experience|\bexperience\b.*\b(years|yrs)\b", "", "", "{exp}"),
}
SAFE_TAGS = {"salary", "notice_period", "availability"}          # sensitive categories we may answer, when the answer is known
BLOCK = re.compile(r"\bform\b|google form|fill (in|out|up)|upload|attach|portal|link below|questionnaire|aadhaar|\bpan\b|passport|\bnda\b|contract|agreement|offer letter|background (check|verification)|\bbgv\b", re.I)


def detect(text):
    t = text or ""
    return [k for k, v in TOPICS.items() if re.search(v[0], t, re.I)]


def known(sp):
    """{topic: answer} from standing_answers (a topic is answered when its phrase is inside a stored key)."""
    out = {}
    try:
        import tg_questions
        for key, ans in tg_questions.load_answers(sp):
            for k, v in TOPICS.items():
                if v[2] and v[2] in key and ans and k not in out:
                    out[k] = ans.strip()
    except Exception as e:
        print(f"[warn] standing answers unavailable ({type(e).__name__})")
    return out


def builtin(topic):
    city = os.getenv("MY_CITY", "").strip() or "Bengaluru"
    if topic == "location": return {"city": city}
    if topic == "relocation": return {"reloc": os.getenv("WORK_AUTH_LINE", "").strip() or "I am open to relocating."}
    if topic in ("notice_period", "current_ctc", "expected_ctc"):         # the same profile values application forms already use
        try:
            import formfill
            me = formfill.me(); return {"a": {"notice_period": me["notice"], "current_ctc": me["ctc"], "expected_ctc": me["ectc"]}[topic]}
        except Exception:
            return None
    if topic == "experience": return {"exp": os.getenv("EXPERIENCE_LINE", "").strip()} if os.getenv("EXPERIENCE_LINE", "").strip() else None
    return None


def plan(text, tags, answers):
    """None = not ours to answer (stay with the normal rules); else {'sentences': [...]} when every asked topic has an answer, or {'needs': [questions], 'topics': [...]}."""
    if BLOCK.search(text or ""):
        return None
    topics = detect(text)
    if not topics or not set(tags or []) <= SAFE_TAGS:
        return None
    if (set(tags or []) & {"salary"}) and not ({"current_ctc", "expected_ctc"} & set(topics)):
        return None                                           # a pay question we cannot place: leave it to you
    if (set(tags or []) & {"availability"}) and "availability" not in topics:
        return None
    sentences, needs, miss = [], [], []
    for t in topics:
        if t in answers:                                          # an answer you gave yourself wins over the built-in value
            sentences.append(TOPICS[t][3].format(a=answers[t].rstrip(". "))); continue
        b = builtin(t)
        if b is not None:
            sentences.append(TOPICS[t][3].format(**{k: str(v).rstrip(". ") if k == "a" else v for k, v in b.items()})); continue
        if TOPICS[t][1]:
            needs.append(TOPICS[t][1]); miss.append(t)
    if needs:
        return {"needs": needs, "topics": miss}
    return {"sentences": sentences} if sentences else None


def compose(sentences, greeting, signoff):
    body = "Thank you for getting back to me. " + " ".join(sentences) + "\n\nPlease let me know if you need anything else, and I would be glad to take it forward."
    return f"{greeting}\n\n{body}\n\n{signoff}"
