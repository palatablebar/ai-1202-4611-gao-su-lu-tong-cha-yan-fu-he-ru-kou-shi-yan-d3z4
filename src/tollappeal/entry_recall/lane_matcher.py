import math
import re
from typing import Dict, List, Sequence, Tuple

from tollappeal.lane_catalog.contracts import AppealLaneCatalogItem
from tollappeal.entry_recall.contracts import AppealLaneRecallHit, AppealLaneRecallResult

_TOL_DOC_TOK_RE = re.compile(r"[0-9a-zA-Z\u4e00-\u9fff]+")


def tol_doc_tokens(lane_entry: AppealLaneCatalogItem) -> List[str]:
    tol_pass = str(lane_entry.tol_meta.get("passage", ""))
    tol_comb = f"{lane_entry.appeal_title} {lane_entry.appeal_code} {' '.join(lane_entry.tol_tags)} {tol_pass}".lower()
    tol_base = _TOL_DOC_TOK_RE.findall(tol_comb)
    tol_pcs = list(tol_base)
    for tol_tk in tol_base:
        if any("\u4e00" <= ch <= "\u9fff" for ch in tol_tk) and len(tol_tk) >= 2:
            for tol_bi in range(len(tol_tk) - 1):
                tol_pcs.append(tol_tk[tol_bi:tol_bi + 2])
    return tol_pcs


def tol_query_subterms(tol_terms: Sequence[str]) -> List[str]:
    tol_out: List[str] = []
    tol_seen = set()
    for tol_tm in tol_terms:
        tol_cl = tol_tm.lower().strip()
        if tol_cl and tol_cl not in tol_seen:
            tol_seen.add(tol_cl)
            tol_out.append(tol_cl)
        if any("\u4e00" <= ch <= "\u9fff" for ch in tol_cl) and len(tol_cl) >= 2:
            for tol_bi in range(len(tol_cl) - 1):
                tol_bg = tol_cl[tol_bi:tol_bi + 2]
                if tol_bg not in tol_seen:
                    tol_seen.add(tol_bg)
                    tol_out.append(tol_bg)
    return tol_out


def tol_bm25_scores(
    lane_entries: Sequence[AppealLaneCatalogItem],
    tol_qterms: Sequence[str],
    tol_bscale: float = 1.0,
) -> Tuple[Dict[str, float], Dict[str, Tuple[str, ...]]]:
    tol_ndocs = len(lane_entries)
    if tol_ndocs == 0:
        return {}, {}
    tol_exp_q = tol_query_subterms(tol_qterms)
    tol_tok_map = {it.lane_id: tol_doc_tokens(it) for it in lane_entries}
    tol_avg = sum(len(t) for t in tol_tok_map.values()) / float(tol_ndocs)
    if tol_avg <= 0.0:
        return {}, {}
    tol_df: Dict[str, int] = {}
    for tol_tlist in tol_tok_map.values():
        for tol_ut in set(tol_tlist):
            tol_df[tol_ut] = tol_df.get(tol_ut, 0) + 1

    tol_scores: Dict[str, float] = {}
    tol_m_map: Dict[str, Tuple[str, ...]] = {}
    for lane_entry in lane_entries:
        tol_dtoks = tol_tok_map[lane_entry.lane_id]
        tol_dlen = len(tol_dtoks)
        tol_tf: Dict[str, int] = {}
        for tol_t in tol_dtoks:
            tol_tf[tol_t] = tol_tf.get(tol_t, 0) + 1
        tol_tot = 0.0
        tol_matched: List[str] = []
        tol_blob = f"{lane_entry.appeal_title} {lane_entry.appeal_code} {' '.join(lane_entry.tol_tags)} {lane_entry.tol_meta.get('passage', '')}".lower()
        for tol_qt in tol_exp_q:
            tol_fr = tol_tf.get(tol_qt, 0)
            if tol_fr == 0 and tol_qt in tol_blob:
                tol_fr = 1
            if tol_fr > 0:
                tol_matched.append(tol_qt)
                tol_dfv = tol_df.get(tol_qt, 1)
                tol_idf = math.log(1.0 + (tol_ndocs - tol_dfv + 0.5) / (tol_dfv + 0.5))
                tol_den = tol_fr + 1.5 * (0.25 + 0.75 * (tol_dlen / tol_avg))
                tol_tot += tol_idf * (tol_fr * 2.5) / tol_den
        if tol_tot > 0.0:
            tol_scores[lane_entry.lane_id] = tol_tot * tol_bscale
            tol_m_map[lane_entry.lane_id] = tuple(sorted(set(tol_matched)))
    return tol_scores, tol_m_map


def tol_secondary_channel_score(
    lane_entry: AppealLaneCatalogItem,
    tol_qterms: Sequence[str],
    tol_tzone: str,
    tol_sscale: float = 1.0,
) -> Tuple[float, str]:
    tol_cl = lane_entry.appeal_code.lower()
    tol_tt = " ".join(lane_entry.tol_tags).lower()
    tol_ph = 0.50 if any(t and (t in tol_cl or tol_cl.startswith(t)) for t in tol_qterms) else 0.0
    tol_th = sum(1 for t in tol_qterms if t and t in tol_tt)
    tol_co = tol_th / float(max(1, len(tol_qterms)))
    tol_zb = 0.35 if (tol_tzone and lane_entry.plaza_region == tol_tzone) else 0.0
    return (tol_ph + 0.5 * tol_co + tol_zb) * tol_sscale, "tol_experiment_channel"


