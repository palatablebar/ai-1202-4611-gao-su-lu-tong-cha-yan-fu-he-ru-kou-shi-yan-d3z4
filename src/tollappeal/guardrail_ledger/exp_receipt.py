import hashlib
import json
import os
from pathlib import Path
from typing import Dict, List, Sequence

from tollappeal.guardrail_ledger.contracts import AppealLaneEditionVector, AppealLaneReceiptCheck


def tol_compute_edition_digest(tol_editions: AppealLaneEditionVector, tol_iids: Sequence[str], tol_outc: str) -> str:
    tol_body = json.dumps(
        {"editions": tol_editions.serialize_tol_editions(), "items": list(tol_iids), "outcome": tol_outc, "pkg": "tollappeal"},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(tol_body.encode("utf-8")).hexdigest()[:24]


def tol_build_receipt_id(tol_at: str, appeal_query: str, tol_dig: str) -> str:
    tol_seed = f"{tol_at}|{appeal_query}|{tol_dig}|GRD"
    return "GRD-" + hashlib.sha256(tol_seed.encode("utf-8")).hexdigest()[:12].upper()


def tol_compare_editions(
    tol_receipt_id: str,
    tol_bound: AppealLaneEditionVector,
    tol_live: AppealLaneEditionVector,
) -> AppealLaneReceiptCheck:
    tol_bm = tol_bound.serialize_tol_editions()
    tol_lm = tol_live.serialize_tol_editions()
    tol_diffs: List[str] = [sl for sl in ("lexicon", "catalog", "restriction", "telemetry") if tol_bm[sl] != tol_lm[sl]]
    if tol_diffs:
        return AppealLaneReceiptCheck(
            tol_receipt_id=tol_receipt_id,
            tol_valid=False,
            tol_block_reason="TOL_STALE_EDITION_MISMATCH",
            tol_mismatched=tuple(tol_diffs),
            tol_bound_ed=tol_bm,
            tol_live_ed=tol_lm,
        )
    return AppealLaneReceiptCheck(
        tol_receipt_id=tol_receipt_id,
        tol_valid=True,
        tol_block_reason="TOL_RECEIPT_VALID",
        tol_mismatched=(),
        tol_bound_ed=tol_bm,
        tol_live_ed=tol_lm,
    )


def tol_atomic_write_json(tol_dst: Path, tol_payload: Dict[str, object]) -> Path:
    tol_dst.parent.mkdir(parents=True, exist_ok=True)
    tol_tmp = tol_dst.with_suffix(tol_dst.suffix + ".tmp")
    tol_tmp.write_text(json.dumps(tol_payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tol_tmp, tol_dst)
    return tol_dst
