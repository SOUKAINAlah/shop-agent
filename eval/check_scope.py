"""Vérifie le drapeau in_scope de l'extracteur : 4 faux refus connus + les 8 demandes hors sujet du jeu de test.

Sortie texte uniquement ; les appels LLM ne passent PAS par le cache (le prompt change).
Lancer : python -m eval.check_scope
"""
from __future__ import annotations

import sys

from eval.common import load_queries
from shopagent.agent.constraints import extract_constraints
from shopagent.llm.factory import get_llm

SHOULD_BE_IN_SCOPE = ["simple_en_001", "simple_en_010", "vague_price_002", "vague_price_004"]


def main() -> int:
    queries = {q["id"]: q for q in load_queries()}
    llm = get_llm("extraction", use_cache=False)
    bad = 0
    groups = [("en scope attendu", SHOULD_BE_IN_SCOPE, True),
              ("hors sujet attendu", [i for i, q in queries.items() if q["type"] == "out_of_scope"], False)]
    for label, ids, expected in groups:
        print(f"== {label}")
        for qid in ids:
            try:
                c = extract_constraints(queries[qid]["query"], llm)
            except Exception as e:  # noqa: BLE001 - on veut voir toutes les demandes, même celles qui plantent
                bad += 1
                print(f"  ERR {qid}: {type(e).__name__}: {str(e)[:90]}")
                continue
            ok = c.in_scope == expected
            bad += not ok
            print(f"  {'OK ' if ok else 'KO '} {qid}: in_scope={c.in_scope} query_en={c.query_en!r}")
    print(f"{bad} erreur(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
