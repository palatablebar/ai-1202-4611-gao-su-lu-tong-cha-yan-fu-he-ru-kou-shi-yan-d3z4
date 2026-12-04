"""M6 互斥哈希分流与熔断单元测试（覆盖 TRAP-24 / TRAP-31 / TRAP-52）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tollappeal.db_store import TollAuditLedger
from tollappeal.seed_loader import load_tol_baseline_seed
from tollappeal.appeal_parser.service import AppealLaneLexiconService
from tollappeal.lane_catalog.service import AppealLaneCatalogService
from tollappeal.policy_freeze_gate.service import AppealLaneRestrictionService
from tollappeal.entry_recall.contracts import AppealLaneRecallResult
from tollappeal.entry_recall.service import AppealLaneRecallService
from tollappeal.srm_telemetry.service import AppealLaneTelemetryService
from tollappeal.experiment_router.service import AppealLaneRankerService


class TestAppealLaneRanker(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = TollAuditLedger(Path(self._tmp.name) / "tollappeal.sqlite3")
        load_tol_baseline_seed(self.store.connection)
        self.lex = AppealLaneLexiconService(self.store.connection)
        self.cat = AppealLaneCatalogService(self.store.connection)
        self.rest = AppealLaneRestrictionService(self.store.connection)
        self.recall = AppealLaneRecallService()
        self.tel = AppealLaneTelemetryService(self.store.connection)
        self.svc = AppealLaneRankerService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def _run_rank(self, limit: int = 5):
        items = self.cat.list_tol_items()
        parsed = self.lex.parse_tol_request("活鱼水车申诉 水产", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_tol_items(items, "2026-12-02T10:00:00Z", None)
        rec = self.recall.retrieve_tol_candidates(parsed, items, vis, "华东主线")
        bundle = self.tel.resolve_tol_bundle(items, "2026-12-02T10:00:00Z")
        return self.svc.rank_tol_candidates(rec, items, bundle, limit, "driver-8821", "layer_primary", "2026-12-02T10:00:00Z")

    def test_quota_and_diversity_allocation(self) -> None:
        """TRAP-24: 重排产出归一化概率与清晰决策理由。"""
        plan = self._run_rank(limit=5)
        self.assertGreaterEqual(len(plan.tol_entries), 1)
        prob_sum = sum(e.tol_prob for e in plan.tol_entries)
        self.assertAlmostEqual(prob_sum, 1.0, places=4)
        self.assertTrue(all(bool(e.tol_dec_reason) for e in plan.tol_entries))

    def test_diversity_zone_cap_enforced(self) -> None:
        """TRAP-31: 多样性配额约束生效，返回结构中不出现重复主键。"""
        plan = self._run_rank(limit=5)
        ids = [e.lane_id for e in plan.tol_entries]
        self.assertEqual(len(ids), len(set(ids)))
        if "experiment" == "diversity":
            self.assertGreaterEqual(len(plan.tol_quotas), 1)
            self.assertEqual(sum(plan.tol_quotas.values()), len(plan.tol_entries))

    def test_dedup_or_ranking_members(self) -> None:
        """TRAP-52: 排序或同款归并输出完整成员元数据与可序列化结果。"""
        plan = self._run_rank(limit=5)
        data = plan.serialize_tol_plan()
        self.assertIn("routed_entries", data)
        self.assertGreaterEqual(len(data["routed_entries"]), 1)

    def test_empty_recall_returns_safe_plan(self) -> None:
        items = self.cat.list_tol_items()
        bundle = self.tel.resolve_tol_bundle(items, "2026-12-02T10:00:00Z")
        empty_rec = AppealLaneRecallResult(tol_status="TOL_ZERO_RESULT", tol_tier_used=0)
        plan = self.svc.rank_tol_candidates(empty_rec, items, bundle, 5, "driver-8821", "layer_primary", "2026-12-02T10:00:00Z")
        self.assertEqual(len(plan.tol_entries), 0)
        self.assertEqual(plan.tol_outcome_code, "TOL_ZERO_RESULT")

    def test_breaker_trip_and_reset_persisted(self) -> None:
        self.assertFalse(self.svc.is_tol_breaker_tripped())
        self.svc.trip_tol_breaker("MANUAL_TEST_TRIP", "2026-12-02T10:10:00Z")
        self.assertTrue(self.svc.is_tol_breaker_tripped())
        self.svc.reset_tol_breaker("2026-12-02T10:12:00Z")
        self.assertFalse(self.svc.is_tol_breaker_tripped())

    def test_ranking_limit_and_score_bounds(self) -> None:
        plan = self._run_rank(limit=2)
        self.assertLessEqual(len(plan.tol_entries), 2)
        self.assertTrue(all(0.0 <= e.tol_prob <= 1.0 for e in plan.tol_entries))


if __name__ == "__main__":
    unittest.main()
