from typing import Sequence

from tollappeal.appeal_parser.contracts import AppealLaneParsedQuery
from tollappeal.lane_catalog.contracts import AppealLaneCatalogItem
from tollappeal.policy_freeze_gate.contracts import AppealLaneVisibilitySnapshot
from tollappeal.entry_recall.contracts import AppealLaneRecallResult
from tollappeal.entry_recall.lane_matcher import tol_execute_recall


class AppealLaneRecallService:
    def retrieve_tol_candidates(
        self,
        tol_parsed: AppealLaneParsedQuery,
        lane_entries: Sequence[AppealLaneCatalogItem],
        tol_vis: AppealLaneVisibilitySnapshot,
        tol_tzone: str = "",
        tol_bscale: float = 1.0,
        tol_sscale: float = 1.0,
    ) -> AppealLaneRecallResult:
        tol_vset = set(tol_vis.tol_visible_ids)
        tol_vitems = [it for it in lane_entries if it.lane_id in tol_vset]
        return tol_execute_recall(
            tol_vis_items=tol_vitems,
            tol_qterms=tol_parsed.tol_terms,
            tol_tzone=tol_tzone,
            tol_all_masked=tol_vis.tol_all_masked,
            tol_mreason=tol_vis.tol_mask_reason,
            tol_bscale=tol_bscale,
            tol_sscale=tol_sscale,
        )
