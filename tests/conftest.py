import pytest


@pytest.fixture(autouse=True)
def _sending_tests_run_on_any_day(monkeypatch):
    """Sending code is tested as if it were a weekday; the weekend rule has its own test (it removes this override)."""
    monkeypatch.setenv("NO_WEEKEND_SEND", "false")
