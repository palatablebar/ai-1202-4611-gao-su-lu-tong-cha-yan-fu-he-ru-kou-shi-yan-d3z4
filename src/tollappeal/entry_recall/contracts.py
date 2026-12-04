from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class AppealLaneRecallHit:
    lane_id: str
    tol_bm25: float
    tol_sec_raw: float
    tol_rrf: float
    tol_ips: float
    tol_matched: Tuple[str, ...]
    tol_ch_note: str
    tol_tier: int = 0

    def serialize_tol_hit(self) -> Dict[str, Any]:
        return {
            "lane_id": self.lane_id,
            "bm25_raw": round(self.tol_bm25, 6),
            "secondary_raw": round(self.tol_sec_raw, 6),
            "rrf_score": round(self.tol_rrf, 6),
            "ips_weight": round(self.tol_ips, 6),
            "matched_terms": list(self.tol_matched),
            "channel_note": self.tol_ch_note,
            "relaxation_tier": self.tol_tier,
        }


@dataclass(frozen=True)
class AppealLaneRecallResult:
    tol_status: str
    tol_tier_used: int
    tol_trace: Tuple[str, ...] = field(default_factory=tuple)
    tol_hits: Tuple[AppealLaneRecallHit, ...] = field(default_factory=tuple)

    def serialize_tol_recall(self) -> Dict[str, Any]:
        return {
            "status_code": self.tol_status,
            "relaxation_tier": self.tol_tier_used,
            "relaxation_trace": list(self.tol_trace),
            "hits": [h.serialize_tol_hit() for h in self.tol_hits],
        }
