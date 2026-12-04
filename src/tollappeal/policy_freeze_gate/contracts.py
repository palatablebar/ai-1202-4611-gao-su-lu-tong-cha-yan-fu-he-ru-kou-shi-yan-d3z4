from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class AppealLaneRestrictionRule:
    lane_id: str
    tol_block_reason: str
    tol_win_start: str
    tol_win_end: str
    tol_is_blocked: bool

    def serialize_tol_restriction(self) -> Dict[str, Any]:
        return {
            "lane_id": self.lane_id,
            "reason_code": self.tol_block_reason,
            "win_start": self.tol_win_start,
            "win_end": self.tol_win_end,
            "suspended": self.tol_is_blocked,
        }


@dataclass(frozen=True)
class AppealLaneAccessGrant:
    tol_user_id: str
    tol_tenant: str
    tol_role: str
    tol_win_start: str
    tol_win_end: str
    tol_revoked: bool

    def serialize_tol_grant(self) -> Dict[str, Any]:
        return {
            "user_id": self.tol_user_id,
            "tenant": self.tol_tenant,
            "role": self.tol_role,
            "win_start": self.tol_win_start,
            "win_end": self.tol_win_end,
            "revoked": self.tol_revoked,
        }


@dataclass(frozen=True)
class AppealLaneGateDecision:
    lane_id: str
    tol_allowed: bool
    tol_block_reason: str

    def serialize_tol_decision(self) -> Dict[str, Any]:
        return {
            "lane_id": self.lane_id,
            "allowed": self.tol_allowed,
            "reason_code": self.tol_block_reason,
        }


@dataclass(frozen=True)
class AppealLaneVisibilitySnapshot:
    tol_rest_gen: int
    tol_visible_ids: Tuple[str, ...] = field(default_factory=tuple)
    tol_blocked: Tuple[AppealLaneGateDecision, ...] = field(default_factory=tuple)
    tol_all_masked: bool = False
    tol_mask_reason: str = ""

    def serialize_tol_visibility(self) -> Dict[str, Any]:
        return {
            "restriction_generation": self.tol_rest_gen,
            "visible_ids": list(self.tol_visible_ids),
            "blocked": [b.serialize_tol_decision() for b in self.tol_blocked],
            "all_masked": self.tol_all_masked,
            "mask_reason": self.tol_mask_reason,
        }
