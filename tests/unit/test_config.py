from harness.config import Settings


def test_guardrail_defaults_are_safe(monkeypatch):
    for k in ("TEST_MODE_ONLY", "RUN_BUDGET_USD", "APPROVAL_LIMIT_USD"):
        monkeypatch.delenv(k, raising=False)
    s = Settings(_env_file=None)
    assert s.test_mode_only is True
    assert s.run_budget_usd > 0
    assert s.approval_limit_usd == 250.0
