"""Compare 4 configurations de recherche avec les notes du juge -> eval/reports/retrieval_results.md.

  A              : vectoriel, requête brute, sans filtre
  A+extraction   : vectoriel, query_en + filtres extraits   (aide-t-elle l'extraction seule ?)
  B sans rerank  : hybride (vectoriel + BM25 + RRF), query_en + filtres  (aide-t-il l'hybride seul ?)
  B              : hybride + reranking, query_en + filtres

Aucun appel Gemini ici : les notes viennent de eval/relevance.jsonl. Les demandes sans aucun produit
pertinent dans le pool (note >= 1) sont exclues des moyennes (nDCG/MRR/rappel n'y ont pas de sens).

Lancer : python -m eval.run_retrieval_eval
"""
from __future__ import annotations

import json
import sys
import statistics
from collections import defaultdict

from eval.common import CONFIGS, RELEVANCE_PATH, REPORTS, load_queries, rank_all
from eval.metrics_retrieval import mrr, ndcg_at_k, recall_at_k

METRICS = ("nDCG@3", "nDCG@10", "MRR", "Recall@10")


def score_run(ranked: list[str], grades: dict[str, int]) -> dict[str, float]:
    return {
        "nDCG@3": ndcg_at_k(ranked, grades, 3),
        "nDCG@10": ndcg_at_k(ranked, grades, 10),
        "MRR": mrr(ranked, grades),
        "Recall@10": recall_at_k(ranked, grades, 10),
    }


def table(rows: dict[str, dict[str, float]], first_col: str) -> list[str]:
    """Tableau markdown ; le meilleur de chaque colonne est en gras."""
    best = {m: max(r[m] for r in rows.values()) for m in METRICS}
    lines = [f"| {first_col} | " + " | ".join(METRICS) + " |", "|---|" + "---:|" * len(METRICS)]
    for name, r in rows.items():
        cells = [f"**{r[m]:.3f}**" if r[m] == best[m] else f"{r[m]:.3f}" for m in METRICS]
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    return lines


def main() -> None:
    from shopagent.search.engine import SearchEngine

    queries = {q["id"]: q for q in load_queries()}
    labels = {}
    for line in RELEVANCE_PATH.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        labels[rec["query_id"]] = rec
    engine = SearchEngine()
    engine.search("warm up", mode="B")

    per_query: dict[str, dict[str, dict[str, float]]] = {}
    excluded, unlabeled, fallbacks = [], 0, []
    for qid, rec in labels.items():
        grades = rec["labels"]
        if max(grades.values()) == 0:
            excluded.append(qid)
            continue
        runs, info = rank_all(engine, queries[qid]["query"])
        if info["error"]:
            fallbacks.append(qid)
        per_query[qid] = {}
        for cfg in CONFIGS:
            ranked = [r.product_id for r in runs[cfg]]
            unlabeled += sum(1 for p in ranked if p not in grades)
            per_query[qid][cfg] = score_run(ranked, grades)

    def mean(ids: list[str]) -> dict[str, dict[str, float]]:
        return {cfg: {m: statistics.fmean(per_query[i][cfg][m] for i in ids) for m in METRICS} for cfg in CONFIGS}

    all_ids = list(per_query)
    by_type: dict[str, list[str]] = defaultdict(list)
    for qid in all_ids:
        by_type[queries[qid]["type"]].append(qid)

    md = ["# Évaluation de la recherche (étape 5a)", "",
          f"- Demandes évaluées : **{len(all_ids)}** (sur {len(labels)} notées ; "
          f"{len(excluded)} exclues car aucun produit pertinent dans le pool : {', '.join(excluded) or 'aucune'}).",
          f"- Juge : `{next(iter(labels.values()))['judge_model']}` ; pool = union des top-10 des 4 configurations.",
          f"- Résultats non notés (hors pool) : {unlabeled} (comptés 0) ; extraction en repli sur la requête brute : "
          f"{len(fallbacks)} demande(s).",
          "- Pertinent = note ≥ 1 pour MRR et Recall ; nDCG utilise le gain 2^note − 1. "
          "Le rappel est relatif au pool noté, pas au catalogue entier.", "",
          "## Global", ""]
    md += table(mean(all_ids), "Configuration")
    md += ["", "## Par type de demande", ""]
    for t in sorted(by_type):
        md += [f"### {t} (n={len(by_type[t])})", ""] + table(mean(by_type[t]), "Configuration") + [""]
    out = REPORTS / "retrieval_results.md"
    REPORTS.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
