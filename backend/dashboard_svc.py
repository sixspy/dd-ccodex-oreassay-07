"""化验台总览。"""
from __future__ import annotations

import os
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth import current_user, require_roles
from db import PRODUCT_META, audit, connect, record_change, row_to_dict
from locks import try_acquire
from models import H3_CANDIDATES, SKELETON
from policies import count_official_certs

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])

# 总览证映正确性口径专篇（与封批写口径分篇，两边不得混用）。
# 中控当值只认甲路径一种求值写口：影子证映正式绿时整笔拒写总览指标，看板正式位零增回滚。
EVAL_MUTEX_KEY = "总览证映互斥"
EVAL_ENTITY = "dashboard_cert_eval"
EVAL_WRITE_PATH = "甲路径·影子映正式绿整笔拒写"
OFFICIAL_CALIBER = "cert_kind=official AND status=active"
SHADOW_CALIBER = "cert_kind=shadow AND status=active"


class CertEvalBody(BaseModel):
    official_kinds: list[str] = Field(default_factory=lambda: ["official"])
    note: str = ""


def _cert_columns(conn) -> dict:
    """证类分栏联查：正式、影子、作废三栏分算，影子栏永不并入正式绿。"""
    row = conn.execute(
        """
        SELECT
          SUM(CASE WHEN cert_kind='official' AND status='active' THEN 1 ELSE 0 END) official,
          SUM(CASE WHEN cert_kind='shadow' AND status='active' THEN 1 ELSE 0 END) shadow,
          SUM(CASE WHEN status='voided' OR cert_kind='voided' THEN 1 ELSE 0 END) voided,
          COUNT(*) total
        FROM grade_certs
        """
    ).fetchone()
    return {
        "official": int(row["official"] or 0),
        "shadow": int(row["shadow"] or 0),
        "voided": int(row["voided"] or 0),
        "total": int(row["total"] or 0),
    }


def _eval_caliber() -> dict:
    """求值配置随班附出：误映须可追责到求值口径。"""
    return {
        "write_path": EVAL_WRITE_PATH,
        "mutex_key": EVAL_MUTEX_KEY,
        "official_caliber": OFFICIAL_CALIBER,
        "shadow_caliber": SHADOW_CALIBER,
        "shadow_as_official": False,
    }


@router.get("")
def dashboard(user=Depends(current_user)):
    with connect() as conn:
        def c(sql: str, args=()) -> int:
            return conn.execute(sql, args).fetchone()[0]

        lots_by = {
            r["status"]: r["c"]
            for r in conn.execute("SELECT status, COUNT(*) c FROM ore_lots GROUP BY status").fetchall()
        }
        cols = _cert_columns(conn)
        latest_eval = conn.execute(
            "SELECT * FROM audit_logs WHERE action='dashboard.cert_eval' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return {
            "product": PRODUCT_META["name"],
            "domain": PRODUCT_META["domain"],
            "sub": PRODUCT_META["sub"],
            "skeleton": SKELETON,
            "h3_candidates": list(H3_CANDIDATES),
            "mines": c("SELECT COUNT(*) FROM mines"),
            "ore_lots": c("SELECT COUNT(*) FROM ore_lots"),
            "lots_by_status": lots_by,
            "samples_sealed": c("SELECT COUNT(*) FROM sample_seals WHERE status='sealed'"),
            "samples_draft": c("SELECT COUNT(*) FROM sample_seals WHERE status='draft'"),
            "official_grade_certs": cols["official"],
            "shadow_grade_certs": cols["shadow"],
            "voided_grade_certs": cols["voided"],
            "cert_eval": {
                **_eval_caliber(),
                "latest": row_to_dict(latest_eval) if latest_eval else None,
            },
            "moisture_locked": c("SELECT COUNT(*) FROM moisture_cuts WHERE status='locked'"),
            "settle_posted": c("SELECT COUNT(*) FROM settle_tonnes WHERE status='posted'"),
            "ship_released": c("SELECT COUNT(*) FROM ship_releases WHERE status='released'"),
            "assay_running": c("SELECT COUNT(*) FROM assay_runs WHERE status='running'"),
            "open_rejects": c("SELECT COUNT(*) FROM reject_reasays WHERE status='open'"),
            "lab_benches": c("SELECT COUNT(*) FROM lab_benches"),
        }


@router.post("/cert-eval")
def evaluate_cert_mapping(body: CertEvalBody, user=Depends(require_roles("assayer", "admin"))):
    """总览证映求值写口（当值唯一）：证类分栏联查对账，影子映正式绿整笔拒写。"""
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")  # 求值写口串行化，禁无锁双成
        if not try_acquire(conn, EVAL_MUTEX_KEY, user["username"], "总览证映求值占位"):
            # 并发败者只落争用事件，正式成功字段禁写
            code = f"LKC-{int(time.time() * 1000) % 10_000_000:07d}-{os.urandom(2).hex()}"
            conn.execute(
                "INSERT INTO lock_events(code,resource_key,holder,action,reason,created_at) "
                "VALUES(?,?,?,?,?,?)",
                (code, EVAL_MUTEX_KEY, user["username"], "contention", "总览证映互斥争用败者", time.time()),
            )
            conn.commit()
            raise HTTPException(409, "总览证映互斥：求值写口被占用，败者仅落争用事件")

        kinds = sorted(set(body.official_kinds) or {"official"})
        if kinds != ["official"]:
            # 甲路径：影子证映正式绿 → 整笔拒写总览指标，正式位零增回滚，口径留痕追责
            before = count_official_certs(conn)
            audit(
                conn,
                user["username"],
                "dashboard.cert_eval.rejected",
                EVAL_MUTEX_KEY,
                f"非法求值口径 official_kinds={kinds}，影子不得映正式绿，整笔拒写",
            )
            conn.commit()
            if count_official_certs(conn) != before:
                raise HTTPException(500, "正式证计数异常")
            raise HTTPException(409, "影子证不得映正式绿：整笔拒写总览指标")

        before = count_official_certs(conn)
        cols = _cert_columns(conn)
        # 求值配置与证类联查对账，禁旁路齐绿
        if cols["official"] != before or cols["official"] + cols["shadow"] + cols["voided"] != cols["total"]:
            conn.rollback()
            raise HTTPException(500, "证类分栏对账不平，求值拒写")
        audit(
            conn,
            user["username"],
            "dashboard.cert_eval",
            EVAL_MUTEX_KEY,
            f"口径 正式[{OFFICIAL_CALIBER}] 影子[{SHADOW_CALIBER}]；"
            f"正式{cols['official']} 影子{cols['shadow']} 作废{cols['voided']}",
        )
        eval_audit_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        record_change(
            conn,
            EVAL_ENTITY,
            eval_audit_id,
            "cert_eval",
            "",
            f"official={cols['official']};shadow={cols['shadow']};voided={cols['voided']}",
            user["username"],
        )
        conn.commit()
        return {
            "ok": True,
            **_eval_caliber(),
            "holder": user["username"],
            "official_grade_certs": cols["official"],
            "shadow_grade_certs": cols["shadow"],
            "voided_grade_certs": cols["voided"],
            "note": body.note,
        }
