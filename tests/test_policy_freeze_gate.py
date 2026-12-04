"""M3 政策停用与时段拦截单元测试（覆盖 TRAP-19 / TRAP-43）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tollappeal.db_store import TollAuditLedger
from tollappeal.seed_loader import load_tol_baseline_seed
from tollappeal.lane_catalog.service import AppealLaneCatalogService
from tollappeal.policy_freeze_gate.service import AppealLaneRestrictionService


class TestAppealLaneRestriction(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = TollAuditLedger(Path(self._tmp.name) / "tollappeal.sqlite3")
        load_tol_baseline_seed(self.store.connection)
        self.cat = AppealLaneCatalogService(self.store.connection)
        self.svc = AppealLaneRestrictionService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_half_open_window_boundary(self) -> None:
        """TRAP-19: 左闭右开有效窗 [start, end) 在起点生效、终点精确释放。"""
        self.svc.set_tol_restriction(
            {
                "item_id": "TOL-1101",
                "reason": "TOL_WINDOW_TEST",
                "win_start": "2026-12-02T11:00:00Z",
                "win_end": "2026-12-02T12:00:00Z",
                "suspended": True,
            },
            "2026-12-02T11:50:00Z",
        )
        items = self.cat.list_tol_items()
        vis_start = self.svc.evaluate_tol_items(items, "2026-12-02T11:00:00Z", None)
        vis_end = self.svc.evaluate_tol_items(items, "2026-12-02T12:00:00Z", None)
        self.assertNotIn("TOL-1101", vis_start.tol_visible_ids)
        self.assertIn("TOL-1101", vis_end.tol_visible_ids)

    def test_restriction_survives_catalog_restore(self) -> None:
        """TRAP-43: 独立禁售约束不随目录回滚至旧世代而复活已禁售项。"""
        valid_rows = [{'item_id': 'TOL-1106', 'title': '鲜活水产绿通查验复核 语音补证辅助入口', 'zone': '华东主线', 'code': 'GRN-AQUA-D', 'tags': ['鲜活水产绿通查验复核', '语音', '对照组', '水产'], 'base_metric': 165.0, 'base_score': 0.9, 'exposure_pos': 2, 'is_new': True, 'arm': 'control', 'layer': 'green_entry', 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}]
        self.cat.stage_tol_batch("b-r1", valid_rows, "2026-12-02T11:00:00Z")
        self.cat.publish_tol_batch("b-r1", 1, "2026-12-02T11:05:00Z")
        self.svc.set_tol_restriction(
            {
                "item_id": "TOL-1101",
                "reason": "TOL_PERSISTENT_HOLD",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2027-01-01T00:00:00Z",
                "suspended": True,
            },
            "2026-12-02T11:06:00Z",
        )
        self.cat.restore_tol_generation(1, 2, "2026-12-02T11:07:00Z")
        vis = self.svc.evaluate_tol_items(self.cat.list_tol_items(), "2026-12-02T11:08:00Z", None)
        self.assertNotIn("TOL-1101", vis.tol_visible_ids)
        self.assertNotIn("TOL-1104", vis.tol_visible_ids)

    def test_set_restriction_increments_generation(self) -> None:
        g0 = self.svc.current_tol_rest_gen()
        res = self.svc.set_tol_restriction(
            {
                "item_id": "TOL-1101",
                "reason": "TOL_TEMP_BLOCK",
                "win_start": "2026-02-01T00:00:00Z",
                "win_end": "2026-12-31T00:00:00Z",
                "suspended": True,
            },
            "2026-12-02T10:00:00Z",
        )
        self.assertEqual(res["restriction_generation"], g0 + 1)

    def test_release_restriction_restores_visibility(self) -> None:
        self.svc.set_tol_restriction(
            {
                "item_id": "TOL-1104",
                "reason": "TOL_RELEASED",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2027-01-01T00:00:00Z",
                "suspended": False,
            },
            "2026-12-02T10:00:00Z",
        )
        vis = self.svc.evaluate_tol_items(self.cat.list_tol_items(), "2026-12-02T10:10:00Z", None)
        self.assertIn("TOL-1104", vis.tol_visible_ids)

    def test_grant_expiry_and_revocation(self) -> None:
        self.svc.upsert_tol_grant(
            {
                "user_id": "auditor-temp",
                "tenant": "default",
                "role": "reviewer",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2026-12-31T00:00:00Z",
                "revoked": True,
            },
            "2026-12-02T10:00:00Z",
        )
        grant = self.svc.get_tol_grant("auditor-temp")
        self.assertIsNotNone(grant)
        vis = self.svc.evaluate_tol_items(self.cat.list_tol_items(), "2026-12-02T10:05:00Z", "auditor-temp")
        self.assertTrue(vis.tol_all_masked)
        self.assertEqual(len(vis.tol_visible_ids), 0)

    def test_invalid_restriction_window_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.set_tol_restriction(
                {
                    "item_id": "TOL-1101",
                    "win_start": "2026-12-10T00:00:00Z",
                    "win_end": "2026-12-01T00:00:00Z",
                },
                "2026-12-02T10:00:00Z",
            )


if __name__ == "__main__":
    unittest.main()
