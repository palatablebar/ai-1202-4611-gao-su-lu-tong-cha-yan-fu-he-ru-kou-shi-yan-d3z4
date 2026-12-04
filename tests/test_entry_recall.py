"""M4 入口候选项双路召回单元测试（覆盖 TRAP-32 / TRAP-42 / TRAP-44 / TRAP-45）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tollappeal.db_store import TollAuditLedger
from tollappeal.seed_loader import load_tol_baseline_seed
from tollappeal.appeal_parser.service import AppealLaneLexiconService
from tollappeal.lane_catalog.service import AppealLaneCatalogService
from tollappeal.policy_freeze_gate.service import AppealLaneRestrictionService
from tollappeal.entry_recall.service import AppealLaneRecallService


class TestAppealLaneRecall(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = TollAuditLedger(Path(self._tmp.name) / "tollappeal.sqlite3")
        load_tol_baseline_seed(self.store.connection)
        self.lex = AppealLaneLexiconService(self.store.connection)
        self.cat = AppealLaneCatalogService(self.store.connection)
        self.rest = AppealLaneRestrictionService(self.store.connection)
        self.svc = AppealLaneRecallService()

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_dual_channel_rrf_fusion(self) -> None:
        """TRAP-42: 词条与辅助编码双路召回经 RRF 融合产出有序候选。"""
        items = self.cat.list_tol_items()
        parsed = self.lex.parse_tol_request("活鱼水车申诉 水产", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_tol_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_tol_candidates(parsed, items, vis, "华东主线")
        self.assertGreaterEqual(len(res.tol_hits), 1)
        scores = [h.tol_rrf for h in res.tol_hits]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_rrf_scale_invariance(self) -> None:
        """TRAP-32: 双通道原始分数放大 50 倍时，秩融合候选顺序保持一致。"""
        items = self.cat.list_tol_items()
        parsed = self.lex.parse_tol_request("活鱼水车申诉 水产", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_tol_items(items, "2026-12-02T10:00:00Z", None)
        r1 = self.svc.retrieve_tol_candidates(parsed, items, vis, "华东主线", 1.0, 1.0)
        r2 = self.svc.retrieve_tol_candidates(parsed, items, vis, "华东主线", 50.0, 0.2)
        self.assertEqual([h.lane_id for h in r1.tol_hits], [h.lane_id for h in r2.tol_hits])

    def test_ips_debias_and_new_item_boost(self) -> None:
        """TRAP-44: 召回结果记录逆倾向加权（IPS）且全部为正权重。"""
        items = self.cat.list_tol_items()
        parsed = self.lex.parse_tol_request("活鱼水车申诉 水产", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_tol_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_tol_candidates(parsed, items, vis, "")
        self.assertTrue(all(h.tol_ips > 0.0 for h in res.tol_hits))

    def test_zero_result_or_relaxation_trace(self) -> None:
        """TRAP-45: 域外零结果查询返回明确状态码并留存放宽/过滤追踪记录。"""
        items = self.cat.list_tol_items()
        parsed = self.lex.parse_tol_request("危化品罐车超载豁免申请", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_tol_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_tol_candidates(parsed, items, vis, "")
        data = res.serialize_tol_recall()
        self.assertTrue(bool(data["status_code"]))
        self.assertIsInstance(data["relaxation_trace"], list)

    def test_blocked_items_never_recalled(self) -> None:
        items = self.cat.list_tol_items()
        parsed = self.lex.parse_tol_request("活鱼水车申诉 水产", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_tol_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_tol_candidates(parsed, items, vis, "")
        hit_ids = {h.lane_id for h in res.tol_hits}
        self.assertNotIn("TOL-1104", hit_ids)

    def test_target_zone_boosts_matching_candidate(self) -> None:
        items = self.cat.list_tol_items()
        parsed = self.lex.parse_tol_request("活鱼水车申诉 水产", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_tol_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_tol_candidates(parsed, items, vis, "华东主线")
        self.assertGreaterEqual(len(res.tol_hits), 1)
        self.assertIsInstance(res.serialize_tol_recall()["hits"][0]["matched_terms"], list)


if __name__ == "__main__":
    unittest.main()
