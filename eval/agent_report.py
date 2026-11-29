"""Construit eval/reports/agent_results.md : agent A vs B, global et par type de demande.

Toutes les comparaisons se font sur les demandes présentes dans A ET B (appariées) : si B n'est pas
terminé, A est restreint aux mêmes demandes. Les notes du juge (eval/runs/judge.jsonl) sont facultatives.

Lancer : python -m eval.agent_report
"""
from __future__ import annotations

import json
import statistics as st
import sys
from collections import defaultdict
from typing import Any

import pandas as pd

from eval.common import EVAL_DIR, REPORTS, load_queries, stratified_subset
from eval.judge import CRITERIA
from eval.metrics_rules import evaluate_rules, sign_test_p
from shopagent.config import ROOT, load_config

RUNS_DIR = EVAL_DIR / "runs"
LIMITS_PATH = REPORTS / "test_set_limits.md"


def read_jsonl(path) -> list[dict[str, Any]]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()] if path.exists() else []


def pct(values: list[bool]) -> str:
    return f"{100 * sum(values) / len(values):.0f}% ({sum(values)}/{len(values)})" if values else "n/a"


def mean(values: list[float]) -> str:
    vals = [v for v in values if v is not None]
    return f"{st.fmean(vals):.2f}" if vals else "n/a"


def pctile(values: list[float], q: float) -> float:
    vals = sorted(v for v in values if v is not None)
    return vals[min(len(vals) - 1, int(q * len(vals)))] if vals else float("nan")


def summarize(rows: list[dict[str, Any]], judge: dict[str, dict[str, Any]]) -> dict[str, str]:
    """Une ligne de tableau : métriques règles + moyennes du juge pour un ensemble de demandes."""
    r = [x["rules"] for x in rows]
    budget = [x["budget_respected"] for x in r if x["budget_respected"] is not None]
    none_expected = [x["recs_when_none_expected"] for x, row in zip(r, rows) if row["expected"] != "ok"]
    lat = [x["latency_ms"] for x in r if x["latency_ms"] is not None]
    out = {
        "n": str(len(rows)),
        "statut correct": pct([x["status_correct"] for x in r]),
        "budget respecté": pct(budget),
        "reco à tort (impossible / hors sujet)": pct(none_expected),
        "hallucination": pct([x["hallucination"] for x in r]),
        "part dans la bonne catégorie": mean([x["category_share"] for x in r]),
        "nb reco (moy.)": mean([x["n_recs"] for x in r]),
        "erreurs": str(sum(x["error"] for x in r)),
        "latence médiane (s)": f"{pctile(lat, .5) / 1000:.1f}",
        "latence p95 (s)": f"{pctile(lat, .95) / 1000:.1f}",
        "tokens (moy.)": f"{st.fmean(x['tokens'] for x in r if x['tokens'] is not None):.0f}" if lat else "n/a",
    }
    for c in CRITERIA:
        out[f"juge {c}"] = mean([judge[row["id"]][c] for row in rows if row["id"] in judge])
    return out


def table(by_version: dict[str, dict[str, str]]) -> list[str]:
    metrics = list(next(iter(by_version.values())))
    lines = ["| Métrique | " + " | ".join(f"Version {v}" for v in by_version) + " |", "|---|" + "---|" * len(by_version)]
    for m in metrics:
        lines.append(f"| {m} | " + " | ".join(by_version[v][m] for v in by_version) + " |")
    return lines


def paired(rows_a: dict[str, dict], rows_b: dict[str, dict], ids: list[str], judge_a, judge_b) -> list[str]:
    """Victoires / défaites / égalités de B contre A par demande, et test des signes exact."""
    def line(name: str, va: dict[str, float | None], vb: dict[str, float | None]) -> str:
        w = l = t = 0
        for i in ids:
            a, b = va.get(i), vb.get(i)
            if a is None or b is None:
                continue
            w, l, t = w + (b > a), l + (b < a), t + (b == a)
        return f"| {name} | {w} | {l} | {t} | {sign_test_p(w, l):.3f} |"

    lines = ["| Critère | B gagne | A gagne | égalité | p (test des signes) |", "|---|---:|---:|---:|---:|"]
    lines.append(line("statut correct", {i: float(rows_a[i]["rules"]["status_correct"]) for i in ids},
                      {i: float(rows_b[i]["rules"]["status_correct"]) for i in ids}))
    for c in CRITERIA:
        lines.append(line(f"juge : {c}", {i: judge_a[i][c] for i in ids if i in judge_a},
                          {i: judge_b[i][c] for i in ids if i in judge_b}))
    return lines