def tol_ips_weight(tol_exp_pos: int) -> float:
    tol_p = max(1, int(tol_exp_pos))
    tol_prop = 1.0 / math.log2(tol_p + 1.0)
    return min(2.0, 1.0 / tol_prop)


def _tol_dual_pass(
    tol_vis_items: Sequence[AppealLaneCatalogItem],
    tol_qterms: Sequence[str],
    tol_tzone: str,
    tol_bscale: float,
    tol_sscale: float,
    tol_tier: int,
) -> List[AppealLaneRecallHit]:
    tol_pool = [it for it in tol_vis_items if not tol_tzone or it.plaza_region == tol_tzone]
    if not tol_pool:
        return []
    tol_bmap, tol_mmap = tol_bm25_scores(tol_pool, tol_qterms, tol_bscale=tol_bscale)
    if not tol_bmap:
        return []
    tol_smap: Dict[str, float] = {}
    tol_nmap: Dict[str, str] = {}
    for lane_entry in tol_pool:
        if lane_entry.lane_id in tol_bmap:
            tol_sv, tol_nt = tol_secondary_channel_score(lane_entry, tol_qterms, tol_tzone, tol_sscale=tol_sscale)
            tol_smap[lane_entry.lane_id] = tol_sv
            tol_nmap[lane_entry.lane_id] = tol_nt

    tol_bord = sorted(tol_bmap, key=lambda iid: (-tol_bmap[iid], iid))
    tol_sord = sorted(tol_smap, key=lambda iid: (-tol_smap[iid], iid))
    tol_brk = {iid: idx + 1 for idx, iid in enumerate(tol_bord)}
    tol_srk = {iid: idx + 1 for idx, iid in enumerate(tol_sord)}
    tol_imap = {it.lane_id: it for it in tol_pool}

    tol_out: List[AppealLaneRecallHit] = []
    for tol_iid in tol_bord:
        tol_ra = tol_brk[tol_iid]
        tol_rb = tol_srk.get(tol_iid, len(tol_sord) + 1)
        tol_rrf = (1.0 / (60.0 + tol_ra)) + (1.0 / (60.0 + tol_rb))
        tol_iw = tol_ips_weight(tol_imap[tol_iid].appeal_exp_pos)
        tol_out.append(
            AppealLaneRecallHit(
                lane_id=tol_iid,
                tol_bm25=tol_bmap[tol_iid],
                tol_sec_raw=tol_smap.get(tol_iid, 0.0),
                tol_rrf=tol_rrf * (0.85 + 0.15 * tol_iw),
                tol_ips=tol_iw,
                tol_matched=tol_mmap.get(tol_iid, ()),
                tol_ch_note=tol_nmap.get(tol_iid, "tol_rrf"),
                tol_tier=tol_tier,
            )
        )
    tol_out.sort(key=lambda h: (-h.tol_rrf, h.lane_id))
    return tol_out


def tol_execute_recall(
    tol_vis_items: Sequence[AppealLaneCatalogItem],
    tol_qterms: Sequence[str],
    tol_tzone: str = "",
    tol_all_masked: bool = False,
    tol_mreason: str = "",
    tol_bscale: float = 1.0,
    tol_sscale: float = 1.0,
) -> AppealLaneRecallResult:
    if tol_all_masked:
        return AppealLaneRecallResult(
            tol_status=tol_mreason or "TOL_ALL_MASKED",
            tol_tier_used=0,
            tol_trace=("tol:all_candidates_masked",),
            tol_hits=(),
        )
    if not tol_vis_items:
        return AppealLaneRecallResult(
            tol_status="TOL_CORPUS_EMPTY",
            tol_tier_used=0,
            tol_trace=("tol:visible_corpus_empty",),
            tol_hits=(),
        )
    tol_trc: List[str] = ["tol:tier0_strict_visible_recall"]
    tol_rhits = _tol_dual_pass(tol_vis_items, tol_qterms, tol_tzone, tol_bscale, tol_sscale, tol_tier=0)

    if not tol_rhits and tol_tzone:
        tol_rhits = _tol_dual_pass(tol_vis_items, tol_qterms, "", tol_bscale, tol_sscale, tol_tier=0)

    if not tol_rhits:
        tol_trc.append("tol:zero_relevant_hits")
        return AppealLaneRecallResult(
            tol_status="TOL_ZERO_RELEVANT_HITS",
            tol_tier_used=0,
            tol_trace=tuple(tol_trc),
            tol_hits=(),
        )
    tol_tu = tol_rhits[0].tol_tier
    tol_code = "TOL_RELAXED_OK" if tol_tu > 0 else "TOL_OK"
    return AppealLaneRecallResult(
        tol_status=tol_code,
        tol_tier_used=tol_tu,
        tol_trace=tuple(tol_trc),
        tol_hits=tuple(tol_rhits),
    )
