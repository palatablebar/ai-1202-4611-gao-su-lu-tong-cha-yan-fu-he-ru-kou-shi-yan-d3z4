from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class AppealLaneCatalogItem:
    lane_id: str
    appeal_title: str
    plaza_region: str
    appeal_code: str
    tol_tags: Tuple[str, ...]
    pass_latency_ms: float
    tol_base_score: float
    appeal_exp_pos: int
    appeal_is_new: bool
    tol_win_start: str
    tol_win_end: str
    tol_meta: Dict[str, Any] = field(default_factory=dict)

    def serialize_tol_item(self) -> Dict[str, Any]:
        return {
            "lane_id": self.lane_id,
            "title": self.appeal_title,
            "plaza_region": self.plaza_region,
            "spec_code": self.appeal_code,
            "tags": list(self.tol_tags),
            "pass_latency_ms": self.pass_latency_ms,
            "tol_base_score": self.tol_base_score,
            "exposure_pos": self.appeal_exp_pos,
            "is_new": self.appeal_is_new,
            "window_start": self.tol_win_start,
            "window_end": self.tol_win_end,
            "extra_meta": dict(self.tol_meta),
        }


@dataclass(frozen=True)
class AppealLaneRejectedRow:
    tol_row_idx: int
    tol_cand_id: str
    tol_block_reason: str
    tol_detail: str

    def serialize_tol_rejected(self) -> Dict[str, Any]:
        return {
            "row_index": self.tol_row_idx,
            "candidate_id": self.tol_cand_id,
            "reason_code": self.tol_block_reason,
            "detail": self.tol_detail,
        }


@dataclass(frozen=True)
class AppealLaneStageSummary:
    tol_batch_id: str
    tol_accepted_n: int
    tol_rejected_rows: Tuple[AppealLaneRejectedRow, ...]

    def serialize_tol_stage(self) -> Dict[str, Any]:
        return {
            "batch_id": self.tol_batch_id,
            "accepted_count": self.tol_accepted_n,
            "rejected": [r.serialize_tol_rejected() for r in self.tol_rejected_rows],
        }


@dataclass(frozen=True)
class AppealLaneEditionRecord:
    tol_generation: int
    tol_item_n: int
    tol_source_action: str
    tol_pub_at: str

    def serialize_tol_edition(self) -> Dict[str, Any]:
        return {
            "generation": self.tol_generation,
            "item_count": self.tol_item_n,
            "source_action": self.tol_source_action,
            "published_at": self.tol_pub_at,
        }
