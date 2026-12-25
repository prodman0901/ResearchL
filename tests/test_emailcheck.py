import emailcheck as e


def test_good_addresses_pass():
    assert e.check("good.name@gmail.com", dns_check=False)[0]
    assert e.check("hr@acme.co.in", dns_check=False)[0]


def test_garbage_is_rejected():
    for a in ["a@1.0", "x@o123.ingest.sentry.io", "bybgnptut3@sentry.io", "abc123def456abc123def456abc123@gmail.com", "name@acme", "no at sign", "user@domain.com", "pic@2x.png"]:
        assert not e.check(a, dns_check=False)[0], a


def test_failed_recipient_is_read_from_the_bounce_not_from_random_text():
    raw = (b"From: Mail Delivery Subsystem <mailer-daemon@googlemail.com>\nTo: me@gmail.com\nSubject: Delivery Status Notification (Failure)\nContent-Type: text/plain\n\n"
           b"Address not found\nYour message wasn't delivered to dead.person@acme.com because the address couldn't be found.\nSee also help@support.google.com and me@gmail.com\n")
    a, permanent = e.failed_recipient(raw)
    assert a == "dead.person@acme.com" and permanent
