from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import math
from typing import Dict, List, Sequence, Tuple

from tollappeal.lane_catalog.contracts import AppealLaneCatalogItem
from tollappeal.srm_telemetry.contracts import (
    AppealLaneGuardrailSummary,
    AppealLaneResolvedSignal,
    AppealLaneTelemetryPoint,
)

_TOL_PRI_UNIT = "ms"
_TOL_ALT_UNIT = "sec"
_TOL_ALT_SCALE = Decimal("1000.0000000000")


def tol_convert_to_canonical_unit(tol_val: float, tol_unit: str) -> Tuple[float, str]:
    tol_cu = tol_unit.strip()
    tol_dv = Decimal(str(tol_val))
    if tol_cu == _TOL_PRI_UNIT:
        tol_q = tol_dv.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
        return float(tol_q), _TOL_PRI_UNIT
    if tol_cu == _TOL_ALT_UNIT:
        tol_c = (tol_dv * _TOL_ALT_SCALE).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
        return float(tol_c), _TOL_PRI_UNIT
    raise ValueError(f"TOL_UNSUPPORTED_UNIT: {tol_cu}")


def tol_welford_standardize(tol_vals: Dict[str, float], tol_eps: float = 1e-9) -> Dict[str, float]:
    if not tol_vals:
        return {}
    tol_keys = sorted(tol_vals)
    tol_n = 0
    tol_mu = 0.0
    tol_m2 = 0.0
    for tol_k in tol_keys:
        tol_x = float(tol_vals[tol_k])
        tol_n += 1
        tol_d1 = tol_x - tol_mu
        tol_mu += tol_d1 / tol_n
        tol_d2 = tol_x - tol_mu
        tol_m2 += tol_d1 * tol_d2
    tol_var = max(0.0, tol_m2 / tol_n)
    tol_den = math.sqrt(tol_var + tol_eps)
    return {tol_k: (float(tol_vals[tol_k]) - tol_mu) / tol_den for tol_k in tol_keys}


def tol_time_decay(tol_samp_iso: str, tol_at: str, tol_hl_h: float = 24.0) -> float:
    tol_t0 = datetime.fromisoformat(tol_samp_iso.replace("Z", "+00:00"))
    tol_t1 = datetime.fromisoformat(tol_at.replace("Z", "+00:00"))
    tol_age = max(0.0, (tol_t1 - tol_t0).total_seconds() / 3600.0)
    return math.exp(-math.log(2.0) * tol_age / max(1.0, tol_hl_h))


def tol_decay_weighted_latency(
    tol_pairs: Sequence[Tuple[str, float]],
    tol_at: str,
    tol_hl_h: float = 24.0,
) -> float:
    """对同一入口的历史读数做时间衰减加权平滑（对数域），返回毫秒量纲的估值。

    - 权重随采样时刻按半衰期指数衰减，旧读数影响随时间减弱；
    - 对数域平均削弱单次尖峰的杠杆，入口持续变慢时估值才会持续抬升；
    - 仅消费本入口的读数序列，其他入口（含已停办入口）的读数不参与。
    """
    tol_num = 0.0
    tol_den = 0.0
    for tol_sa, tol_val in tol_pairs:
        tol_w = tol_time_decay(tol_sa, tol_at, tol_hl_h)
        if tol_w <= 0.0:
            continue
        tol_num += tol_w * math.log(max(float(tol_val), 1e-6))
        tol_den += tol_w
    if tol_den <= 0.0:
        return 0.0
    return math.exp(tol_num / tol_den)


