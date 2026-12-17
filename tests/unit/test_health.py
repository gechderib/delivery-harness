from fastapi.testclient import TestClient

from harness import main


def _client(monkeypatch, pg: bool, rd: bool):
    async def fake_pg(_): return pg
    async def fake_rd(_): return rd
    monkeypatch.setattr(main, "check_database", fake_pg)
    monkeypatch.setattr(main, "check_redis", fake_rd)
    return TestClient(main.create_app())


def test_health_ok(monkeypatch):
    r = _client(monkeypatch, True, True).get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_health_degraded_reports_not_crashes(monkeypatch):
    r = _client(monkeypatch, False, True).get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "degraded" and r.json()["database"] is False
