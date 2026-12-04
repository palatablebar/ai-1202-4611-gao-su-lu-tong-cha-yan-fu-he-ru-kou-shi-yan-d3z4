"""M7 分流熔断审计台账单元测试（覆盖 TRAP-26 / TRAP-35 / TRAP-53）。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tollappeal.db_store import TollAuditLedger
from tollappeal.seed_loader import load_tol_baseline_seed
from tollappeal.appeal_parser.service import AppealLaneLexiconService
from tollappeal.lane_catalog.service import AppealLaneCatalogService
from tollappeal.policy_freeze_gate.service import AppealLaneRestrictionService
from tollappeal.entry_recall.service import AppealLaneRecallService
from tollappeal.srm_telemetry.service import AppealLaneTelemetryService
from tollappeal.experiment_router.service import AppealLaneRankerService
from tollappeal.guardrail_ledger.service import AppealLaneAuditService, AppealLaneStaleReceiptError


class TestAppealLaneAudit(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "tollappeal.sqlite3"
        self.store = TollAuditLedger(self.db_path)
        load_tol_baseline_seed(self.store.connection)
        self.lex = AppealLaneLexiconService(self.store.connection)
        self.cat = AppealLaneCatalogService(self.store.connection)
        self.rest = AppealLaneRestrictionService(self.store.connection)
        self.recall = AppealLaneRecallService()
        self.tel = AppealLaneTelemetryService(self.store.connection)
        self.ranker = AppealLaneRankerService(self.store.connection)
        self.svc = AppealLaneAuditService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def _issue_sample(self, export_path: Path | None = None):
        items = self.cat.list_tol_items()
        parsed = self.lex.parse_tol_request("活鱼水车申诉 水产", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_tol_items(items, "2026-12-02T10:00:00Z", None)
        rec = self.recall.retrieve_tol_candidates(parsed, items, vis, "华东主线")
        bundle = self.tel.resolve_tol_bundle(items, "2026-12-02T10:00:00Z")
        plan = self.ranker.rank_tol_candidates(rec, items, bundle, 5, "subj-audit", "layer_a", "2026-12-02T10:00:00Z")
        return self.svc.issue_tol_receipt(
            parsed, vis, plan, self.cat.current_tol_cat_gen(), bundle.tol_tel_gen, "2026-12-02T10:00:00Z", export_path
        )

    def test_atomic_receipt_export_and_reload(self) -> None:
        """TRAP-26: 原子 JSON 导出回执且重建数据库连接后可完整回读。"""
        out_file = Path(self._tmp.name) / "receipt_export.json"
        slip = self._issue_sample(export_path=out_file)
        self.assertTrue(out_file.is_file())
        exported = json.loads(out_file.read_text(encoding="utf-8"))
        self.assertEqual(exported["receipt_id"], slip.tol_receipt_id)
        reopened = TollAuditLedger(self.db_path)
        try:
            reloaded = AppealLaneAuditService(reopened.connection).load_tol_receipt(slip.tol_receipt_id)
            self.assertIsNotNone(reloaded)
            self.assertEqual(reloaded.tol_edition_digest, slip.tol_edition_digest)
        finally:
            reopened.close()

    def test_stale_receipt_rejected_after_mutation(self) -> None:
        """TRAP-35: 上游词典变更推进世代后，沿用旧回执提交反馈立即触发陈旧异常。"""
        slip = self._issue_sample()
        self.lex.upsert_tol_rule(
            {
                "rule_id": "L-MUT-01",
                "source": "变更验证词",
                "canonical": "新版标准词",
                "priority": 12,
                "equiv_group": "grp-mut",
                "eff_start": "2026-01-01T00:00:00Z",
                "eff_end": "2027-01-01T00:00:00Z",
            },
            "2026-12-02T10:30:00Z",
        )
        chk = self.svc.verify_tol_receipt(slip.tol_receipt_id)
        self.assertFalse(chk.tol_valid)
        self.assertIn("lexicon", chk.tol_mismatched)
        with self.assertRaises(AppealLaneStaleReceiptError):
            self.svc.submit_tol_feedback(slip.tol_receipt_id, "stale-note", "2026-12-02T10:35:00Z")

    def test_edition_vector_propagation(self) -> None:
        """TRAP-53: 限制项更新推进 restriction 世代并反映在四维版本向量中。"""
        ed0 = self.svc.read_tol_editions()
        self.rest.set_tol_restriction(
            {
                "item_id": "TOL-1101",
                "reason": "TOL_PROP_TEST",
                "win_start": "2026-05-01T00:00:00Z",
                "win_end": "2026-12-31T00:00:00Z",
                "suspended": True,
            },
            "2026-12-02T10:20:00Z",
        )
        ed1 = self.svc.read_tol_editions()
        self.assertEqual(ed1.tol_res_g, ed0.tol_res_g + 1)

    def test_feedback_accepted_on_live_receipt(self) -> None:
        slip = self._issue_sample()
        res = self.svc.submit_tol_feedback(slip.tol_receipt_id, "confirm_ok", "2026-12-02T10:05:00Z")
        self.assertTrue(res["accepted"])
        self.assertEqual(res["feedback_count"], 1)

    def test_missing_receipt_returns_not_found(self) -> None:
        chk = self.svc.verify_tol_receipt("GRD-MISSING-000")
        self.assertFalse(chk.tol_valid)
        self.assertEqual(chk.tol_block_reason, "TOL_RECEIPT_NOT_FOUND")

    def test_receipt_digest_deterministic(self) -> None:
        s1 = self._issue_sample()
        s2 = self._issue_sample()
        self.assertEqual(s1.tol_edition_digest, s2.tol_edition_digest)
        self.assertEqual(s1.tol_receipt_id, s2.tol_receipt_id)


if __name__ == "__main__":
    unittest.main()
