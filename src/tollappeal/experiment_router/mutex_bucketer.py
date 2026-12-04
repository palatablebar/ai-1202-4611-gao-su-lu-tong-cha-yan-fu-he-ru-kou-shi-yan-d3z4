import hashlib
import math
from typing import Dict, List, Sequence, Tuple

from tollappeal.lane_catalog.contracts import AppealLaneCatalogItem
from tollappeal.entry_recall.contracts import AppealLaneRecallHit
from tollappeal.srm_telemetry.contracts import AppealLaneResolvedSignal
from tollappeal.experiment_router.contracts import AppealLaneRankedEntry

_TOL_LATENCY_REF_MS = 200.0
_TOL_LATENCY_WEIGHT = 0.3


def tol_latency_score_adjust(tol_smooth_ms: float) -> float:
    """按本入口平滑查验耗时给出独立的加分项：耗时越短加分越高，只依赖自身读数。"""
    tol_v = max(0.0, float(tol_smooth_ms))
    return _TOL_LATENCY_WEIGHT * (_TOL_LATENCY_REF_MS / (_TOL_LATENCY_REF_MS + tol_v))


def tol_stable_softmax(tol_logits: Sequence[float], tol_temp: float = 1.0) -> List[float]:
    if not tol_logits:
        return []
    tol_t = max(1e-6, float(tol_temp))
    tol_sc = [float(x) / tol_t for x in tol_logits]
    tol_pk = max(tol_sc)
    tol_ex = [math.exp(x - tol_pk) for x in tol_sc]
    tol_dn = sum(tol_ex)
    if tol_dn <= 0.0:
        return [1.0 / len(tol_logits) for _ in tol_logits]
    return [v / tol_dn for v in tol_ex]


def tol_hash_bucket_arm(tol_subj: str, tol_layer: str, tol_salt: str = "tol-exp-v1", tol_pct: int = 50) -> str:
    tol_dig = hashlib.sha256(f"{tol_layer}:{tol_salt}:{tol_subj}".encode("utf-8")).hexdigest()
    tol_slot = int(tol_dig[:8], 16) % 100
    return "treatment" if tol_slot < tol_pct else "control"


def tol_select_entries(
    tol_hits: Sequence[AppealLaneRecallHit],
    tol_imap: Dict[str, AppealLaneCatalogItem],
    tol_smap: Dict[str, AppealLaneResolvedSignal],
    tol_limit: int,
    tol_subj: str = "anon",
    tol_layer: str = "tol_layer",
    tol_tripped: bool = False,
) -> Tuple[List[AppealLaneRankedEntry], str]:
    tol_raw_arm = tol_hash_bucket_arm(tol_subj, tol_layer)
    tol_eff_arm = "control" if tol_tripped else tol_raw_arm
    tol_fhits = [h for h in tol_hits if str(tol_imap[h.lane_id].tol_meta.get("arm", tol_eff_arm)) == tol_eff_arm]
    tol_pool = tol_fhits if tol_fhits else list(tol_hits)
    tol_scored: List[Tuple[float, AppealLaneRecallHit]] = []
    for tol_hit in tol_pool:
        lane_entry = tol_imap[tol_hit.lane_id]
        tol_sig = tol_smap[tol_hit.lane_id]
        tol_logit = (tol_hit.tol_rrf * 30.0) + lane_entry.tol_base_score + tol_latency_score_adjust(tol_sig.tol_smooth_val)
        tol_scored.append((tol_logit, tol_hit))
    tol_scored.sort(key=lambda t: (-t[0], t[1].lane_id))
    tol_top = tol_scored[: max(0, int(tol_limit))]
    tol_prs = tol_stable_softmax([t[0] for t in tol_top], tol_temp=1.0)
    tol_res: List[AppealLaneRankedEntry] = []
    for tol_idx, (tol_logit, tol_hit) in enumerate(tol_top):
        lane_entry = tol_imap[tol_hit.lane_id]
        tol_sig = tol_smap[tol_hit.lane_id]
        tol_rsn = "TOL_BREAKER_CONTROL_FALLBACK" if tol_tripped else f"TOL_ROUTED_{tol_eff_arm.upper()}"
        tol_res.append(
            AppealLaneRankedEntry(
                lane_id=lane_entry.lane_id,
                appeal_title=lane_entry.appeal_title,
                plaza_region=lane_entry.plaza_region,
                tol_score=tol_logit,
                tol_prob=tol_prs[tol_idx],
                tol_sig_val=tol_sig.tol_canon_val,
                tol_sig_src=tol_sig.tol_src_kind,
                tol_fb_reason=tol_sig.tol_fb_reason,
                tol_dec_reason=tol_rsn,
                tol_exp_arm=tol_eff_arm,
                tol_sig_smooth=tol_sig.tol_smooth_val,
            )
        )
    tol_res.sort(key=lambda e: (-e.tol_score, e.lane_id))
    return tol_res, tol_eff_arm

