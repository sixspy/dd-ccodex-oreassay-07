"""duel_dash_shadow_grade — 两路并发双请求抢「总览证映互斥」。

编号 oreassay-07 · 案签总览假绿案 · 主链路「影子品位证不得在总览刷成已出证假绿」。
挂靠其它垂类行业 · 子方向港驳矿检交割。

扫描无锁双抢：两路并发求值只准一成一败；败者只落争用事件，正式成功字段禁写。
退出码 0 = 一成一败且正式位零增；非 0 = 无锁双成或双败，打回。
"""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import db as dbmod  # noqa: E402

dbmod.DB_PATH = ROOT / "data" / "duel_dash_shadow_grade.db"
if dbmod.DB_PATH.exists():
    dbmod.DB_PATH.unlink()

from app import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

EVAL_URL = "/api/dashboard/cert-eval"
MUTEX_KEY = "总览证映互斥"


def _login(client, username, password):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['token']}"}


def main() -> int:
    dbmod.init_db()
    with TestClient(app) as client:
        ha = _login(client, "assayer", "assay123")
        hb = _login(client, "admin", "admin123")
        before = client.get("/api/dashboard", headers=ha).json()["official_grade_certs"]

        results: dict[str, int] = {}

        def fire(tag: str, headers: dict) -> None:
            with TestClient(app) as c:
                results[tag] = c.post(EVAL_URL, headers=headers, json={"note": f"duel-{tag}"}).status_code

        threads = [
            threading.Thread(target=fire, args=("assayer", ha)),
            threading.Thread(target=fire, args=("admin", hb)),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        print(f"[duel] 两路并发结果: {results}")
        if sorted(results.values()) != [200, 409]:
            print("[duel] 打回：无锁双成或双败，求值写口互斥失效")
            return 1
        loser = "assayer" if results["assayer"] == 409 else "admin"
        winner = "admin" if loser == "assayer" else "assayer"
        print(f"[duel] 胜者 {winner} 占位「{MUTEX_KEY}」，败者 {loser} 仅落争用事件")

        locks = client.get("/api/locks", headers=ha).json()
        events = [e for e in locks if e["resource_key"] == MUTEX_KEY]
        for e in events:
            print(f"[duel] 锁事件 {e['action']:<10} holder={e['holder']}")
        acquires = [e for e in events if e["action"] == "acquire"]
        contentions = [e for e in events if e["action"] == "contention"]
        if not (len(acquires) == 1 and acquires[0]["holder"] == winner):
            print("[duel] 打回：占位键 acquire 不唯一或持有者非胜者")
            return 1
        if not (len(contentions) == 1 and contentions[0]["holder"] == loser):
            print("[duel] 打回：败者争用事件缺失或越权")
            return 1

        audits = client.get("/api/audit", headers=ha, params={"action": "dashboard.cert_eval"}).json()
        success = [a for a in audits if a["action"] == "dashboard.cert_eval"]
        if not (len(success) == 1 and success[0]["actor"] == winner):
            print("[duel] 打回：正式成功字段非胜者所书")
            return 1

        dash = client.get("/api/dashboard", headers=ha).json()
        print(
            f"[duel] 总览证类分栏: 正式 {dash['official_grade_certs']} · "
            f"影子 {dash['shadow_grade_certs']} · 作废 {dash['voided_grade_certs']}"
        )
        if dash["official_grade_certs"] != before:
            print("[duel] 打回：败方改写正式位")
            return 1
        print("[duel] 收口：一成一败，败方零正式改，影子证未映正式绿")
        return 0


if __name__ == "__main__":
    sys.exit(main())
