"""高速绿通查验复核入口实验主业务编排管道：串联 7 个独立子包并维护四维版本同步。"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from tollappeal.db_store import TollAuditLedger
from tollappeal.appeal_parser.service import AppealLaneLexiconService
from tollappeal.lane_catalog.service import AppealLaneCatalogConflictError, AppealLaneCatalogService
from tollappeal.policy_freeze_gate.service import AppealLaneRestrictionService
from tollappeal.entry_recall.service import AppealLaneRecallService
from tollappeal.srm_telemetry.service import AppealLaneTelemetryService
from tollappeal.experiment_router.service import AppealLaneRankerService
from tollappeal.guardrail_ledger.service import AppealLaneAuditService, AppealLaneStaleReceiptError


class AppealRouterPipeline:
    """负责高速绿通查验复核入口实验的在线检索、暂存发布、回滚、禁售更新与回执核验。"""

    def __init__(self, store: TollAuditLedger) -> None:
        self.tol_store = store
        self.tol_lock = threading.RLock()
        conn = store.connection
        self.tol_lexicon = AppealLaneLexiconService(conn)
        self.tol_catalog = AppealLaneCatalogService(conn)
        self.tol_restriction = AppealLaneRestrictionService(conn)
        self.tol_recall = AppealLaneRecallService()
        self.tol_telemetry = AppealLaneTelemetryService(conn)
        self.tol_ranker = AppealLaneRankerService(conn)
        self.tol_audit = AppealLaneAuditService(conn)

    def read_tol_status(self) -> Dict[str, Any]:
        """汇总数据库模式、表记录数、四维世代与熔断状态。"""
        with self.tol_lock:
            editions = self.tol_audit.read_tol_editions()
            return {
                "service": "tollappeal",
                "title": "高速绿通查验复核入口实验",
                "mode": "experiment",
                "db_path": str(self.tol_store.tol_db_path),
                "journal_mode": self.tol_store.read_tol_journal_mode(),
                "editions": editions.serialize_tol_editions(),
                "active_schema": self.tol_telemetry.active_tol_schema(),
                "breaker_tripped": self.tol_ranker.is_tol_breaker_tripped(),
                "counts": self.tol_store.fetch_tol_counts(),
            }

    def execute_tol_query(
        self,
        query_text: str,
        at: str = "2026-12-02T10:00:00Z",
        zone: str = "",
        limit: int = 5,
        user_id: Optional[str] = None,
        subject_id: str = "",
        layer: str = "",
        history: Optional[Sequence[str]] = None,
        export_receipt_path: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """执行从词典解析、禁售过滤、双路召回、双时点遥测到重排与回执签发的完整链路。"""
        with self.tol_lock:
            parsed = self.tol_lexicon.parse_tol_request(
                query_text,
                at,
                history,
            )
            items = self.tol_catalog.list_tol_items()
            cat_gen = self.tol_catalog.current_tol_cat_gen()
            visibility = self.tol_restriction.evaluate_tol_items(
                items,
                at,
                user_id,
            )
            recall_res = self.tol_recall.retrieve_tol_candidates(
                parsed,
                items,
                visibility,
                zone,
            )
            bundle = self.tol_telemetry.resolve_tol_bundle(items, at)
            plan = self.tol_ranker.rank_tol_candidates(
                recall_res,
                items,
                bundle,
                limit,
                subject_id,
                layer,
                at,
            )
            slip = self.tol_audit.issue_tol_receipt(
                parsed,
                visibility,
                plan,
                cat_gen,
                bundle.tol_tel_gen,
                at,
                export_receipt_path,
            )
            plan_data = plan.serialize_tol_plan()
            return {
                "service": "tollappeal",
                "evaluated_at": at,
                "outcome_code": plan_data["outcome_code"],
                "routed_entries": plan_data["routed_entries"],
                "quota_allocation": plan_data["quota_allocation"],
                "experiment_arm": plan_data["experiment_arm"],
                "breaker_tripped": plan_data["breaker_tripped"],
                "breaker_reason": plan_data["breaker_reason"],
                "grounded_answer": plan_data["grounded_answer"],
                "query_analysis": parsed.serialize_tol_query(),
                "visibility": visibility.serialize_tol_visibility(),
                "recall": recall_res.serialize_tol_recall(),
                "telemetry": bundle.serialize_tol_bundle(),
                "receipt": slip.serialize_tol_receipt(),
            }

    def upsert_tol_lexicon_rule(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.tol_lock:
            return self.tol_lexicon.upsert_tol_rule(payload, at)

    def list_tol_lexicon_rules(self) -> List[Dict[str, Any]]:
        with self.tol_lock:
            return [r.serialize_tol_rule() for r in self.tol_lexicon.list_tol_rules()]

    def stage_tol_catalog_batch(
        self,
        batch_id: str,
        rows: Sequence[Dict[str, Any]],
        at: str,
    ) -> Dict[str, Any]:
        with self.tol_lock:
            summary = self.tol_catalog.stage_tol_batch(batch_id, rows, at)
            return summary.serialize_tol_stage()

    def publish_tol_catalog_batch(
        self,
        batch_id: str,
        expected_generation: int,
        at: str,
    ) -> Dict[str, Any]:
        with self.tol_lock:
            edition = self.tol_catalog.publish_tol_batch(batch_id, expected_generation, at)
            return edition.serialize_tol_edition()

    def restore_tol_catalog_generation(
        self,
        target_generation: int,
        expected_generation: int,
        at: str,
    ) -> Dict[str, Any]:
        with self.tol_lock:
            edition = self.tol_catalog.restore_tol_generation(target_generation, expected_generation, at)
            return edition.serialize_tol_edition()

    def list_tol_catalog_items(self) -> List[Dict[str, Any]]:
        with self.tol_lock:
            return [it.serialize_tol_item() for it in self.tol_catalog.list_tol_items()]

    def set_tol_restriction(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.tol_lock:
            return self.tol_restriction.set_tol_restriction(payload, at)

    def upsert_tol_grant(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.tol_lock:
            return self.tol_restriction.upsert_tol_grant(payload, at)

    def ingest_tol_telemetry(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.tol_lock:
            return self.tol_telemetry.ingest_tol_point(payload, at)

    def trip_tol_breaker(self, reason: str, at: str) -> Dict[str, Any]:
        with self.tol_lock:
            return self.tol_ranker.trip_tol_breaker(reason, at)

    def reset_tol_breaker(self, at: str) -> Dict[str, Any]:
        with self.tol_lock:
            return self.tol_ranker.reset_tol_breaker(at)

    def verify_tol_receipt(self, receipt_id: str) -> Dict[str, Any]:
        with self.tol_lock:
            chk = self.tol_audit.verify_tol_receipt(receipt_id)
            return chk.serialize_tol_check()

    def submit_tol_feedback(self, receipt_id: str, note: str, at: str) -> Dict[str, Any]:
        with self.tol_lock:
            return self.tol_audit.submit_tol_feedback(receipt_id, note, at)


AppealLanePipelineConflictError = AppealLaneCatalogConflictError
AppealLanePipelineStaleReceiptError = AppealLaneStaleReceiptError
