"""高速绿通查验复核入口实验基线样例数据与脏场景数据装载器。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, Optional

DEFAULT_TOL_SEED_REL = Path("sample_data/baseline_seed.json")
DEFAULT_TOL_DIRTY_REL = Path("sample_data/dirty_scenario.json")


def locate_tol_asset(rel_path: Path) -> Path:
    """从当前工作目录或包上级目录定位样例 JSON 文件。"""
    if rel_path.is_file():
        return rel_path
    pkg_root = Path(__file__).resolve().parents[2]
    candidate = pkg_root / rel_path
    if candidate.is_file():
        return candidate
    raise FileNotFoundError(f"TOL_ASSET_NOT_FOUND:{rel_path}")


def load_tol_dirty_bundle(path: Optional[Path] = None) -> Dict[str, Any]:
    """读取脏数据演练包（含脏查询、零结果查询与含坏行的暂存批次）。"""
    target = Path(path) if path is not None else locate_tol_asset(DEFAULT_TOL_DIRTY_REL)
    return json.loads(target.read_text(encoding="utf-8"))


def _seed_tol_is_populated(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT COUNT(1) FROM tol_active_appeals").fetchone()
    return bool(row and int(row[0]) > 0)


def load_tol_baseline_seed(
    conn: sqlite3.Connection,
    seed_path: Optional[Path] = None,
    force: bool = False,
) -> Dict[str, Any]:
    """幂等装载高速绿通查验复核入口实验基线词典、主目录、限制项、授权与遥测读数。"""
    if _seed_tol_is_populated(conn) and not force:
        cat_cnt = int(conn.execute("SELECT COUNT(1) FROM tol_active_appeals").fetchone()[0])
        return {"seeded": False, "reason": "already_populated", "appeals_count": cat_cnt}

    target = Path(seed_path) if seed_path is not None else locate_tol_asset(DEFAULT_TOL_SEED_REL)
    payload = json.loads(target.read_text(encoding="utf-8"))
    init_at = str(payload.get("seeded_at", "2026-12-01T00:00:00Z"))

    with conn:
        if force:
            for tbl in (
                "tol_lexicon_rules",
                "tol_active_appeals",
                "tol_staged_appeals",
                "tol_catalog_snapshots",
                "tol_restriction_rules",
                "tol_telemetry_feed",
                "tol_issued_receipts",
                "tol_runtime_state",
            ):
                conn.execute(f"DELETE FROM {tbl}")
            for slot in ("lexicon", "catalog", "restriction", "telemetry"):
                conn.execute(
                    "INSERT OR REPLACE INTO tol_edition_ledger (tol_domain_slot, tol_generation, tol_updated_at) VALUES (?, ?, ?)",
                    (slot, 1, init_at),
                )

        for rule in payload.get("lexicon", []):
            conn.execute(
                "INSERT OR REPLACE INTO tol_lexicon_rules "
                "(tol_rule_id, tol_alias_src, tol_canon_dst, tol_rule_prio, tol_equiv_grp, tol_eff_start, tol_eff_end) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    str(rule["rule_id"]),
                    str(rule["source"]),
                    str(rule["canonical"]),
                    int(rule.get("priority", 10)),
                    str(rule.get("equiv_group", "")),
                    str(rule.get("eff_start", "2026-01-01T00:00:00Z")),
                    str(rule.get("eff_end", "2027-01-01T00:00:00Z")),
                ),
            )

        snapshot_items = []
        for row in payload.get("items", []):
            extra = dict(row.get("extra_meta", {}))
            tags = list(row.get("tags", []))
            conn.execute(
                "INSERT OR REPLACE INTO tol_active_appeals "
                "(lane_id, appeal_title, plaza_region, appeal_code, appeal_tags_json, pass_latency_ms, "
                "tol_base_score, appeal_exp_pos, appeal_is_new, tol_win_start, tol_win_end, appeal_meta_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    str(row["item_id"]),
                    str(row["title"]),
                    str(row["zone"]),
                    str(row["code"]),
                    json.dumps(tags, ensure_ascii=False),
                    float(row["base_metric"]),
                    float(row["base_score"]),
                    int(row.get("exposure_pos", 1)),
                    1 if row.get("is_new", False) else 0,
                    str(row.get("window_start", "2026-01-01T00:00:00Z")),
                    str(row.get("window_end", "2027-06-01T00:00:00Z")),
                    json.dumps(extra, ensure_ascii=False),
                ),
            )
            snapshot_items.append(
                {
                    "lane_id": str(row["item_id"]),
                    "title": str(row["title"]),
                    "plaza_region": str(row["zone"]),
                    "spec_code": str(row["code"]),
                    "tags": tags,
                    "pass_latency_ms": float(row["base_metric"]),
                    "tol_base_score": float(row["base_score"]),
                    "exposure_pos": int(row.get("exposure_pos", 1)),
                    "is_new": bool(row.get("is_new", False)),
                    "window_start": str(row.get("window_start", "2026-01-01T00:00:00Z")),
                    "window_end": str(row.get("window_end", "2027-06-01T00:00:00Z")),
                    "extra_meta": extra,
                }
            )

        conn.execute(
            "INSERT OR REPLACE INTO tol_catalog_snapshots (tol_generation, tol_source_action, tol_updated_at, tol_snapshot_json) "
            "VALUES (?, ?, ?, ?)",
            (1, "seed_baseline", init_at, json.dumps(snapshot_items, ensure_ascii=False)),
        )

        for rest in payload.get("restrictions", []):
            conn.execute(
                "INSERT OR REPLACE INTO tol_restriction_rules "
                "(lane_id, tol_block_reason, tol_win_start, tol_win_end, tol_is_blocked) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    str(rest["item_id"]),
                    str(rest.get("reason", "TOL_HOLD")),
                    str(rest.get("win_start", "2026-01-01T00:00:00Z")),
                    str(rest.get("win_end", "2027-01-01T00:00:00Z")),
                    1 if rest.get("suspended", True) else 0,
                ),
            )

        for grant in payload.get("grants", []):
            uid = str(grant["user_id"]).strip()
            if uid:
                conn.execute(
                    "INSERT OR REPLACE INTO tol_runtime_state (tol_state_key, tol_state_json, tol_updated_at) "
                    "VALUES (?, ?, ?)",
                    (f"tol_grant:{uid}", json.dumps(grant, ensure_ascii=False), init_at),
                )

        for pt in payload.get("telemetry", []):
            conn.execute(
                "INSERT INTO tol_telemetry_feed "
                "(lane_id, tol_obs_val, tol_obs_unit, tol_schema_ver, tol_sampled_at, tol_arrived_at, "
                "tol_exp_arm, tol_arm_impr, tol_arm_fail) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    str(pt["item_id"]),
                    float(pt["value"]),
                    str(pt.get("unit", "ms")),
                    str(pt.get("schema_ver", "v2")),
                    str(pt.get("sampled_at", init_at)),
                    str(pt.get("ingested_at", init_at)),
                    str(pt.get("arm", "")),
                    int(pt.get("exposures", 0)),
                    int(pt.get("failures", 0)),
                ),
            )

        conn.execute(
            "INSERT OR REPLACE INTO tol_runtime_state (tol_state_key, tol_state_json, tol_updated_at) VALUES (?, ?, ?)",
            ("tol_telemetry_schema", "v2", init_at),
        )

    return {
        "seeded": True,
        "lexicon_count": len(payload.get("lexicon", [])),
        "appeals_count": len(payload.get("items", [])),
        "restriction_count": len(payload.get("restrictions", [])),
        "telemetry_count": len(payload.get("telemetry", [])),
        "grant_count": len(payload.get("grants", [])),
    }
