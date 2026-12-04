from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class AppealLaneTermRule:
    tol_rule_id: str
    tol_alias_src: str
    tol_canon_dst: str
    tol_rule_prio: int
    tol_equiv_grp: str
    tol_eff_start: str
    tol_eff_end: str

    def serialize_tol_rule(self) -> Dict[str, Any]:
        return {
            "rule_id": self.tol_rule_id,
            "source_phrase": self.tol_alias_src,
            "canonical_phrase": self.tol_canon_dst,
            "priority": self.tol_rule_prio,
            "equiv_group": self.tol_equiv_grp,
            "eff_start": self.tol_eff_start,
            "eff_end": self.tol_eff_end,
        }


@dataclass(frozen=True)
class AppealLaneTokenSpan:
    tol_surface: str
    tol_normalized: str
    tol_orig_start: int
    tol_orig_end: int
    tol_rewritten: str
    tol_rule_id: str = ""

    def serialize_tol_span(self) -> Dict[str, Any]:
        return {
            "surface": self.tol_surface,
            "normalized": self.tol_normalized,
            "orig_start": self.tol_orig_start,
            "orig_end": self.tol_orig_end,
            "rewritten": self.tol_rewritten,
            "rule_id": self.tol_rule_id,
        }


@dataclass(frozen=True)
class AppealLaneOverlapWarning:
    tol_alias_src: str
    tol_first_rule: str
    tol_second_rule: str
    tol_ov_start: str
    tol_ov_end: str

    def serialize_tol_overlap(self) -> Dict[str, Any]:
        return {
            "source_phrase": self.tol_alias_src,
            "first_rule_id": self.tol_first_rule,
            "second_rule_id": self.tol_second_rule,
            "overlap_start": self.tol_ov_start,
            "overlap_end": self.tol_ov_end,
        }


@dataclass(frozen=True)
class AppealLaneParsedQuery:
    appeal_query: str
    tol_norm_query: str
    tol_rewritten_query: str
    tol_lex_gen: int
    tol_spans: Tuple[AppealLaneTokenSpan, ...] = field(default_factory=tuple)
    tol_terms: Tuple[str, ...] = field(default_factory=tuple)
    tol_equiv_map: Dict[str, Tuple[str, ...]] = field(default_factory=dict)
    tol_overlaps: Tuple[AppealLaneOverlapWarning, ...] = field(default_factory=tuple)
    tol_carryover: Tuple[str, ...] = field(default_factory=tuple)

    def serialize_tol_query(self) -> Dict[str, Any]:
        return {
            "raw_text": self.appeal_query,
            "normalized_text": self.tol_norm_query,
            "rewritten_text": self.tol_rewritten_query,
            "lexicon_generation": self.tol_lex_gen,
            "spans": [sp.serialize_tol_span() for sp in self.tol_spans],
            "expanded_terms": list(self.tol_terms),
            "equivalence_classes": {k: list(v) for k, v in self.tol_equiv_map.items()},
            "overlaps": [ow.serialize_tol_overlap() for ow in self.tol_overlaps],
            "context_carryover": list(self.tol_carryover),
        }
