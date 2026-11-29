"""Étape 6 : test A/B de l'agent (B vs A) -> eval/reports/ab_test.md.

Demandes appariées = sous-ensemble stratifié (graine 42) présent dans A ET B. Option --all : toutes les paires.
Notes du juge : Wilcoxon apparié + IC bootstrap 95 % (10 000 rééchantillonnages, graine 42) + tailles d'effet.
Binaires (budget, catégorie, statut, ...) : McNemar exact + bootstrap. Analyse d'erreurs avec exemples.

Lancer : python -m eval.ab_test [--subset 50 | --all]
"""
from __future__ import annotations

import argparse
import json
import statistics as st
import sys
from collections import defaultdict
from typing import Any

import pandas as pd

from eval.common import EVAL_DIR, REPORTS, load_queries, stratified_subset
from eval.judge import CRITERIA
from eval.metrics_rules import evaluate_rules
from eval.stats_ab import FAILURE_CATEGORIES, classify_failures, paired_binary, paired_scores
from shopagent.config import ROOT, load_config

RUNS_DIR = EVAL_DIR / "runs"
SMALL_N = 10


def read_jsonl(path) -> list[dict[str, Any]]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()] if path.exists() else []


def f(x: float, nd: int = 2) -> str:
    return "n/a" if x != x else f"{x:.{nd}f}"


def ci(c: tuple[float, float], nd: int = 2) -> str:
    return f"[{f(c[0], nd)} ; {f(c[1], nd)}]"


def pval(p: float) -> str:
    return "<0.001" if p < 0.001 else f"{p:.3f}"


def overall(j: dict[str, Any]) -> float | None:
    """Score global d'une réponse : moyenne des critères applicables (non null)."""
    vals = [j[c] for c in CRITERIA if j.get(c) is not None]
    return st.fmean(vals) if vals else None


def score_rows(ids: list[str], judge_a, judge_b) -> list[str]:
    lines = ["| Critère | n | A | B | Δ (B−A) | IC 95 % | p Wilcoxon | d_z | r (rangs) |", "|---|---:|---:|---:|---:|---|---:|---:|---:|"]
    series = {c: (lambda j, c=c: j.get(c)) for c in CRITERIA}
    series["score global (moyenne des critères)"] = overall
    for name, get in series.items():
        a, b = [], []
        for i in ids:
            if i in judge_a and i in judge_b:
                x, y = get(judge_a[i]), get(judge_b[i])
                if x is not None and y is not None:
                    a.append(x)
                    b.append(y)
        if not a:
            lines.append(f"| {name} | 0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a |")
            continue
        s = paired_scores(a, b)
        lines.append(f"| {name} | {s['n']} | {f(s['mean_a'])} | {f(s['mean_b'])} | {s['diff']:+.2f} | {ci(s['ci'])} | "
                     f"{pval(s['p_wilcoxon'])} | {f(s['dz'])} | {f(s['r_rb'])} |")
    return lines


def binary_rows(ids: list[str], rules_a, rules_b) -> list[str]:
    defs = {
        "statut correct": (lambda r: r["status_correct"], lambda q: True),
        "budget respecté": (lambda r: r["budget_respected"], lambda q: True),
        "catégorie : toutes les reco dans la catégorie attendue":
            (lambda r: None if r["category_share"] is None else r["category_share"] == 1.0, lambda q: True),
        "pas d'hallucination": (lambda r: not r["hallucination"], lambda q: True),
        "pas de reco à tort (impossible / hors sujet)":
            (lambda r: not r["recs_when_none_expected"], lambda q: q["expected_status"] != "ok"),
    }
    lines = ["| Métrique | n | A | B | Δ (B−A) | IC 95 % | seulement B | seulement A | p McNemar |", "|---|---:|---:|---:|---:|---|---:|---:|---:|"]
    for name, (get, keep) in defs.items():
        a, b = [], []
        for i in ids:
            if not keep(QUERIES[i]):
                continue
            x, y = get(rules_a[i]), get(rules_b[i])
            if x is None or y is None:
                continue
            a.append(bool(x))
            b.append(bool(y))
        if not a:
            lines.append(f"| {name} | 0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a |")
            continue
        s = paired_binary(a, b)
        lines.append(f"| {name} | {s['n']} | {100 * s['rate_a']:.0f}% | {100 * s['rate_b']:.0f}% | "
                     f"{100 * s['diff']:+.0f} pts | [{100 * s['ci'][0]:+.0f} ; {100 * s['ci'][1]:+.0f}] | "
                     f"{s['only_b']} | {s['only_a']} | {pval(s['p'])} |")
    return lines


