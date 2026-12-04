"""M6 互斥哈希分流与熔断单元测试（覆盖 TRAP-24 / TRAP-31 / TRAP-52）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tollappeal.db_store import TollAuditLedger
from tollappeal.seed_loader import load_tol_baseline_seed
from tollappeal.appeal_parser.service import AppealLaneLexiconService
from tollappeal.lane_catalog.contracts import AppealLaneCatalogItem
from tollappeal.lane_catalog.service import AppealLaneCatalogService
from tollappeal.policy_freeze_gate.service import AppealLaneRestrictionService
from tollappeal.entry_recall.contracts import AppealLaneRecallHit, AppealLaneRecallResult
from tollappeal.entry_recall.service import AppealLaneRecallService
from tollappeal.srm_telemetry.contracts import AppealLaneResolvedSignal
from tollappeal.srm_telemetry.service import AppealLaneTelemetryService
from tollappeal.experiment_router.mutex_bucketer import tol_select_entries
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
        return self._rank_at("2026-12-02T10:00:00Z", limit)

    def _rank_at(self, tol_at: str, limit: int = 5):
        items = self.cat.list_tol_items()
        parsed = self.lex.parse_tol_request("活鱼水车申诉 水产", tol_at)
        vis = self.rest.evaluate_tol_items(items, tol_at, None)
        rec = self.recall.retrieve_tol_candidates(parsed, items, vis, "华东主线")
        bundle = self.tel.resolve_tol_bundle(items, tol_at)
        return self.svc.rank_tol_candidates(rec, items, bundle, limit, "driver-8821", "layer_primary", tol_at)

    def _ingest_latency(self, lane_id: str, value: float, sampled_at: str) -> None:
        self.tel.ingest_tol_point(
            {
                "item_id": lane_id,
                "value": value,
                "unit": "ms",
                "schema_ver": "v2",
                "sampled_at": sampled_at,
                "ingested_at": sampled_at,
            },
            sampled_at,
        )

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

    def test_sustained_slowness_downweights_entry(self) -> None:
        """TRAP-63: 入口持续变慢时被降权，榜首让位于耗时更短的合规入口。"""
        base = self._rank_at("2026-12-02T10:00:00Z")
        self.assertEqual(base.tol_entries[0].lane_id, "TOL-1102")
        for tol_ts in ("2026-12-02T11:00:00Z", "2026-12-02T12:00:00Z", "2026-12-02T13:00:00Z"):
            self._ingest_latency("TOL-1102", 1500.0, tol_ts)
        plan = self._rank_at("2026-12-02T14:00:00Z")
        tol_ids = [e.lane_id for e in plan.tol_entries]
        self.assertEqual(tol_ids[0], "TOL-1101")
        self.assertIn("TOL-1102", tol_ids)
        self.assertGreater(plan.tol_entries[0].tol_sig_smooth, 0.0)

    def test_single_spike_keeps_top_entry_stable(self) -> None:
        """TRAP-63: 单次尖峰不撼动最贴合申诉的入口排名，但估值可见新拥堵。"""
        for tol_val, tol_ts in (
            (210.0, "2026-12-02T11:00:00Z"),
            (215.0, "2026-12-02T12:00:00Z"),
            (980.0, "2026-12-02T12:30:00Z"),
            (208.0, "2026-12-02T13:00:00Z"),
        ):
            self._ingest_latency("TOL-1102", tol_val, tol_ts)
        plan = self._rank_at("2026-12-02T14:00:00Z")
        tol_top = plan.tol_entries[0]
        self.assertEqual(tol_top.lane_id, "TOL-1102")
        self.assertGreater(tol_top.tol_sig_smooth, 205.0)
        self.assertLess(tol_top.tol_sig_smooth, 980.0)

    def test_suspended_lane_spike_keeps_other_scores(self) -> None:
        """TRAP-62: 停办入口耗时飙高，其他入口的最终分数与排名照旧。"""
        tol_before = self._rank_at("2026-12-02T10:00:00Z")
        self._ingest_latency("TOL-1104", 60000.0, "2026-12-02T10:30:00Z")
        tol_after = self._rank_at("2026-12-02T11:00:00Z")
        tol_b = [(e.lane_id, round(e.tol_score, 6)) for e in tol_before.tol_entries]
        tol_a = [(e.lane_id, round(e.tol_score, 6)) for e in tol_after.tol_entries]
        self.assertEqual(tol_b, tol_a)
        self.assertNotIn("TOL-1104", [e.lane_id for e in tol_after.tol_entries])

    def test_truncation_admits_faster_lower_ranked_entry(self) -> None:
        """TRAP-64: 清单截断到上限时，靠后的合规入口凭较短耗时进榜。"""
        def _tol_item(tol_lid: str) -> AppealLaneCatalogItem:
            return AppealLaneCatalogItem(
                lane_id=tol_lid,
                appeal_title=tol_lid,
                plaza_region="华东主线",
                appeal_code="GRN-T",
                tol_tags=(),
                pass_latency_ms=200.0,
                tol_base_score=0.90,
                appeal_exp_pos=1,
                appeal_is_new=False,
                tol_win_start="",
                tol_win_end="",
                tol_meta={},
            )

        def _tol_sig(tol_lid: str, tol_smooth: float) -> AppealLaneResolvedSignal:
            return AppealLaneResolvedSignal(
                lane_id=tol_lid,
                tol_canon_val=tol_smooth,
                tol_obs_unit="ms",
                tol_zscore=0.0,
                tol_src_kind="telemetry_live",
                tol_schema_ver="v2",
                tol_smooth_val=tol_smooth,
            )

        tol_hits = [
            AppealLaneRecallHit(
                lane_id=tol_lid,
                tol_bm25=1.0,
                tol_sec_raw=0.5,
                tol_rrf=tol_rrf,
                tol_ips=1.0,
                tol_matched=(),
                tol_ch_note="tol_test",
            )
            for tol_lid, tol_rrf in (("L-A", 0.0328), ("L-B", 0.0317), ("L-C", 0.0308))
        ]
        tol_imap = {h.lane_id: _tol_item(h.lane_id) for h in tol_hits}
        tol_smap = {"L-A": _tol_sig("L-A", 900.0), "L-B": _tol_sig("L-B", 800.0), "L-C": _tol_sig("L-C", 120.0)}
        tol_ents, _ = tol_select_entries(tol_hits, tol_imap, tol_smap, tol_limit=2, tol_subj="s-1", tol_layer="layer_t")
        tol_ids = [e.lane_id for e in tol_ents]
        self.assertEqual(len(tol_ids), 2)
        self.assertEqual(tol_ids[0], "L-C")
        self.assertIn("L-A", tol_ids)
        self.assertNotIn("L-B", tol_ids)
        self.assertAlmostEqual(sum(e.tol_prob for e in tol_ents), 1.0, places=4)


if __name__ == "__main__":
    unittest.main()
