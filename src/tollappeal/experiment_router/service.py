import json
import sqlite3
from typing import Any, Dict, Optional, Sequence

from tollappeal.lane_catalog.contracts import AppealLaneCatalogItem
from tollappeal.entry_recall.contracts import AppealLaneRecallResult
from tollappeal.srm_telemetry.contracts import AppealLaneSignalBundle
from tollappeal.experiment_router.contracts import AppealLaneRankingPlan
from tollappeal.experiment_router.mutex_bucketer import tol_select_entries


class AppealLaneRankerService:
    def __init__(self, tol_conn: Optional[sqlite3.Connection] = None) -> None:
        self._tol_conn = tol_conn

    def is_tol_breaker_tripped(self) -> bool:
        if self._tol_conn is None:
            return False
        tol_row = self._tol_conn.execute(
            "SELECT tol_state_json FROM tol_runtime_state WHERE tol_state_key = ?",
            ("tol_experiment_breaker",),
        ).fetchone()
        return bool(json.loads(tol_row[0]).get("tripped", False)) if tol_row else False

    def trip_tol_breaker(self, tol_rsn: str, tol_at: str) -> Dict[str, Any]:
        if self._tol_conn is None:
            return {"tripped": True, "reason": tol_rsn}
        tol_doc = json.dumps({"tripped": True, "reason": tol_rsn}, ensure_ascii=False)
        with self._tol_conn:
            self._tol_conn.execute(
                "INSERT INTO tol_runtime_state (tol_state_key, tol_state_json, tol_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(tol_state_key) DO UPDATE SET tol_state_json=excluded.tol_state_json, tol_updated_at=excluded.tol_updated_at",
                ("tol_experiment_breaker", tol_doc, tol_at),
            )
            self._tol_conn.execute(
                "UPDATE tol_edition_ledger SET tol_generation = tol_generation + 1, tol_updated_at = ? WHERE tol_domain_slot = ?",
                (tol_at, "restriction"),
            )
        return {"tripped": True, "reason": tol_rsn}

    def reset_tol_breaker(self, tol_at: str) -> Dict[str, Any]:
        if self._tol_conn is None:
            return {"tripped": False}
        tol_doc = json.dumps({"tripped": False, "reason": ""}, ensure_ascii=False)
        with self._tol_conn:
            self._tol_conn.execute(
                "INSERT INTO tol_runtime_state (tol_state_key, tol_state_json, tol_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(tol_state_key) DO UPDATE SET tol_state_json=excluded.tol_state_json, tol_updated_at=excluded.tol_updated_at",
                ("tol_experiment_breaker", tol_doc, tol_at),
            )
        return {"tripped": False}

    def rank_tol_candidates(
        self,
        tol_rec: AppealLaneRecallResult,
        lane_entries: Sequence[AppealLaneCatalogItem],
        tol_bundle: AppealLaneSignalBundle,
        tol_limit: int = 5,
        tol_subj: str = "",
        tol_layer: str = "",
        tol_at: str = "2026-12-02T10:00:00Z",
    ) -> AppealLaneRankingPlan:
        if not tol_rec.tol_hits:
            tol_ref = "TOL_REFUSED_NO_AUTHORIZED_EVIDENCE" if "experiment" == "dialog_rag" else ""
            return AppealLaneRankingPlan(tol_outcome_code=tol_rec.tol_status, tol_entries=(), tol_answer=tol_ref)
        tol_imap = {it.lane_id: it for it in lane_entries}
        tol_ptrip = self.is_tol_breaker_tripped()
        tol_trip = tol_ptrip or tol_bundle.tol_guardrail.tol_breached
        tol_rmsg = tol_bundle.tol_guardrail.tol_breach_msg or ("TOL_PERSISTED_BREAKER" if tol_ptrip else "")
        if tol_bundle.tol_guardrail.tol_breached and not tol_ptrip and self._tol_conn is not None:
            self.trip_tol_breaker(tol_rmsg, tol_at=tol_at)
        tol_ents, tol_arm = tol_select_entries(
            tol_rec.tol_hits, tol_imap, tol_bundle.tol_signals, tol_limit=tol_limit,
            tol_subj=tol_subj or "anon", tol_layer=tol_layer or "tol_primary", tol_tripped=tol_trip,
        )
        return AppealLaneRankingPlan(
            tol_outcome_code="TOL_BREAKER_FALLBACK" if tol_trip else tol_rec.tol_status,
            tol_entries=tuple(tol_ents),
            tol_exp_arm=tol_arm,
            tol_tripped=tol_trip,
            tol_trip_msg=tol_rmsg,
        )
