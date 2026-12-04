import json
import sqlite3
from typing import Any, Dict, List, Sequence

from tollappeal.lane_catalog.contracts import AppealLaneCatalogItem, AppealLaneEditionRecord, AppealLaneStageSummary
from tollappeal.lane_catalog.entry_editions import (
    tol_deserialize_catalog,
    tol_serialize_catalog,
    tol_validate_stage_rows,
)


class AppealLaneCatalogConflictError(RuntimeError):
    pass


class AppealLaneCatalogService:
    def __init__(self, tol_conn: sqlite3.Connection) -> None:
        self._tol_conn = tol_conn

    def current_tol_cat_gen(self) -> int:
        tol_row = self._tol_conn.execute(
            "SELECT tol_generation FROM tol_edition_ledger WHERE tol_domain_slot = ?",
            ("catalog",),
        ).fetchone()
        return int(tol_row[0]) if tol_row else 1

    def list_tol_items(self) -> List[AppealLaneCatalogItem]:
        tol_rows = self._tol_conn.execute(
            "SELECT lane_id, appeal_title, plaza_region, appeal_code, appeal_tags_json, pass_latency_ms, "
            "tol_base_score, appeal_exp_pos, appeal_is_new, tol_win_start, tol_win_end, appeal_meta_json "
            "FROM tol_active_appeals ORDER BY lane_id ASC"
        ).fetchall()
        return [
            AppealLaneCatalogItem(
                lane_id=r[0],
                appeal_title=r[1],
                plaza_region=r[2],
                appeal_code=r[3],
                tol_tags=tuple(json.loads(r[4])),
                pass_latency_ms=float(r[5]),
                tol_base_score=float(r[6]),
                appeal_exp_pos=int(r[7]),
                appeal_is_new=bool(r[8]),
                tol_win_start=r[9],
                tol_win_end=r[10],
                tol_meta=json.loads(r[11]),
            )
            for r in tol_rows
        ]

    def stage_tol_batch(self, tol_batch_id: str, tol_rows: Sequence[Dict[str, Any]], tol_at: str) -> AppealLaneStageSummary:
        tol_bid = tol_batch_id.strip()
        if not tol_bid:
            raise ValueError("TOL_EMPTY_BATCH_ID")
        tol_ok, tol_bad = tol_validate_stage_rows(tol_rows)
        with self._tol_conn:
            self._tol_conn.execute("DELETE FROM tol_staged_appeals WHERE tol_batch_id = ?", (tol_bid,))
            for lane_entry in tol_ok:
                self._tol_conn.execute(
                    "INSERT INTO tol_staged_appeals (tol_batch_id, lane_id, tol_snapshot_json, tol_updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    (tol_bid, lane_entry.lane_id, json.dumps(lane_entry.serialize_tol_item(), ensure_ascii=False), tol_at),
                )
        return AppealLaneStageSummary(tol_batch_id=tol_bid, tol_accepted_n=len(tol_ok), tol_rejected_rows=tuple(tol_bad))

    def _save_tol_snapshot(self, tol_gen: int, tol_act: str, tol_at: str) -> AppealLaneEditionRecord:
        tol_cur = self.list_tol_items()
        tol_blob = tol_serialize_catalog(tol_cur)
        self._tol_conn.execute(
            "INSERT OR REPLACE INTO tol_catalog_snapshots (tol_generation, tol_source_action, tol_updated_at, tol_snapshot_json) "
            "VALUES (?, ?, ?, ?)",
            (tol_gen, tol_act, tol_at, tol_blob),
        )
        return AppealLaneEditionRecord(tol_generation=tol_gen, tol_item_n=len(tol_cur), tol_source_action=tol_act, tol_pub_at=tol_at)

    def _upsert_tol_row(self, lane_entry: AppealLaneCatalogItem) -> None:
        self._tol_conn.execute(
            "INSERT INTO tol_active_appeals "
            "(lane_id, appeal_title, plaza_region, appeal_code, appeal_tags_json, pass_latency_ms, "
            "tol_base_score, appeal_exp_pos, appeal_is_new, tol_win_start, tol_win_end, appeal_meta_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(lane_id) DO UPDATE SET "
            "appeal_title=excluded.appeal_title, plaza_region=excluded.plaza_region, appeal_code=excluded.appeal_code, "
            "appeal_tags_json=excluded.appeal_tags_json, pass_latency_ms=excluded.pass_latency_ms, "
            "tol_base_score=excluded.tol_base_score, appeal_exp_pos=excluded.appeal_exp_pos, "
            "appeal_is_new=excluded.appeal_is_new, tol_win_start=excluded.tol_win_start, "
            "tol_win_end=excluded.tol_win_end, appeal_meta_json=excluded.appeal_meta_json",
            (
                lane_entry.lane_id,
                lane_entry.appeal_title,
                lane_entry.plaza_region,
                lane_entry.appeal_code,
                json.dumps(list(lane_entry.tol_tags), ensure_ascii=False),
                lane_entry.pass_latency_ms,
                lane_entry.tol_base_score,
                lane_entry.appeal_exp_pos,
                1 if lane_entry.appeal_is_new else 0,
                lane_entry.tol_win_start,
                lane_entry.tol_win_end,
                json.dumps(lane_entry.tol_meta, ensure_ascii=False),
            ),
        )

    def publish_tol_batch(self, tol_batch_id: str, tol_exp_gen: int, tol_at: str) -> AppealLaneEditionRecord:
        tol_live = self.current_tol_cat_gen()
        if int(tol_exp_gen) != tol_live:
            raise AppealLaneCatalogConflictError(f"TOL_STALE_GENERATION: expected={tol_exp_gen} live={tol_live}")
        tol_staged = self._tol_conn.execute(
            "SELECT tol_snapshot_json FROM tol_staged_appeals WHERE tol_batch_id = ? ORDER BY lane_id ASC",
            (tol_batch_id,),
        ).fetchall()
        if not tol_staged:
            raise ValueError(f"TOL_EMPTY_STAGE_BATCH: {tol_batch_id}")
        with self._tol_conn:
            tol_has = self._tol_conn.execute("SELECT 1 FROM tol_catalog_snapshots WHERE tol_generation = ?", (tol_live,)).fetchone()
            if tol_has is None:
                self._save_tol_snapshot(tol_live, "baseline", tol_at)
            for (tol_pstr,) in tol_staged:
                lane_entry = tol_deserialize_catalog("[" + tol_pstr + "]")[0]
                self._upsert_tol_row(lane_entry)
            self._tol_conn.execute("DELETE FROM tol_staged_appeals WHERE tol_batch_id = ?", (tol_batch_id,))
            tol_next = tol_live + 1
            self._tol_conn.execute(
                "UPDATE tol_edition_ledger SET tol_generation = ?, tol_updated_at = ? WHERE tol_domain_slot = ?",
                (tol_next, tol_at, "catalog"),
            )
            return self._save_tol_snapshot(tol_next, f"publish:{tol_batch_id}", tol_at)

    def restore_tol_generation(self, tol_target_gen: int, tol_exp_gen: int, tol_at: str) -> AppealLaneEditionRecord:
        tol_live = self.current_tol_cat_gen()
        if int(tol_exp_gen) != tol_live:
            raise AppealLaneCatalogConflictError(f"TOL_STALE_GENERATION: expected={tol_exp_gen} live={tol_live}")
        tol_snap = self._tol_conn.execute(
            "SELECT tol_snapshot_json FROM tol_catalog_snapshots WHERE tol_generation = ?",
            (int(tol_target_gen),),
        ).fetchone()
        if tol_snap is None:
            raise ValueError(f"TOL_UNKNOWN_SNAPSHOT: {tol_target_gen}")
        lane_entries = tol_deserialize_catalog(tol_snap[0])
        with self._tol_conn:
            self._tol_conn.execute("DELETE FROM tol_active_appeals")
            for lane_entry in lane_entries:
                self._upsert_tol_row(lane_entry)
            tol_next = tol_live + 1
            self._tol_conn.execute(
                "UPDATE tol_edition_ledger SET tol_generation = ?, tol_updated_at = ? WHERE tol_domain_slot = ?",
                (tol_next, tol_at, "catalog"),
            )
            return self._save_tol_snapshot(tol_next, f"restore:{tol_target_gen}", tol_at)
