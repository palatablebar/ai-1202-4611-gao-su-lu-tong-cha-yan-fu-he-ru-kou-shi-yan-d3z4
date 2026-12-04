import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, Optional

from tollappeal.appeal_parser.contracts import AppealLaneParsedQuery
from tollappeal.policy_freeze_gate.contracts import AppealLaneVisibilitySnapshot
from tollappeal.experiment_router.contracts import AppealLaneRankingPlan
from tollappeal.guardrail_ledger.contracts import AppealLaneEditionVector, AppealLaneReceiptCheck, GuardrailTicket
from tollappeal.guardrail_ledger.exp_receipt import (
    tol_atomic_write_json,
    tol_build_receipt_id,
    tol_compare_editions,
    tol_compute_edition_digest,
)


class AppealLaneStaleReceiptError(RuntimeError):
    def __init__(self, tol_chk: AppealLaneReceiptCheck) -> None:
        super().__init__(tol_chk.tol_block_reason)
        self.tol_check = tol_chk


class AppealLaneAuditService:
    def __init__(self, tol_conn: sqlite3.Connection) -> None:
        self._tol_conn = tol_conn

    def read_tol_editions(self) -> AppealLaneEditionVector:
        tol_rows = self._tol_conn.execute("SELECT tol_domain_slot, tol_generation FROM tol_edition_ledger").fetchall()
        tol_vals = {str(sl): int(gn) for sl, gn in tol_rows}
        return AppealLaneEditionVector(
            tol_lex_g=tol_vals.get("lexicon", 1),
            tol_cat_g=tol_vals.get("catalog", 1),
            tol_res_g=tol_vals.get("restriction", 1),
            tol_tel_g=tol_vals.get("telemetry", 1),
        )

    def issue_tol_receipt(
        self,
        tol_parsed: AppealLaneParsedQuery,
        tol_vis: AppealLaneVisibilitySnapshot,
        tol_plan: AppealLaneRankingPlan,
        tol_cat_gen: int,
        tol_tel_gen: int,
        tol_at: str,
        tol_export: Optional[Path] = None,
    ) -> GuardrailTicket:
        tol_editions = AppealLaneEditionVector(
            tol_lex_g=tol_parsed.tol_lex_gen,
            tol_cat_g=tol_cat_gen,
            tol_res_g=tol_vis.tol_rest_gen,
            tol_tel_g=tol_tel_gen,
        )
        tol_iids = tuple(e.lane_id for e in tol_plan.tol_entries)
        tol_dig = tol_compute_edition_digest(tol_editions, tol_iids, tol_plan.tol_outcome_code)
        tol_rid = tol_build_receipt_id(tol_at, tol_parsed.appeal_query, tol_dig)
        with self._tol_conn:
            self._tol_conn.execute(
                "INSERT OR REPLACE INTO tol_issued_receipts "
                "(tol_receipt_id, tol_issued_at, tol_query_text, tol_outcome_code, tol_editions_json, tol_edition_digest, tol_result_ids_json, tol_feedback_cnt) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, COALESCE((SELECT tol_feedback_cnt FROM tol_issued_receipts WHERE tol_receipt_id = ?), 0))",
                (
                    tol_rid,
                    tol_at,
                    tol_parsed.appeal_query,
                    tol_plan.tol_outcome_code,
                    json.dumps(tol_editions.serialize_tol_editions(), sort_keys=True),
                    tol_dig,
                    json.dumps(list(tol_iids), ensure_ascii=False),
                    tol_rid,
                ),
            )
        tol_slip = GuardrailTicket(
            tol_receipt_id=tol_rid,
            tol_issued_at=tol_at,
            tol_query_text=tol_parsed.appeal_query,
            tol_outcome_code=tol_plan.tol_outcome_code,
            tol_editions=tol_editions,
            tol_edition_digest=tol_dig,
            tol_item_ids=tol_iids,
            tol_feedback_cnt=0,
        )
        if tol_export is not None:
            tol_atomic_write_json(tol_export, tol_slip.serialize_tol_receipt())
        return tol_slip

    def load_tol_receipt(self, tol_receipt_id: str) -> Optional[GuardrailTicket]:
        tol_row = self._tol_conn.execute(
            "SELECT tol_receipt_id, tol_issued_at, tol_query_text, tol_outcome_code, tol_editions_json, tol_edition_digest, tol_result_ids_json, tol_feedback_cnt "
            "FROM tol_issued_receipts WHERE tol_receipt_id = ?",
            (tol_receipt_id,),
        ).fetchone()
        if tol_row is None:
            return None
        tol_ed = json.loads(tol_row[4])
        return GuardrailTicket(
            tol_receipt_id=tol_row[0],
            tol_issued_at=tol_row[1],
            tol_query_text=tol_row[2],
            tol_outcome_code=tol_row[3],
            tol_editions=AppealLaneEditionVector(
                tol_lex_g=int(tol_ed["lexicon"]),
                tol_cat_g=int(tol_ed["catalog"]),
                tol_res_g=int(tol_ed["restriction"]),
                tol_tel_g=int(tol_ed["telemetry"]),
            ),
            tol_edition_digest=tol_row[5],
            tol_item_ids=tuple(json.loads(tol_row[6])),
            tol_feedback_cnt=int(tol_row[7]),
        )

    def verify_tol_receipt(self, tol_receipt_id: str) -> AppealLaneReceiptCheck:
        tol_slip = self.load_tol_receipt(tol_receipt_id)
        if tol_slip is None:
            return AppealLaneReceiptCheck(tol_receipt_id=tol_receipt_id, tol_valid=False, tol_block_reason="TOL_RECEIPT_NOT_FOUND")
        tol_live = self.read_tol_editions()
        return tol_compare_editions(tol_receipt_id, tol_slip.tol_editions, tol_live)

    def submit_tol_feedback(self, tol_receipt_id: str, tol_note: str, tol_at: str) -> Dict[str, Any]:
        tol_chk = self.verify_tol_receipt(tol_receipt_id)
        if not tol_chk.tol_valid:
            raise AppealLaneStaleReceiptError(tol_chk)
        with self._tol_conn:
            self._tol_conn.execute(
                "UPDATE tol_issued_receipts SET tol_feedback_cnt = tol_feedback_cnt + 1 WHERE tol_receipt_id = ?",
                (tol_receipt_id,),
            )
            self._tol_conn.execute(
                "INSERT INTO tol_runtime_state (tol_state_key, tol_state_json, tol_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(tol_state_key) DO UPDATE SET tol_state_json=excluded.tol_state_json, tol_updated_at=excluded.tol_updated_at",
                (f"tol_fb:{tol_receipt_id}", json.dumps({"note": tol_note, "at": tol_at}, ensure_ascii=False), tol_at),
            )
        tol_upd = self.load_tol_receipt(tol_receipt_id)
        return {
            "receipt_id": tol_receipt_id,
            "accepted": True,
            "feedback_count": tol_upd.tol_feedback_cnt if tol_upd else 1,
            "live_editions": tol_chk.tol_live_ed,
        }