def type_rows(ids: list[str], rules_a, rules_b, judge_a, judge_b) -> list[str]:
    lines = ["| Type | n | Juge A | Juge B | Δ [IC 95 %] | p Wilcoxon | Statut A | Statut B | p McNemar | |",
             "|---|---:|---:|---:|---|---:|---:|---:|---:|---|"]
    by_type: dict[str, list[str]] = defaultdict(list)
    for i in ids:
        by_type[QUERIES[i]["type"]].append(i)
    for t in sorted(by_type):
        group = by_type[t]
        pairs = [(overall(judge_a[i]), overall(judge_b[i])) for i in group if i in judge_a and i in judge_b]
        pairs = [(x, y) for x, y in pairs if x is not None and y is not None]
        sa = [bool(rules_a[i]["status_correct"]) for i in group]
        sb = [bool(rules_b[i]["status_correct"]) for i in group]
        bin_ = paired_binary(sa, sb)
        warn = f"⚠ n<{SMALL_N} : indicatif" if len(group) < SMALL_N else ""
        if pairs:
            s = paired_scores([x for x, _ in pairs], [y for _, y in pairs])
            judge_cells = f"{f(s['mean_a'])} | {f(s['mean_b'])} | {s['diff']:+.2f} {ci(s['ci'])} | {pval(s['p_wilcoxon'])}"
        else:
            judge_cells = "n/a | n/a | n/a | n/a"
        lines.append(f"| {t} | {len(group)} | {judge_cells} | {100 * bin_['rate_a']:.0f}% | {100 * bin_['rate_b']:.0f}% | "
                     f"{pval(bin_['p'])} | {warn} |")
    return lines


def describe(cat: str, q: dict[str, Any], resp: dict[str, Any] | None, rules: dict[str, Any], j: dict[str, Any] | None,
             catalog: pd.DataFrame) -> str:
    """Une phrase pour illustrer un échec."""
    text = q["query"][:110]
    if resp is None:
        return f"« {text} » : l'agent a planté."
    recs = resp["recommendations"]
    prices = ", ".join(f"${catalog.at[r['product_id'], 'price']:.2f}" for r in recs if r["product_id"] in catalog.index)
    budget = f"budget {q.get('min_price') or ''}–{q.get('max_price') or ''}".replace("–", "-")
    detail = {
        "hors budget": f"prix recommandés {prices} pour {budget}",
        "mauvaise catégorie": f"catégorie attendue {q.get('expected_category')}, reco : "
                              + ", ".join(sorted({catalog.at[r['product_id'], 'category'] for r in recs if r['product_id'] in catalog.index})),
        "mauvais statut": f"statut {resp['status']} au lieu de {q['expected_status']}",
        "reco à tort (impossible / hors sujet)": f"{len(recs)} produit(s) recommandé(s) alors que rien ne convenait",
    }.get(cat, "")
    if not detail and j:
        detail = f"juge : {j.get('justification', '')[:140]}"
    if not detail:
        detail = f"statut {resp['status']} : {resp['message'][:120]}"
    return f"« {text} » ({q['type']}) : {detail}"


def error_analysis(ids, resp, rules, judge, catalog) -> list[str]:
    cats: dict[str, dict[str, list[str]]] = {v: defaultdict(list) for v in ("A", "B")}
    for v in ("A", "B"):
        for i in ids:
            for c in classify_failures(rules[v][i], judge[v].get(i), QUERIES[i]["expected_status"]):
                cats[v][c].append(i)
    n = len(ids)
    n_ok = sum(1 for i in ids if QUERIES[i]["expected_status"] == "ok")
    lines = [f"Une réponse peut cumuler plusieurs catégories. Dénominateur : {n} demandes (dont {n_ok} « possibles »). "
             "« faux refus » et « faux no_match » ne concernent que les demandes possibles ; la version A ne peut pas "
             "répondre `out_of_scope`, donc ses refus de demandes hors sujet comptent comme « mauvais statut ».", "",
             "| Catégorie d'échec | A | B |", "|---|---:|---:|"]
    for c in FAILURE_CATEGORIES:
        lines.append(f"| {c} | {len(cats['A'][c])} | {len(cats['B'][c])} |")
    lines += ["", "### Exemples (jusqu'à 2 par catégorie et par version)", ""]
    for c in FAILURE_CATEGORIES:
        shown = []
        for v in ("A", "B"):
            for i in sorted(cats[v][c])[:2]:
                shown.append(f"- **{v}** `{i}` — " + describe(c, QUERIES[i], resp[v][i]["response"], rules[v][i], judge[v].get(i), catalog))
        if shown:
            lines += [f"**{c}**", ""] + shown + [""]
    return lines


