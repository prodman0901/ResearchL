import emailverify as ev


def make(monkeypatch, rcpt_map, mx="mx.example-co.com", catchall=False, up=True):
    monkeypatch.setattr(ev, "_mx_host", lambda d: mx)
    def rcpt(addr, host):
        if addr.split("@")[0].isalpha() and len(addr.split("@")[0]) == 16: return ("ok", "250 ok") if catchall else ("no", "550 5.1.1 user unknown")
        return rcpt_map.get(addr, ("no", "550 5.1.1 user unknown"))
    monkeypatch.setattr(ev, "_rcpt", rcpt); monkeypatch.setattr(ev.time, "sleep", lambda s: None)
    v = ev.Verifier(None); v.smtp_up = up; return v


def test_valid_mailbox(monkeypatch):
    v = make(monkeypatch, {"jane@acme-co.com": ("ok", "250")})
    assert v.verify("jane@acme-co.com")[0] == "valid" and v.gate("jane@acme-co.com") == (True, "")


def test_missing_mailbox_is_invalid_and_never_sent(monkeypatch):
    v = make(monkeypatch, {})
    st, _ = v.verify("ghost@acme-co.com"); assert st == "invalid"
    assert v.gate("ghost@acme-co.com")[0] is False and not v.gate("ghost@acme-co.com")[1].startswith("unverified")


def test_catch_all_is_risky_and_held_in_strict(monkeypatch):
    v = make(monkeypatch, {"a@acme-co.com": ("ok", "250")}, catchall=True)
    assert v.verify("a@acme-co.com")[0] == "risky"
    monkeypatch.setattr(ev, "MODE", "strict"); ok, why = v.gate("a@acme-co.com", published=True); assert not ok and why.startswith("unverified")


def test_relaxed_lets_published_risky_through_but_never_guessed(monkeypatch):
    v = make(monkeypatch, {"a@acme-co.com": ("ok", "250")}, catchall=True)
    monkeypatch.setattr(ev, "MODE", "relaxed")
    assert v.gate("a@acme-co.com", published=True)[0] is True and v.gate("a@acme-co.com", published=False)[0] is False


def test_smtp_blocked_drops_to_relaxed_for_published_only(monkeypatch):
    v = make(monkeypatch, {}, up=False); v.cache["b@acme-co.com"] = ("risky", "x", ev._now().strftime("%Y-%m-%d %H:%M"))
    monkeypatch.setattr(ev, "MODE", "strict")
    assert v.gate("b@acme-co.com", published=True)[0] is True and v.gate("b@acme-co.com", published=False)[0] is False


def test_no_mail_server_and_bad_syntax(monkeypatch):
    v = make(monkeypatch, {}, mx="")
    assert v.verify("who@nowhere-co.com")[0] == "invalid" and v.verify("junk")[0] == "invalid"


def test_server_that_does_not_answer_is_risky(monkeypatch):
    v = make(monkeypatch, {"c@acme-co.com": ("unknown", "Timeout")})
    assert v.verify("c@acme-co.com")[0] == "risky"


def test_results_are_cached(monkeypatch):
    v = make(monkeypatch, {"d@acme-co.com": ("ok", "250")}); v.verify("d@acme-co.com"); n = v.stats["valid"]
    v.verify("d@acme-co.com"); assert v.stats["valid"] == n and v.stats["cached"] == 1


def test_failed_dns_lookup_is_not_remembered(monkeypatch):
    monkeypatch.setattr(ev.time, "sleep", lambda s: None); ev._mx.clear()
    v = ev.Verifier(None); monkeypatch.setattr(ev, "_mx_host", lambda d: "?")
    assert v.verify("x@acme-co.com") == ("risky", "dns unavailable") and "x@acme-co.com" not in v.cache
    v.cache["y@acme-co.com"] = ("risky", "dns unavailable", ev._now().strftime("%Y-%m-%d %H:%M"))
    assert v._fresh("y@acme-co.com") is None


def test_temporary_server_trouble_expires_after_a_day(monkeypatch):
    v = ev.Verifier(None)
    old = (ev._now() - ev.dt.timedelta(days=2)).strftime("%Y-%m-%d %H:%M")
    v.cache["z@acme-co.com"] = ("risky", "server did not confirm: Timeout", old)
    assert v._fresh("z@acme-co.com") is None
