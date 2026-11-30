"""〈总览庚槽〉轨道丙：并发双抢「总览证映互斥」不得无锁双成。

编号 oreassay-07 · 案签总览假绿案 · 主链路「影子品位证不得在总览刷成已出证假绿」。
挂靠其它垂类行业 · 子方向港驳矿检交割。

并发争用占位键「总览证映互斥」：两路并发双请求只准一成一败，
败者只落争用事件，正式成功字段禁写，败方零正式改。
"""
from __future__ import annotations

import threading
from pathlib import Path

import os

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PYTHONPATH", str(ROOT / "backend"))

import db as dbmod

from app import app  # noqa: E402

EVAL_URL = "/api/dashboard/cert-eval"
MUTEX_KEY = "总览证映互斥"


@pytest.fixture(scope="module")
def client():
    prev = dbmod.DB_PATH
    dbmod.DB_PATH = ROOT / "data" / "test_dash_shadow_race.db"
    if dbmod.DB_PATH.exists():
        dbmod.DB_PATH.unlink()
    dbmod.init_db()
    with TestClient(app) as c:
        yield c
    dbmod.DB_PATH = prev


def _login(client, username, password):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_duel_eval_single_winner(client):
    """两路并发双请求抢求值写口：一成一败，败者仅落争用事件。"""
    ha = _login(client, "assayer", "assay123")
    hb = _login(client, "admin", "admin123")
    before = client.get("/api/dashboard", headers=ha).json()["official_grade_certs"]

    results: dict[str, int] = {}

    def fire(tag: str, headers: dict) -> None:
        with TestClient(app) as c:
            r = c.post(EVAL_URL, headers=headers, json={"note": f"duel-{tag}"})
            results[tag] = r.status_code

    threads = [
        threading.Thread(target=fire, args=("assayer", ha)),
        threading.Thread(target=fire, args=("admin", hb)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(results.values()) == [200, 409], f"无锁双成或双败：{results}"
    loser = "assayer" if results["assayer"] == 409 else "admin"
    winner = "admin" if loser == "assayer" else "assayer"

    locks = client.get("/api/locks", headers=ha).json()
    events = [e for e in locks if e["resource_key"] == MUTEX_KEY]
    acquires = [e for e in events if e["action"] == "acquire"]
    contentions = [e for e in events if e["action"] == "contention"]
    assert len(acquires) == 1 and acquires[0]["holder"] == winner
    assert len(contentions) == 1 and contentions[0]["holder"] == loser

    audits = client.get("/api/audit", headers=ha, params={"action": "dashboard.cert_eval"}).json()
    success = [a for a in audits if a["action"] == "dashboard.cert_eval"]
    assert len(success) == 1 and success[0]["actor"] == winner

    after = client.get("/api/dashboard", headers=ha).json()
    assert after["official_grade_certs"] == before
    assert after["cert_eval"]["latest"]["actor"] == winner

    retry_headers = hb if loser == "admin" else ha
    r = client.post(EVAL_URL, headers=retry_headers, json={"note": "loser-retry"})
    assert r.status_code == 409, "占位键仍由胜者持有，败者重试仍只得争用"
