from typing import Dict, List, Optional, Sequence, Tuple

from tollappeal.lane_catalog.contracts import AppealLaneCatalogItem
from tollappeal.policy_freeze_gate.contracts import (
    AppealLaneAccessGrant,
    AppealLaneGateDecision,
    AppealLaneRestrictionRule,
)


def tol_in_half_open(tol_at: str, tol_start: str, tol_end: str) -> bool:
    return tol_start <= tol_at < tol_end


def tol_verify_user_acl(
    lane_entry: AppealLaneCatalogItem,
    tol_grant: Optional[AppealLaneAccessGrant],
    tol_at: str,
) -> Optional[str]:
    if tol_grant is not None and tol_grant.tol_revoked:
        return "TOL_OPERATOR_SUSPENDED"
    return None


def tol_evaluate_visibility(
    lane_entries: Sequence[AppealLaneCatalogItem],
    tol_rules: Sequence[AppealLaneRestrictionRule],
    tol_at: str,
    tol_grant: Optional[AppealLaneAccessGrant] = None,
) -> Tuple[List[str], List[AppealLaneGateDecision], bool, str]:
    tol_by_id: Dict[str, List[AppealLaneRestrictionRule]] = {}
    for tol_rule in tol_rules:
        tol_by_id.setdefault(tol_rule.lane_id, []).append(tol_rule)

    tol_vis: List[str] = []
    tol_blk: List[AppealLaneGateDecision] = []

    for lane_entry in sorted(lane_entries, key=lambda x: x.lane_id):
        tol_irules = sorted(tol_by_id.get(lane_entry.lane_id, []), key=lambda r: (r.tol_win_start, r.tol_block_reason))
        tol_hit_reason: Optional[str] = None
        for tol_rule in tol_irules:
            if tol_rule.tol_is_blocked and tol_in_half_open(tol_at, tol_rule.tol_win_start, tol_rule.tol_win_end):
                tol_hit_reason = tol_rule.tol_block_reason
                break
        if tol_hit_reason is not None:
            tol_blk.append(AppealLaneGateDecision(lane_entry.lane_id, False, tol_hit_reason))
            continue

        if not tol_in_half_open(tol_at, lane_entry.tol_win_start, lane_entry.tol_win_end):
            tol_blk.append(AppealLaneGateDecision(lane_entry.lane_id, False, "TOL_OUTSIDE_EFFECTIVE_WINDOW"))
            continue

        tol_acl_err = tol_verify_user_acl(lane_entry, tol_grant, tol_at)
        if tol_acl_err is not None:
            tol_blk.append(AppealLaneGateDecision(lane_entry.lane_id, False, tol_acl_err))
            continue

        tol_vis.append(lane_entry.lane_id)

    if not lane_entries:
        return [], tol_blk, False, "TOL_CORPUS_EMPTY"
    if not tol_vis:
        tol_top = tol_blk[0].tol_block_reason if tol_blk else "TOL_ALL_MASKED"
        return [], tol_blk, True, tol_top
    return tol_vis, tol_blk, False, ""