def main() -> None:
    queries = {q["id"]: q for q in load_queries()}
    catalog = pd.read_parquet(ROOT / load_config()["paths"]["processed"] / "catalog.parquet")
    cat = {r.product_id: {"price": float(r.price), "category": r.category} for r in catalog.itertuples()}

    runs = {v: {r["query_id"]: r for r in read_jsonl(RUNS_DIR / f"{v}.jsonl")} for v in ("A", "B")}
    wanted = set(stratified_subset(list(queries.values()), 50))  # même ensemble que ab_test.py
    ids = [i for i in queries if i in runs["A"] and i in runs["B"] and i in wanted]  # appariées, ordre du fichier
    if not ids:
        sys.exit("Aucune demande présente dans A et B.")
    judge: dict[str, dict[str, dict[str, Any]]] = {"A": {}, "B": {}}
    for r in read_jsonl(RUNS_DIR / "judge.jsonl"):
        judge[r["version"]][r["query_id"]] = r

    rows: dict[str, dict[str, dict[str, Any]]] = {"A": {}, "B": {}}
    for v in ("A", "B"):
        for i in ids:
            q = queries[i]
            rows[v][i] = {"id": i, "type": q["type"], "expected": q["expected_status"],
                          "rules": evaluate_rules(runs[v][i]["response"], q, cat)}

    judged = len(judge["A"]) and len([i for i in ids if i in judge["A"] and i in judge["B"]])
    md = ["# Évaluation de l'agent : version A vs version B", "",
          f"- Demandes comparées : **{len(ids)}** (sous-ensemble stratifié de 50, présentes dans A **et** B).",
          f"- Demandes notées par le juge (A et B) : **{judged or 0}**"
          + (f" (modèle `{next(iter(judge['A'].values()))['judge_model']}`)." if judge["A"] else " (juge pas encore lancé)."),
          "- Version A : recherche vectorielle sur le message brut + 1 appel LLM, sans garde-fou. "
          "Version B : extraction des contraintes + recherche hybride/rerank par outils + garde-fous.",
          "- Prix et catégories sont toujours lus dans le catalogue (jamais dans le texte du LLM).",
          "- « Budget respecté » : sur les demandes avec budget ; une réponse sans produit compte comme respectée. "
          "L'alternative signalée « hors budget » n'est pas une violation.",
          "- « Statut correct » : attendu `ok` -> `ok` ou `partial` ; `no_match` / `out_of_scope` doivent être exacts "
          "(A ne peut jamais répondre `out_of_scope`).",
          "- Latences : elles incluent les attentes dues aux limites Groq (429) et aux coupures réseau ; "
          "préférer la **médiane** à la moyenne.", "", "## Global", ""]

    md += table({v: summarize(list(rows[v].values()), judge[v]) for v in ("A", "B")})
    md += ["", "## Comparaison appariée (mêmes demandes)", ""]
    md += paired(rows["A"], rows["B"], ids, judge["A"], judge["B"])
    md += ["", "Un p < 0.05 indique un écart peu probable par hasard ; avec peu de demandes décisives, "
           "un écart réel peut rester non significatif.", "", "## Par type de demande", ""]
    by_type: dict[str, list[str]] = defaultdict(list)
    for i in ids:
        by_type[queries[i]["type"]].append(i)
    for t in sorted(by_type):
        md += [f"### {t} (n={len(by_type[t])})", ""]
        md += table({v: summarize([rows[v][i] for i in by_type[t]], judge[v]) for v in ("A", "B")}) + [""]

    if LIMITS_PATH.exists():
        md += ["## Limites du jeu de test", ""] + LIMITS_PATH.read_text(encoding="utf-8").splitlines()[2:]
    out = REPORTS / "agent_results.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
