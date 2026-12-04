import json
from typing import Any, Dict, List, Sequence, Tuple

from tollappeal.lane_catalog.contracts import AppealLaneCatalogItem, AppealLaneRejectedRow

_TOL_EMPTY_SENTINELS = {"", "-", "n/a", "null", "none", "未知"}


def tol_validate_stage_rows(
    tol_raw_batch: Sequence[Dict[str, Any]],
) -> Tuple[List[AppealLaneCatalogItem], List[AppealLaneRejectedRow]]:
    tol_ok: List[AppealLaneCatalogItem] = []
    tol_bad: List[AppealLaneRejectedRow] = []
    tol_seen_keys = set()

    for tol_idx, tol_rec in enumerate(tol_raw_batch):
        if not isinstance(tol_rec, dict):
            tol_bad.append(AppealLaneRejectedRow(tol_idx, "", "TOL_MALFORMED_ROW", "appeal row must be dict"))
            continue
        tol_iid = str(tol_rec.get("lane_id", tol_rec.get("item_id", ""))).strip()
        tol_ttl = str(tol_rec.get("title", tol_rec.get("appeal_title", ""))).strip()
        tol_zn = str(tol_rec.get("plaza_region", tol_rec.get("zone", ""))).strip()
        tol_cd = str(tol_rec.get("spec_code", tol_rec.get("code", ""))).strip()

        if tol_iid.lower() in _TOL_EMPTY_SENTINELS:
            tol_bad.append(AppealLaneRejectedRow(tol_idx, tol_iid, "TOL_MISSING_ID", "missing lane_id"))
            continue
        if tol_iid in tol_seen_keys:
            tol_bad.append(AppealLaneRejectedRow(tol_idx, tol_iid, "TOL_DUPLICATE_BATCH_ID", "duplicate lane_id"))
            continue
        if tol_ttl.lower() in _TOL_EMPTY_SENTINELS or tol_zn.lower() in _TOL_EMPTY_SENTINELS or tol_cd.lower() in _TOL_EMPTY_SENTINELS:
            tol_bad.append(AppealLaneRejectedRow(tol_idx, tol_iid, "TOL_MISSING_REQUIRED_FIELD", "appeal title/zone/code missing"))
            continue

        tol_rtags = tol_rec.get("tags", [])
        if not isinstance(tol_rtags, list) or not [t for t in tol_rtags if str(t).strip()]:
            tol_bad.append(AppealLaneRejectedRow(tol_idx, tol_iid, "TOL_EMPTY_TAGS", "appeal tags empty"))
            continue
        tol_tags = tuple(str(t).strip() for t in tol_rtags if str(t).strip())

        try:
            tol_mv = float(tol_rec.get("pass_latency_ms", tol_rec.get("base_metric", -1.0)))
            tol_sv = float(tol_rec.get("tol_base_score", tol_rec.get("base_score", -1.0)))
            tol_ep = max(1, int(tol_rec.get("exposure_pos", 1)))
        except (TypeError, ValueError):
            tol_bad.append(AppealLaneRejectedRow(tol_idx, tol_iid, "TOL_INVALID_NUMERIC", "invalid pass_latency_ms or score"))
            continue

        if tol_mv < 0.0:
            tol_bad.append(AppealLaneRejectedRow(tol_idx, tol_iid, "TOL_NEGATIVE_METRIC", f"pass_latency_ms {tol_mv} < 0"))
            continue
        if not (0.0 <= tol_sv <= 1.0):
            tol_bad.append(AppealLaneRejectedRow(tol_idx, tol_iid, "TOL_SCORE_OUT_OF_RANGE", f"tol_base_score {tol_sv} out of range"))
            continue

        tol_ws = str(tol_rec.get("window_start", "2026-01-01T00:00:00Z")).strip()
        tol_we = str(tol_rec.get("window_end", "2027-06-01T00:00:00Z")).strip()
        if tol_we <= tol_ws:
            tol_bad.append(AppealLaneRejectedRow(tol_idx, tol_iid, "TOL_INVALID_WINDOW", "tol_win_end <= tol_win_start"))
            continue

        tol_std_keys = {
            "lane_id", "item_id", "title", "appeal_title", "plaza_region", "zone",
            "spec_code", "code", "tags", "pass_latency_ms", "base_metric",
            "tol_base_score", "base_score", "exposure_pos", "is_new",
            "window_start", "window_end", "extra_meta",
        }
        tol_meta = dict(tol_rec.get("extra_meta", {})) if isinstance(tol_rec.get("extra_meta"), dict) else {}
        for tol_mk, tol_mv2 in tol_rec.items():
            if tol_mk not in tol_std_keys:
                tol_meta[tol_mk] = tol_mv2

        tol_seen_keys.add(tol_iid)
        tol_ok.append(
            AppealLaneCatalogItem(
                lane_id=tol_iid,
                appeal_title=tol_ttl,
                plaza_region=tol_zn,
                appeal_code=tol_cd,
                tol_tags=tol_tags,
                pass_latency_ms=tol_mv,
                tol_base_score=tol_sv,
                appeal_exp_pos=tol_ep,
                appeal_is_new=bool(tol_rec.get("is_new", False)),
                tol_win_start=tol_ws,
                tol_win_end=tol_we,
                tol_meta=tol_meta,
            )
        )
    return tol_ok, tol_bad


def tol_serialize_catalog(lane_entries: Sequence[AppealLaneCatalogItem]) -> str:
    tol_ord = sorted(lane_entries, key=lambda x: x.lane_id)
    return json.dumps([it.serialize_tol_item() for it in tol_ord], ensure_ascii=False, sort_keys=True)


def tol_deserialize_catalog(tol_blob: str) -> List[AppealLaneCatalogItem]:
    tol_raw = json.loads(tol_blob)
    tol_out: List[AppealLaneCatalogItem] = []
    for tol_e in tol_raw:
        tol_out.append(
            AppealLaneCatalogItem(
                lane_id=str(tol_e["lane_id"]),
                appeal_title=str(tol_e["title"]),
                plaza_region=str(tol_e["plaza_region"]),
                appeal_code=str(tol_e["spec_code"]),
                tol_tags=tuple(tol_e["tags"]),
                pass_latency_ms=float(tol_e["pass_latency_ms"]),
                tol_base_score=float(tol_e["tol_base_score"]),
                appeal_exp_pos=int(tol_e.get("exposure_pos", 1)),
                appeal_is_new=bool(tol_e.get("is_new", False)),
                tol_win_start=str(tol_e["window_start"]),
                tol_win_end=str(tol_e["window_end"]),
                tol_meta=dict(tol_e.get("extra_meta", {})),
            )
        )
    return tol_out
