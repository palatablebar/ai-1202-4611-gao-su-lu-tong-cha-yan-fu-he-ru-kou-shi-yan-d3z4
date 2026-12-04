"""M2 复核入口配置签发单元测试（覆盖 TRAP-05 / TRAP-23）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tollappeal.db_store import TollAuditLedger
from tollappeal.seed_loader import load_tol_baseline_seed
from tollappeal.lane_catalog.service import AppealLaneCatalogConflictError, AppealLaneCatalogService


class TestAppealLaneCatalog(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = TollAuditLedger(Path(self._tmp.name) / "tollappeal.sqlite3")
        load_tol_baseline_seed(self.store.connection)
        self.svc = AppealLaneCatalogService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_stage_isolates_dirty_rows(self) -> None:
        """TRAP-05: 暂存批次自动隔离缺编号或非法坏行，同时保留合法行且不改在线目录。"""
        before_ids = {it.lane_id for it in self.svc.list_tol_items()}
        rows = [{'item_id': 'TOL-1106', 'title': '鲜活水产绿通查验复核 语音补证辅助入口', 'zone': '华东主线', 'code': 'GRN-AQUA-D', 'tags': ['鲜活水产绿通查验复核', '语音', '对照组', '水产'], 'base_metric': 165.0, 'base_score': 0.9, 'exposure_pos': 2, 'is_new': True, 'arm': 'control', 'layer': 'green_entry', 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}, {'item_id': '', 'title': '无入口编号脏行', 'zone': '华东主线', 'code': '', 'tags': [], 'base_metric': -10.0, 'base_score': 0.2}]
        summary = self.svc.stage_tol_batch("batch-dirty-01", rows, "2026-12-02T11:00:00Z")
        self.assertEqual(summary.tol_accepted_n, 1)
        self.assertEqual(len(summary.tol_rejected_rows), 1)
        after_ids = {it.lane_id for it in self.svc.list_tol_items()}
        self.assertEqual(before_ids, after_ids)

    def test_optimistic_lock_and_monotonic_restore(self) -> None:
        """TRAP-23: 发布与回滚强制校验预期世代，回滚后目录世代继续单调递增。"""
        valid_rows = [{'item_id': 'TOL-1106', 'title': '鲜活水产绿通查验复核 语音补证辅助入口', 'zone': '华东主线', 'code': 'GRN-AQUA-D', 'tags': ['鲜活水产绿通查验复核', '语音', '对照组', '水产'], 'base_metric': 165.0, 'base_score': 0.9, 'exposure_pos': 2, 'is_new': True, 'arm': 'control', 'layer': 'green_entry', 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}]
        self.svc.stage_tol_batch("batch-v2", valid_rows, "2026-12-02T11:00:00Z")
        with self.assertRaises(AppealLaneCatalogConflictError):
            self.svc.publish_tol_batch("batch-v2", expected_gen := 99, "2026-12-02T11:01:00Z")
        pub = self.svc.publish_tol_batch("batch-v2", 1, "2026-12-02T11:02:00Z")
        self.assertEqual(pub.tol_generation, 2)
        with self.assertRaises(AppealLaneCatalogConflictError):
            self.svc.restore_tol_generation(1, 1, "2026-12-02T11:03:00Z")
        rest = self.svc.restore_tol_generation(1, 2, "2026-12-02T11:04:00Z")
        self.assertEqual(rest.tol_generation, 3)
        self.assertEqual(self.svc.current_tol_cat_gen(), 3)

    def test_publish_updates_active_catalog_and_snapshot(self) -> None:
        valid_rows = [{'item_id': 'TOL-1106', 'title': '鲜活水产绿通查验复核 语音补证辅助入口', 'zone': '华东主线', 'code': 'GRN-AQUA-D', 'tags': ['鲜活水产绿通查验复核', '语音', '对照组', '水产'], 'base_metric': 165.0, 'base_score': 0.9, 'exposure_pos': 2, 'is_new': True, 'arm': 'control', 'layer': 'green_entry', 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}]
        new_id = valid_rows[0]["item_id"]
        self.svc.stage_tol_batch("batch-live", valid_rows, "2026-12-02T11:00:00Z")
        ed = self.svc.publish_tol_batch("batch-live", 1, "2026-12-02T11:05:00Z")
        self.assertEqual(ed.tol_generation, 2)
        ids = {it.lane_id for it in self.svc.list_tol_items()}
        self.assertIn(new_id, ids)

    def test_publish_empty_batch_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.publish_tol_batch("non-existent-batch", 1, "2026-12-02T11:05:00Z")

    def test_restore_missing_generation_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.restore_tol_generation(999, 1, "2026-12-02T11:05:00Z")

    def test_stage_empty_batch_id_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.stage_tol_batch("   ", [], "2026-12-02T11:05:00Z")


if __name__ == "__main__":
    unittest.main()
