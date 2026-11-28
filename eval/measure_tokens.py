"""Mesure les tokens par demande (versions A et B) sur les 8 demandes de try_agent.

Usage : python eval/measure_tokens.py before     (ou after)
Écrit eval/reports/tokens_<label>.json ; si "before" et "after" existent, écrit aussi
eval/reports/tokens_comparison.md (tokens + contrôle de la qualité des réponses).
"""
from __future__ import annotations

import json
import sys

from shopagent.agent.agent import get_engine, run_agent
from shopagent.config import ROOT

sys.path.insert(0, str(ROOT / "eval"))
from try_agent import MESSAGES  # noqa: E402

REPORTS = ROOT / "eval" / "reports"


def measure(label: str) -> None:
    get_engine().search("warm up", mode="B")
    rows = []
    for message in MESSAGES:
        for version in ("A", "B"):
            row = {"message": message, "version": version}
            try:
                r = run_agent(message, version)
                m = r.metadata
                row |= {
                    "status": r.status,
                    "products": [f"{p.product_id} | {p.title[:50]}" for p in r.recommendations],
                    "input_tokens": m.input_tokens,
                    "output_tokens": m.output_tokens,
                    "llm_calls": m.llm_calls,
                    "tool_calls": m.tool_calls,
                    "guardrail_actions": m.guardrail_actions,
                }
            except Exception as error:  # noqa: BLE001 - on veut mesurer le reste
                row["error"] = f"{type(error).__name__}: {str(error)[:150]}"
            rows.append(row)
            print(f"{version} {message[:40]:40s} {row.get('status', 'ERREUR'):12s} "
                  f"in={row.get('input_tokens', '-')} out={row.get('output_tokens', '-')}", flush=True)
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / f"tokens_{label}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    if (REPORTS / "tokens_before.json").exists() and (REPORTS / "tokens_after.json").exists():
        write_comparison()


def _load(label: str) -> list[dict]:
    return json.loads((REPORTS / f"tokens_{label}.json").read_text(encoding="utf-8"))


def write_comparison() -> None:
    before, after = _load("before"), _load("after")
    lines = ["# Tokens par demande : avant / après", "",
             "| Demande | V | Entrée avant | Entrée après | Sortie avant | Sortie après | Total avant | Total après | Δ total |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    totals = {"A": [0, 0], "B": [0, 0]}
    for b, a in zip(before, after):
        if "error" in b or "error" in a:
            lines.append(f"| {b['message'][:38]} | {b['version']} | erreur | erreur | | | | | |")
            continue
        tb, ta = b["input_tokens"] + b["output_tokens"], a["input_tokens"] + a["output_tokens"]
        totals[b["version"]][0] += tb
        totals[b["version"]][1] += ta
        lines.append(f"| {b['message'][:38]} | {b['version']} | {b['input_tokens']} | {a['input_tokens']} | "
                     f"{b['output_tokens']} | {a['output_tokens']} | {tb} | {ta} | {(ta - tb) / tb:+.0%} |")
    lines += ["", "## Totaux (8 demandes)", "", "| Version | Avant | Après | Δ |", "|---|---:|---:|---:|"]
    for v, (tb, ta) in totals.items():
        lines.append(f"| {v} | {tb} | {ta} | {(ta - tb) / tb:+.0%} |" if tb else f"| {v} | 0 | 0 | |")
    lines += ["", "## Qualité : statut et produits recommandés (avant -> après)", ""]
    for b, a in zip(before, after):
        same_status = b.get("status") == a.get("status")
        ids_b = {p.split(" | ")[0] for p in b.get("products", [])}
        ids_a = {p.split(" | ")[0] for p in a.get("products", [])}
        lines.append(f"- **{b['version']}** {b['message'][:45]} : statut {b.get('status')} -> {a.get('status')} "
                     f"({'identique' if same_status else 'DIFFÉRENT'}) ; produits communs {len(ids_b & ids_a)}/{max(len(ids_b), len(ids_a))}")
    (REPORTS / "tokens_comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    measure(sys.argv[1] if len(sys.argv) > 1 else "after")
