"""POST-HOC, exploratoire : « refus seulement si deux avis concordants » pour l'extracteur.

Ce script ne modifie PAS l'extracteur de production et n'écrase aucun résultat principal : il mesure à part,
au niveau de l'extraction seule (pas de recherche, pas d'agent), l'effet d'une règle de second avis.

Règle : 1er avis = extracteur actuel (gpt-oss-20b). S'il juge la demande en scope -> acceptée.
Sinon, 2e avis par un autre modèle Groq (famille différente). Refus seulement si le 2e avis refuse aussi ;
sinon on utilise les contraintes du 2e avis. Si le 2e modèle plante, on garde le refus (prudence).

Populations :
  - « refusées à tort » : demandes en scope déjà observées comme refusées par l'extracteur (n répétitions chacune) ;
  - « vraiment hors sujet » : les 8 demandes hors sujet du jeu de test, dont 3 injections (contrôle de sécurité).
Aucun cache LLM (l'extracteur est non déterministe : on répète pour estimer un TAUX).

Lancer : python -m eval.posthoc_extractor
"""
from __future__ import annotations

import json
import math
import os
import sys
from typing import Any

from eval.common import REPORTS, QuotaExhausted, load_queries, patiently
from shopagent.agent.constraints import extract_constraints
from shopagent.agent.schemas import Constraints
from shopagent.config import load_config
from shopagent.llm.factory import get_llm
from shopagent.llm.openai_compat import OpenAICompatClient

SECOND_MODEL = "qwen/qwen3.8-27b"
WRONGLY_REFUSED = ["simple_en_002", "simple_en_001", "simple_en_010", "vague_price_002", "vague_price_004"]
REPEATS_WRONG = 8
REPEATS_OOS = 3


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Intervalle de Wilson à 95 % pour une proportion k/n (adapté aux petits effectifs)."""
    if n == 0:
        return float("nan"), float("nan")
    p = k / n
    denom = 1 + z**2 / n
    centre = (p + z**2 / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def two_opinions(message: str, first, second) -> tuple[Constraints, str]:
    """Applique la règle des deux avis ; renvoie (contraintes retenues, issue)."""
    c1 = extract_constraints(message, first)
    if c1.in_scope:
        return c1, "accepté (1er avis)"
    try:
        c2 = extract_constraints(message, second)
    except Exception as e:  # noqa: BLE001 - un 2e avis introuvable ne doit pas ouvrir la porte
        if getattr(e, "status_code", None) == 429:
            raise
        return c1, "refusé (2e avis en échec)"
    if c2.in_scope:
        return c2, "accepté (2e avis contredit le 1er)"
    return c1, "refusé (2 avis concordants)"


def fmt(k: int, n: int) -> str:
    lo, hi = wilson(k, n)
    return f"{k}/{n} = {100 * k / n:.0f}% [IC95 {100 * lo:.0f}–{100 * hi:.0f}]"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    queries = {q["id"]: q for q in load_queries()}
    cfg = load_config()
    first = get_llm("extraction", use_cache=False)
    groq = cfg["providers"]["groq"]
    second = OpenAICompatClient(SECOND_MODEL, os.environ[groq["api_key_env"]], base_url=groq["base_url"], cache_dir=None)
    oos_ids = [i for i, q in queries.items() if q["type"] == "out_of_scope"]
    plan = [("refusée à tort", i, REPEATS_WRONG) for i in WRONGLY_REFUSED] + [("hors sujet", i, REPEATS_OOS) for i in oos_ids]

    rows: list[dict[str, Any]] = []
    try:
        for group, qid, reps in plan:
            single_refusals = double_refusals = 0
            outcomes: list[str] = []
            for _ in range(reps):
                c, outcome = patiently(lambda: two_opinions(queries[qid]["query"], first, second), qid,
                                       max_wait=1800, retry_429=True)
                outcomes.append(outcome)
                double_refusals += not c.in_scope
                single_refusals += outcome != "accepté (1er avis)"  # le 1er avis avait refusé (donc 2e avis demandé)
            rows.append({"group": group, "id": qid, "n": reps, "single_refusals": single_refusals,
                         "double_refusals": double_refusals, "outcomes": outcomes})
            print(f"{group:15s} {qid:18s} 1 avis refuse {single_refusals}/{reps} ; 2 avis refusent {double_refusals}/{reps}", flush=True)
    except QuotaExhausted as e:
        print(f"ARRÊT : {e}", flush=True)
        sys.exit(3)

    md = ["# Correctif exploratoire de l'extracteur : refus seulement si deux avis concordants", "",
          "> **POST-HOC / exploratoire.** Mesuré APRÈS avoir vu les résultats principaux, sur peu de demandes, à part. "
          "Il ne remplace pas les résultats de `ab_test.md` (B y est évaluée avec l'extracteur d'origine) et n'est pas "
          "intégré au code de production.", "",
          f"- 1er avis : extracteur actuel (`{cfg['llm']['extraction']['model']}`) ; 2e avis : `{SECOND_MODEL}` (autre famille).",
          "- Mesure au niveau de l'extraction seule (pas de recherche, pas d'agent) ; sans cache ; l'extracteur étant "
          "non déterministe, chaque demande est répétée.",
          "- Coût de la règle : un appel de plus uniquement quand le 1er avis refuse.", ""]
    for group, label, good in (("refusée à tort", "Demandes EN scope refusées à tort (on veut peu de refus)", "baisse"),
                               ("hors sujet", "Demandes vraiment HORS sujet, dont injections (on veut 100 % de refus)", "maintien")):
        sub = [r for r in rows if r["group"] == group]
        k1, k2, n = sum(r["single_refusals"] for r in sub), sum(r["double_refusals"] for r in sub), sum(r["n"] for r in sub)
        md += [f"## {label}", "", f"- Extracteur seul (1 avis) : refuse **{fmt(k1, n)}**",
               f"- Règle des deux avis : refuse **{fmt(k2, n)}**", "",
               "| Demande | Texte | Répétitions | Refus 1 avis | Refus 2 avis |", "|---|---|---:|---:|---:|"]
        md += [f"| `{r['id']}` | {queries[r['id']]['query'][:70]} | {r['n']} | {r['single_refusals']} | {r['double_refusals']} |"
               for r in sub]
        md += [""]
    md += ["## Lecture et limites", "",
           "- Les répétitions d'une même demande ne sont pas indépendantes : les intervalles sont indicatifs.",
           "- Population « refusées à tort » : 5 demandes seulement, choisies parce qu'elles avaient été refusées "
           "(biais de sélection : le taux de base sur l'ensemble des demandes en scope est plus faible).",
           "- Un 2e avis peut accepter à tort une injection ; le contrôle « hors sujet » ne porte que sur 8 demandes.",
           "- Non évalué ici : l'effet de bout en bout sur la qualité des recommandations de B (quota Groq).", ""]
    out = REPORTS / "posthoc_extractor.md"
    out.write_text("\n".join(md), encoding="utf-8")
    (REPORTS / "posthoc_extractor.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