def tol_compute_srm_guardrail(
    tol_readings: Sequence[AppealLaneTelemetryPoint],
    tol_at: str,
    tol_srm_lim: float = 6.635,
    tol_err_lim: float = 0.05,
) -> AppealLaneGuardrailSummary:
    tol_cn = 0
    tol_tn = 0
    tol_tf = 0
    for tol_obs in tol_readings:
        if tol_obs.tol_sampled_at <= tol_at and tol_obs.tol_arrived_at <= tol_at:
            if tol_obs.tol_exp_arm == "control":
                tol_cn += max(0, tol_obs.tol_arm_impr)
            elif tol_obs.tol_exp_arm == "treatment":
                tol_tn += max(0, tol_obs.tol_arm_impr)
                tol_tf += max(0, tol_obs.tol_arm_fail)
    tol_tot = tol_cn + tol_tn
    if tol_tot == 0:
        return AppealLaneGuardrailSummary()
    tol_exp = tol_tot / 2.0
    tol_chi2 = ((tol_cn - tol_exp) ** 2) / tol_exp + ((tol_tn - tol_exp) ** 2) / tol_exp
    tol_fr = (tol_tf / float(tol_tn)) if tol_tn > 0 else 0.0
    tol_rs: List[str] = []
    if tol_chi2 > tol_srm_lim:
        tol_rs.append("TOL_SRM_IMBALANCE")
    if tol_fr > tol_err_lim:
        tol_rs.append("TOL_ERROR_RATE_BREACH")
    return AppealLaneGuardrailSummary(
        tol_ctrl_n=tol_cn,
        tol_trt_n=tol_tn,
        tol_trt_fail=tol_tf,
        tol_chi2=tol_chi2,
        tol_fail_rate=tol_fr,
        tol_breached=bool(tol_rs),
        tol_breach_msg=",".join(tol_rs),
    )


def tol_resolve_point_in_time_signals(
    lane_entries: Sequence[AppealLaneCatalogItem],
    tol_readings: Sequence[AppealLaneTelemetryPoint],
    tol_at: str,
) -> Dict[str, AppealLaneResolvedSignal]:
    tol_latest: Dict[str, AppealLaneTelemetryPoint] = {}
    tol_hist: Dict[str, List[Tuple[str, float]]] = {}
    tol_late = set()
    for tol_obs in tol_readings:
        if tol_obs.tol_sampled_at <= tol_at and tol_obs.tol_arrived_at <= tol_at:
            tol_prev = tol_latest.get(tol_obs.lane_id)
            if tol_prev is None or (tol_obs.tol_sampled_at, tol_obs.tol_arrived_at) >= (tol_prev.tol_sampled_at, tol_prev.tol_arrived_at):
                tol_latest[tol_obs.lane_id] = tol_obs
            try:
                tol_hv, _ = tol_convert_to_canonical_unit(tol_obs.tol_obs_val, tol_obs.tol_obs_unit)
            except ValueError:
                continue
            tol_hist.setdefault(tol_obs.lane_id, []).append((tol_obs.tol_sampled_at, tol_hv))
        else:
            tol_late.add(tol_obs.lane_id)

    tol_nums: Dict[str, float] = {}
    tol_st: Dict[str, Tuple[str, str, str, float]] = {}
    for lane_entry in sorted(lane_entries, key=lambda x: x.lane_id):
        tol_obs = tol_latest.get(lane_entry.lane_id)
        if tol_obs is not None:
            try:
                tol_cv, _ = tol_convert_to_canonical_unit(tol_obs.tol_obs_val, tol_obs.tol_obs_unit)
                tol_dc = tol_time_decay(tol_obs.tol_sampled_at, tol_at)
                tol_nums[lane_entry.lane_id] = tol_cv
                tol_st[lane_entry.lane_id] = ("telemetry_live", tol_obs.tol_schema_ver, "", tol_dc)
                continue
            except ValueError:
                pass
        tol_fbr = "TOL_TELEMETRY_LATE_FALLBACK" if lane_entry.lane_id in tol_late else "TOL_CATALOG_NOMINAL_FALLBACK"
        tol_nums[lane_entry.lane_id] = float(lane_entry.pass_latency_ms)
        tol_st[lane_entry.lane_id] = ("catalog_fallback", "nominal", tol_fbr, 1.0)

    tol_zmap = tol_welford_standardize(tol_nums)
    tol_res: Dict[str, AppealLaneResolvedSignal] = {}
    for tol_iid in sorted(tol_nums):
        tol_sk, tol_sv, tol_fb, tol_dc = tol_st[tol_iid]
        tol_smooth = tol_decay_weighted_latency(tol_hist.get(tol_iid, ()), tol_at)
        if tol_smooth <= 0.0:
            tol_smooth = tol_nums[tol_iid]
        tol_res[tol_iid] = AppealLaneResolvedSignal(
            lane_id=tol_iid,
            tol_canon_val=tol_nums[tol_iid],
            tol_obs_unit=_TOL_PRI_UNIT,
            tol_zscore=tol_zmap.get(tol_iid, 0.0),
            tol_src_kind=tol_sk,
            tol_schema_ver=tol_sv,
            tol_fb_reason=tol_fb,
            tol_decay=tol_dc,
            tol_smooth_val=tol_smooth,
        )
    return tol_res
