import sqlite3
from typing import Any, Dict, List, Optional, Sequence

from tollappeal.appeal_parser.contracts import AppealLaneParsedQuery, AppealLaneTermRule
from tollappeal.appeal_parser.cargo_lexicon import (
    tol_build_equivalence_classes,
    tol_detect_rule_overlaps,
    tol_merge_dialog_context,
    tol_rewrite_with_spans,
    tol_select_best_rules,
)


class AppealLaneLexiconService:
    def __init__(self, tol_conn: sqlite3.Connection) -> None:
        self._tol_conn = tol_conn

    def current_tol_lex_gen(self) -> int:
        tol_row = self._tol_conn.execute(
            "SELECT tol_generation FROM tol_edition_ledger WHERE tol_domain_slot = ?",
            ("lexicon",),
        ).fetchone()
        return int(tol_row[0]) if tol_row else 1

    def list_tol_rules(self) -> List[AppealLaneTermRule]:
        tol_rows = self._tol_conn.execute(
            "SELECT tol_rule_id, tol_alias_src, tol_canon_dst, tol_rule_prio, tol_equiv_grp, tol_eff_start, tol_eff_end "
            "FROM tol_lexicon_rules ORDER BY tol_rule_prio DESC, tol_rule_id ASC"
        ).fetchall()
        return [
            AppealLaneTermRule(
                tol_rule_id=r[0],
                tol_alias_src=r[1],
                tol_canon_dst=r[2],
                tol_rule_prio=int(r[3]),
                tol_equiv_grp=r[4],
                tol_eff_start=r[5],
                tol_eff_end=r[6],
            )
            for r in tol_rows
        ]

    def upsert_tol_rule(self, tol_payload: Dict[str, Any], tol_at: str) -> Dict[str, Any]:
        tol_rid = str(tol_payload.get("rule_id", "")).strip()
        tol_src = str(tol_payload.get("source", tol_payload.get("source_phrase", ""))).strip()
        tol_dst = str(tol_payload.get("canonical", tol_payload.get("canonical_phrase", ""))).strip()
        if not tol_rid or not tol_src or not tol_dst:
            raise ValueError("TOL_INVALID_LEXICON_RULE")
        tol_prio = int(tol_payload.get("priority", 10))
        tol_grp = str(tol_payload.get("equiv_group", "")).strip()
        tol_es = str(tol_payload.get("eff_start", "2026-01-01T00:00:00Z")).strip()
        tol_ee = str(tol_payload.get("eff_end", "2027-01-01T00:00:00Z")).strip()
        if tol_ee <= tol_es:
            raise ValueError("TOL_INVALID_EFFECTIVE_WINDOW")
        with self._tol_conn:
            self._tol_conn.execute(
                "INSERT INTO tol_lexicon_rules "
                "(tol_rule_id, tol_alias_src, tol_canon_dst, tol_rule_prio, tol_equiv_grp, tol_eff_start, tol_eff_end) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(tol_rule_id) DO UPDATE SET "
                "tol_alias_src=excluded.tol_alias_src, tol_canon_dst=excluded.tol_canon_dst, "
                "tol_rule_prio=excluded.tol_rule_prio, tol_equiv_grp=excluded.tol_equiv_grp, "
                "tol_eff_start=excluded.tol_eff_start, tol_eff_end=excluded.tol_eff_end",
                (tol_rid, tol_src, tol_dst, tol_prio, tol_grp, tol_es, tol_ee),
            )
            self._tol_conn.execute(
                "UPDATE tol_edition_ledger SET tol_generation = tol_generation + 1, tol_updated_at = ? WHERE tol_domain_slot = ?",
                (tol_at, "lexicon"),
            )
        tol_gen = self.current_tol_lex_gen()
        tol_ovs = tol_detect_rule_overlaps(self.list_tol_rules())
        return {
            "rule_id": tol_rid,
            "lexicon_generation": tol_gen,
            "overlap_count": len(tol_ovs),
            "overlaps": [o.serialize_tol_overlap() for o in tol_ovs],
        }

    def parse_tol_request(
        self,
        appeal_query: str,
        tol_at: str,
        tol_history: Optional[Sequence[str]] = None,
    ) -> AppealLaneParsedQuery:
        tol_rules = self.list_tol_rules()
        tol_amap = tol_select_best_rules(tol_rules, tol_at)
        tol_ntxt, tol_rtxt, tol_sp, tol_exp = tol_rewrite_with_spans(appeal_query, tol_amap)
        tol_carry = tol_merge_dialog_context(tol_exp, list(tol_history or ()))
        for tol_ct in tol_carry:
            if tol_ct not in tol_exp:
                tol_exp.append(tol_ct)
        tol_eq = tol_build_equivalence_classes(tol_rules)
        tol_ovs = tol_detect_rule_overlaps(tol_rules)
        return AppealLaneParsedQuery(
            appeal_query=appeal_query,
            tol_norm_query=tol_ntxt,
            tol_rewritten_query=tol_rtxt,
            tol_lex_gen=self.current_tol_lex_gen(),
            tol_spans=tuple(tol_sp),
            tol_terms=tuple(tol_exp),
            tol_equiv_map=tol_eq,
            tol_overlaps=tuple(tol_ovs),
            tol_carryover=tol_carry,
        )
