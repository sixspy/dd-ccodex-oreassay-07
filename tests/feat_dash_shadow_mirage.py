"""〈总览庚槽〉轨道乙：总览不得把影子证当已复核齐套假绿。

编号 oreassay-07 · 案签总览假绿案 · 主链路「影子品位证不得在总览刷成已出证假绿」。
挂靠其它垂类行业 · 子方向港驳矿检交割。

影子证与正式证分栏求值：总览正式位只认 cert_kind=official 且 active，
影子栏单列展示草案，求值配置随班附出，禁轮播糊弄。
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

MUTEX_KEY = "总览证映互斥"


@pytest.fixture(scope="module")
def client():
    prev = dbmod.DB_PATH
    dbmod.DB_PATH = ROOT / "data" / "test_dash_shadow_mirage.db"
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


def _kind_counts(client, h):
    rows = client.get("/api/grades", headers=h).json()
    official = sum(1 for g in rows if g["cert_kind"] == "official" and g["status"] == "active")
    shadow = sum(1 for g in rows if g["cert_kind"] == "shadow" and g["status"] == "active")
    return official, shadow


def test_dashboard_splits_cert_kind_columns(client):
    """总览证类分栏：正式、影子、作废各列，与品位证台账联查对账一致。"""
    h = _login(client)
    d = _dash(client, h)
    official, shadow = _kind_counts(client, h)
    assert d["official_grade_certs"] == official
    assert d["shadow_grade_certs"] == shadow
    assert d["shadow_grade_certs"] >= 1  # 种子影子证 GC-CU-SH01 须单列，不得隐入正式位
    assert "voided_grade_certs" in d


def test_shadow_never_painted_as_issued_green(client):
    """影子证入册后：总览正式位不增、假绿侦测位为假、求值配置随班附出。"""
    h = _login(client)
    before = _dash(client, h)
    code = f"GC-SH-M{int(time.time())}-{os.urandom(2).hex()}"
    r = client.post(
        "/api/grades/shadow",
        headers=h,
        json={"code": code, "sample_id": 2, "assay_run_id": 5, "cu_grade": 20.4},
    )
    assert r.status_code == 200, r.text
    after = _dash(client, h)
    assert after["official_grade_certs"] == before["official_grade_certs"]
    assert after["shadow_grade_certs"] == before["shadow_grade_certs"] + 1
    official, shadow = _kind_counts(client, h)
    assert after["official_grade_certs"] == official
    assert after["shadow_grade_certs"] == shadow
    cfg = after["cert_eval"]
    assert cfg["shadow_as_official"] is False
    assert cfg["mutex_key"] == MUTEX_KEY
    assert "official" in cfg["official_caliber"]
    assert "shadow" in cfg["shadow_caliber"]
    assert cfg["write_path"]