QUERIES: dict[str, dict[str, Any]] = {}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--subset", type=int, default=50)
    ap.add_argument("--all", action="store_true", help="toutes les paires A/B, pas seulement le sous-ensemble")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    qlist = load_queries()
    QUERIES.update({q["id"]: q for q in qlist})
    catalog = pd.read_parquet(ROOT / load_config()["paths"]["processed"] / "catalog.parquet").set_index("product_id", drop=False)
    cat = {pid: {"price": float(r.price), "category": r.category} for pid, r in catalog.iterrows()}
    resp = {v: {r["query_id"]: r for r in read_jsonl(RUNS_DIR / f"{v}.jsonl")} for v in ("A", "B")}
    wanted = None if args.all else set(stratified_subset(qlist, args.subset))
    ids = [i for i in QUERIES if i in resp["A"] and i in resp["B"] and (wanted is None or i in wanted)]
    judge: dict[str, dict[str, dict[str, Any]]] = {"A": {}, "B": {}}
    for r in read_jsonl(RUNS_DIR / "judge.jsonl"):
        judge[r["version"]][r["query_id"]] = r
    rules = {v: {i: evaluate_rules(resp[v][i]["response"], QUERIES[i], cat) for i in ids} for v in ("A", "B")}
    n_judged = sum(1 for i in ids if i in judge["A"] and i in judge["B"])
    missing = sorted(set(wanted or ()) - set(ids))
    model = next(iter(judge["A"].values()))["judge_model"] if judge["A"] else "n/a"

    md = ["# Test A/B : version B contre version A", "",
          f"- **{len(ids)} demandes appariées** ({'toutes les paires' if wanted is None else f'sous-ensemble stratifié de {args.subset}, graine 42'}) ;"
          f" {n_judged} notées par le juge `{model}` pour A et B."
          + (f" Demandes du sous-ensemble pas encore faites en B : {', '.join(missing)}." if missing else ""),
          "- Différences toujours **B − A** (positif = B meilleur). Notes du juge sur 5. "
          "Wilcoxon apparié pour les notes ; McNemar exact pour les résultats binaires ; "
          "IC 95 % par bootstrap (10 000 rééchantillonnages des demandes, graine 42).",
          "- Tailles d'effet : d_z = moyenne des différences / écart-type des différences (≈0.2 petit, 0.5 moyen, 0.8 grand) ; "
          "r = corrélation des rangs appariés (−1 à 1). Binaires : différence en points de pourcentage et nombre de demandes "
          "réussies par une seule version.",
          "- 5 critères testés sans correction de comparaisons multiples : un p isolé proche de 0.05 est fragile.",
          "", "## 1. Notes du juge", ""]
    md += score_rows(ids, judge["A"], judge["B"])
    md += ["", "## 2. Métriques binaires appariées", ""] + binary_rows(ids, rules["A"], rules["B"])
    md += ["", "## 3. Par type de demande", "",
           f"Chaque type a peu de demandes (⚠ quand n < {SMALL_N}) : lire comme des tendances, pas comme des preuves.", ""]
    md += type_rows(ids, rules["A"], rules["B"], judge["A"], judge["B"])
    md += ["", "## 4. Analyse d'erreurs", ""] + error_analysis(ids, resp, rules, judge, catalog)
    md += ["## 5. Limites", "",
           f"- **B évaluée sur {len(ids)} demandes** (quota journalier Groq de 200 k tokens par modèle) : "
           "intervalles larges, par type ils sont très larges ; l'extension à 100 demandes est faite par reprise du run.",
           "- **Juge LLM unique** (`" + model + "`, modèle léger) : même famille pour toutes les notes, biais possible (indulgence, "
           "préférence pour des textes longs) ; il voit la note de référence « un produit existe / aucun ne convient », ce qui "
           "oriente l'honnêteté ; seul un échantillon de 30 paires de la pertinence (étape 5a) sera comparé à des notes humaines.",
           "- **Pool de pertinence** : les notes de l'étape 5a portent sur l'union des top-10 de 4 configurations de recherche ; "
           "ici le juge ne note que les produits effectivement recommandés, avec leur fiche, sans pool de référence : un excellent "
           "produit non recommandé n'est jamais détecté (pas de rappel pour l'agent).",
           "- **Non-déterminisme de l'extracteur** : même à température 0, l'extraction varie d'un appel à l'autre "
           "(`simple_en_002` refusée comme hors sujet 4 fois sur 5 en test). Les faux refus de B sont donc en partie du hasard "
           "d'un tirage ; un second run donnerait des chiffres un peu différents. Résultats de B conservés tels quels (mesure honnête).",
           "- **Critères du juge qui se recouvrent** : il baisse parfois « faithfulness » ou « honesty » simplement parce que le "
           "produit est le mauvais ou que l'agent a dit no_match à tort ; les catégories « produit non pertinent » et "
           "« explication infidèle » ne sont donc pas indépendantes et le second compte est gonflé (voir les justifications).",
           "- **« Mauvaise catégorie »** compare à la catégorie du produit source, une mesure grossière : une reco en "
           "« Shooting » pour une demande dont la source est en « Hunting » peut être tout à fait valable.",
           "- **Latences** non analysées ici : elles incluent les attentes dues aux limites de débit.",
           "- Les limites du jeu de test (détails inventés, demandes « brand » favorables à BM25, effectifs par type) "
           "restent valables : voir `test_set_limits.md`.", ""]
    out = REPORTS / "ab_test.md"
    out.write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
