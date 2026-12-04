import json
import sqlite3
from typing import Any, Dict, List, Optional, Sequence

from tollappeal.lane_catalog.contracts import AppealLaneCatalogItem
from tollappeal.policy_freeze_gate.contracts import (
    AppealLaneAccessGrant,
    AppealLaneRestrictionRule,
    AppealLaneVisibilitySnapshot,
)
from tollappeal.policy_freeze_gate.lane_guard import tol_evaluate_visibility


class AppealLaneRestrictionService:
    def __init__(self, tol_conn: sqlite3.Connection) -> None:
        self._tol_conn = tol_conn

    def current_tol_rest_gen(self) -> int:
        tol_row = self._tol_conn.execute(
            "SELECT tol_generation FROM tol_edition_ledger WHERE tol_domain_slot = ?",
            ("restriction",),
        ).fetchone()
        return int(tol_row[0]) if tol_row else 1

    def list_tol_restrictions(self) -> List[AppealLaneRestrictionRule]:
        tol_rows = self._tol_conn.execute(
            "SELECT lane_id, tol_block_reason, tol_win_start, tol_win_end, tol_is_blocked "
            "FROM tol_restriction_rules ORDER BY lane_id ASC, tol_win_start ASC"
        ).fetchall()
        return [
            AppealLaneRestrictionRule(
                lane_id=r[0],
                tol_block_reason=r[1],
                tol_win_start=r[2],
                tol_win_end=r[3],
                tol_is_blocked=bool(r[4]),
            )
            for r in tol_rows
        ]

    def set_tol_restriction(self, tol_payload: Dict[str, Any], tol_at: str) -> Dict[str, Any]:
        tol_tid = str(tol_payload.get("lane_id", tol_payload.get("item_id", ""))).strip()
        tol_rc = str(tol_payload.get("reason", tol_payload.get("reason_code", "TOL_MANUAL_HOLD"))).strip()
        tol_ws = str(tol_payload.get("win_start", "2026-01-01T00:00:00Z")).strip()
        tol_we = str(tol_payload.get("win_end", "2027-01-01T00:00:00Z")).strip()
        tol_sp = bool(tol_payload.get("suspended", True))
        if not tol_tid or tol_we <= tol_ws:
            raise ValueError("TOL_INVALID_RESTRICTION")
        with self._tol_conn:
            self._tol_conn.execute(
                "INSERT INTO tol_restriction_rules (lane_id, tol_block_reason, tol_win_start, tol_win_end, tol_is_blocked) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(lane_id, tol_win_start) DO UPDATE SET "
                "tol_block_reason=excluded.tol_block_reason, tol_win_end=excluded.tol_win_end, tol_is_blocked=excluded.tol_is_blocked",
                (tol_tid, tol_rc, tol_ws, tol_we, 1 if tol_sp else 0),
            )
            self._tol_conn.execute(
                "UPDATE tol_edition_ledger SET tol_generation = tol_generation + 1, tol_updated_at = ? WHERE tol_domain_slot = ?",
                (tol_at, "restriction"),
            )
        return {"lane_id": tol_tid, "suspended": tol_sp, "restriction_generation": self.current_tol_rest_gen()}

    def upsert_tol_grant(self, tol_payload: Dict[str, Any], tol_at: str) -> Dict[str, Any]:
        tol_uid = str(tol_payload.get("user_id", "")).strip()
        tol_ten = str(tol_payload.get("tenant", "")).strip()
        tol_rol = str(tol_payload.get("role", "")).strip()
        tol_ws = str(tol_payload.get("win_start", "2026-01-01T00:00:00Z")).strip()
        tol_we = str(tol_payload.get("win_end", "2027-01-01T00:00:00Z")).strip()
        tol_rev = bool(tol_payload.get("revoked", False))
        if not tol_uid or tol_we <= tol_ws:
            raise ValueError("TOL_INVALID_GRANT")
        tol_k = f"tol_grant:{tol_uid}"
        tol_doc = json.dumps(
            {"user_id": tol_uid, "tenant": tol_ten, "role": tol_rol, "win_start": tol_ws, "win_end": tol_we, "revoked": tol_rev},
            ensure_ascii=False,
        )
        with self._tol_conn:
            self._tol_conn.execute(
                "INSERT INTO tol_runtime_state (tol_state_key, tol_state_json, tol_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(tol_state_key) DO UPDATE SET tol_state_json=excluded.tol_state_json, tol_updated_at=excluded.tol_updated_at",
                (tol_k, tol_doc, tol_at),
            )
            self._tol_conn.execute(
                "UPDATE tol_edition_ledger SET tol_generation = tol_generation + 1, tol_updated_at = ? WHERE tol_domain_slot = ?",
                (tol_at, "restriction"),
            )
        return {"user_id": tol_uid, "revoked": tol_rev, "restriction_generation": self.current_tol_rest_gen()}

    def get_tol_grant(self, tol_uid: Optional[str]) -> Optional[AppealLaneAccessGrant]:
        if not tol_uid:
            return None
        tol_row = self._tol_conn.execute(
            "SELECT tol_state_json FROM tol_runtime_state WHERE tol_state_key = ?",
            (f"tol_grant:{tol_uid}",),
        ).fetchone()
        if tol_row is None:
            return None
        tol_d = json.loads(tol_row[0])
        return AppealLaneAccessGrant(
            tol_user_id=str(tol_d["user_id"]),
            tol_tenant=str(tol_d["tenant"]),
            tol_role=str(tol_d["role"]),
            tol_win_start=str(tol_d["win_start"]),
            tol_win_end=str(tol_d["win_end"]),
            tol_revoked=bool(tol_d["revoked"]),
        )

    def evaluate_tol_items(
        self,
        lane_entries: Sequence[AppealLaneCatalogItem],
        tol_at: str,
        tol_uid: Optional[str] = None,
    ) -> AppealLaneVisibilitySnapshot:
        tol_gr = self.get_tol_grant(tol_uid)
        tol_vids, tol_blk, tol_am, tol_mr = tol_evaluate_visibility(
            lane_entries, self.list_tol_restrictions(), tol_at, tol_grant=tol_gr
        )
        return AppealLaneVisibilitySnapshot(
            tol_rest_gen=self.current_tol_rest_gen(),
            tol_visible_ids=tuple(tol_vids),
            tol_blocked=tuple(tol_blk),
            tol_all_masked=tol_am,
            tol_mask_reason=tol_mr,
        )
