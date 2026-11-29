"""Accord entre le juge LLM et les notes humaines (manual_check.csv + my_labels.txt) -> eval/reports/judge_agreement.md.

Lancer : python -m eval.judge_agreement
"""
from __future__ import annotations

import csv
import sys
from collections import Counter
from collections.abc import Sequence

from eval.common import REPORTS

LABELS = (0, 1, 2)


def cohen_kappa(a: Sequence[int], b: Sequence[int], weights: str | None = None) -> float:
    """Kappa de Cohen entre deux annoteurs. weights=None : accord exact ; "linear"/"quadratic" : kappa pondéré
    (un écart 0↔2 pèse plus qu'un écart 0↔1). NaN si l'accord attendu par hasard vaut déjà 1."""
    n = len(a)
    k = len(LABELS)
    obs = [[0] * k for _ in range(k)]
    for x, y in zip(a, b):
        obs[LABELS.index(x)][LABELS.index(y)] += 1
    row = [sum(r) for r in obs]
    col = [sum(obs[i][j] for i in range(k)) for j in range(k)]

    def w(i: int, j: int) -> float:  # pénalité de désaccord
        d = abs(i - j) / (k - 1)
        return 0.0 if i == j else 1.0 if weights is None else d if weights == "linear" else d * d

    observed = sum(w(i, j) * obs[i][j] for i in range(k) for j in range(k)) / n
    expected = sum(w(i, j) * row[i] * col[j] for i in range(k) for j in range(k)) / n**2
    return float("nan") if expected == 0 else 1 - observed / expected


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    rows = list(csv.DictReader(open(REPORTS / "manual_check.csv", encoding="utf-8-sig"), delimiter=";"))
    mine: dict[int, int] = {}
    for line in (REPORTS / "my_labels.txt").read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) == 2:
            mine[int(parts[0])] = int(parts[1])
    assert len(rows) == len(mine) == 30, f"{len(rows)} paires, {len(mine)} notes"
    judge = [int(r["note_juge"]) for r in rows]
    human = [mine[i] for i in range(1, 31)]
    n = len(judge)
    agree = sum(j == h for j, h in zip(judge, human))
    conf = Counter(zip(human, judge))
    md = ["# Accord juge LLM / notes humaines (30 paires)", "",
          "- Méthode : annotation humaine avec aide à la traduction.",
          f"- Accord exact : **{agree}/{n} = {100 * agree / n:.0f} %**",
          f"- Kappa de Cohen : **{cohen_kappa(human, judge):.2f}** ; pondéré linéaire : {cohen_kappa(human, judge, 'linear'):.2f} ; "
          f"pondéré quadratique : {cohen_kappa(human, judge, 'quadratic'):.2f}",
          "- Échelle 0 (non pertinent), 1 (partiel), 2 (répond au besoin). Échantillon stratifié par note du juge "
          "(≈10 paires par note) : le pourcentage d'accord n'est pas celui du jeu complet.", "",
          "## Matrice de confusion (lignes = ma note, colonnes = note du juge)", "",
          "| Moi \\ Juge | 0 | 1 | 2 | total |", "|---|---:|---:|---:|---:|"]
    for h in LABELS:
        cells = [conf[(h, j)] for j in LABELS]
        md.append(f"| **{h}** | " + " | ".join(map(str, cells)) + f" | {sum(cells)} |")
    md.append("| total | " + " | ".join(str(sum(conf[(h, j)] for h in LABELS)) for j in LABELS) + f" | {n} |")
    md += ["", "## Désaccords", "", "| # | Demande | Produit | Prix | Moi | Juge |", "|---:|---|---|---:|---:|---:|"]
    for i, (r, h, j) in enumerate(zip(rows, human, judge), 1):
        if h != j:
            md.append(f"| {i} | {r['demande'][:80]} | {r['produit'][:80]} | ${r['prix_usd']} | {h} | {j} |")
    out = REPORTS / "judge_agreement.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
