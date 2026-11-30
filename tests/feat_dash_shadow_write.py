"""〈总览庚槽〉轨道甲：影子证写路径不得染指总览正式位指标。

编号 oreassay-07 · 案签总览假绿案 · 主链路「影子品位证不得在总览刷成已出证假绿」。
挂靠其它垂类行业 · 子方向港驳矿检交割。

甲路径：影子证映正式绿时整笔拒写总览指标，看板正式位零增回滚。
中控当值只认一种求值写口，禁双标齐绿。
"""
from __future__ import annotations

import os
import time
from pathlib import Path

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
    dbmod.DB_PATH = ROOT / "data" / "test_dash_shadow_write.db"
    if dbmod.DB_PATH.exists():
        dbmod.DB_PATH.unlink()
    dbmod.init_db()
    with TestClient(app) as c:
        yield c
    dbmod.DB_PATH = prev


def _login(client, username="assayer", password="assay123"):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _dash(client, h):
    r = client.get("/api/dashboard", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _official_count(client, h):
    rows = client.get("/api/grades", headers=h).json()
    return sum(1 for g in rows if g["cert_kind"] == "official" and g["status"] == "active")


def test_shadow_cert_zero_official_increment(client):
    """影子证落账：总览正式位零增，影子栏单列分算。"""
    h = _login(client)
    before = _dash(client, h)
    code = f"GC-SH-W{int(time.time())}-{os.urandom(2).hex()}"
    r = client.post(
        "/api/grades/shadow",
        headers=h,
        json={"code": code, "sample_id": 2, "assay_run_id": 5, "cu_grade": 19.9},
    )
    assert r.status_code == 200, r.text
    assert r.json()["cert_kind"] == "shadow"
    after = _dash(client, h)
    assert after["official_grade_certs"] == before["official_grade_certs"]
    assert after["shadow_grade_certs"] == before["shadow_grade_certs"] + 1
    assert _official_count(client, h) == before["official_grade_certs"]


def test_cert_eval_single_write_path_separates_columns(client):
    """求值写口唯一：证类分栏求值，影子不得并入正式绿，沿革可追责。"""
    h = _login(client)
    r = client.post(EVAL_URL, headers=h, json={"note": "轨道甲求值"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mutex_key"] == MUTEX_KEY
    assert body["shadow_as_official"] is False
    assert body["official_grade_certs"] == _official_count(client, h)
    dash = _dash(client, h)
    assert dash["official_grade_certs"] == body["official_grade_certs"]
    assert dash["shadow_grade_certs"] == body["shadow_grade_certs"]
    assert dash["cert_eval"]["mutex_key"] == MUTEX_KEY
    assert dash["cert_eval"]["latest"]["action"] == "dashboard.cert_eval"
    lineage = client.get("/api/history/cert-eval", headers=h).json()
    assert lineage, "求值沿革须留痕"
    assert "official=" in lineage[0]["new_value"] and "shadow=" in lineage[0]["new_value"]


def test_shadow_mapped_official_rejected_wholesale(client):
    """甲路径：求值口径把影子映正式绿 → 整笔拒写，正式位零增回滚，口径可追责。"""
    h = _login(client)
    before = _dash(client, h)["official_grade_certs"]
    r = client.post(EVAL_URL, headers=h, json={"official_kinds": ["official", "shadow"]})
    assert r.status_code == 409, r.text
    assert _dash(client, h)["official_grade_certs"] == before
    audits = client.get("/api/audit", headers=h, params={"action": "cert_eval"}).json()
    rejected = [a for a in audits if a["action"] == "dashboard.cert_eval.rejected"]
    assert rejected, "误映须留追责审计"
    assert "shadow" in rejected[0]["detail"]


def test_cert_eval_viewer_forbidden(client):
    """求值写口只认当值角色，只读席不得求值。"""
    h = _login(client, "viewer", "viewer123")
    r = client.post(EVAL_URL, headers=h, json={})
    assert r.status_code == 403, r.text
