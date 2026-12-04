from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class AppealLaneEditionVector:
    tol_lex_g: int
    tol_cat_g: int
    tol_res_g: int
    tol_tel_g: int

    def serialize_tol_editions(self) -> Dict[str, int]:
        return {
            "lexicon": self.tol_lex_g,
            "catalog": self.tol_cat_g,
            "restriction": self.tol_res_g,
            "telemetry": self.tol_tel_g,
        }


@dataclass(frozen=True)
class GuardrailTicket:
    tol_receipt_id: str
    tol_issued_at: str
    tol_query_text: str
    tol_outcome_code: str
    tol_editions: AppealLaneEditionVector
    tol_edition_digest: str
    tol_item_ids: Tuple[str, ...] = field(default_factory=tuple)
    tol_feedback_cnt: int = 0

    def serialize_tol_receipt(self) -> Dict[str, Any]:
        return {
            "receipt_id": self.tol_receipt_id,
            "issued_at": self.tol_issued_at,
            "query_text": self.tol_query_text,
            "outcome_code": self.tol_outcome_code,
            "editions": self.tol_editions.serialize_tol_editions(),
            "edition_digest": self.tol_edition_digest,
            "item_ids": list(self.tol_item_ids),
            "feedback_count": self.tol_feedback_cnt,
        }


@dataclass(frozen=True)
class AppealLaneReceiptCheck:
    tol_receipt_id: str
    tol_valid: bool
    tol_block_reason: str
    tol_mismatched: Tuple[str, ...] = field(default_factory=tuple)
    tol_bound_ed: Dict[str, int] = field(default_factory=dict)
    tol_live_ed: Dict[str, int] = field(default_factory=dict)

    def serialize_tol_check(self) -> Dict[str, Any]:
        return {
            "receipt_id": self.tol_receipt_id,
            "valid": self.tol_valid,
            "reason_code": self.tol_block_reason,
            "mismatched_slots": list(self.tol_mismatched),
            "bound_editions": dict(self.tol_bound_ed),
            "live_editions": dict(self.tol_live_ed),
        }
