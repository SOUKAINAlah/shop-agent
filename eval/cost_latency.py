"""Étape 7 : latence, tokens et coût par version -> eval/reports/cost_latency.md.

Lit eval/runs/A.jsonl et B.jsonl (LECTURE SEULE : un run peut encore écrire dans B.jsonl ; une ligne
incomplète est ignorée). Compare sur les demandes présentes dans A ET B (même base que l'A/B test).

Les anciens runs n'enregistrent que le total de tokens, pas le détail par modèle. Pour la version B on
estime donc la part « extraction » (petit modèle) avec la moyenne mesurée dans le cache LLM disque
(.cache/llm) ; le reste est attribué au modèle de l'agent. C'est une estimation, signalée dans le rapport.

Lancer : python -m eval.cost_latency
"""
from __future__ import annotations

import json
import math
import statistics as st
from pathlib import Path
from typing import Any

from eval.common import EVAL_DIR, REPORTS
from shopagent.config import ROOT, load_config

RUNS_DIR = EVAL_DIR / "runs"
STAGES = {"A": ["search", "llm", "total"], "B": ["extraction", "agent_llm", "search", "guardrails", "total"]}
SCENARIOS = {  # (modèle de l'extraction, modèle de l'agent) pour l'estimation « 1000 requêtes »
    "Groq payant (gpt-oss-20b + gpt-oss-120b)": ("openai/gpt-oss-20b", "openai/gpt-oss-120b"),
    "Claude Haiku 5.5 (tout)": ("claude-haiku-5-5", "claude-haiku-5-5"),
    "Claude Sonnet 5.5 (tout)": ("claude-sonnet-5-5", "claude-sonnet-5-5"),
}


def read_runs(path: Path) -> dict[str, dict[str, Any]]:
    """{query_id: response} pour les demandes réussies ; ignore les lignes illisibles ou en erreur."""
    out: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue  # ligne en cours d'écriture
        if row.get("response") and not row.get("error"):
            out[row["query_id"]] = row["response"]
    return out


def percentile(values: list[float], q: float) -> float:
    """Percentile q (0-100) par interpolation linéaire ; nan si vide."""
    if not values:
        return math.nan
    xs = sorted(values)
    pos = (len(xs) - 1) * q / 100
    lo, hi = math.floor(pos), math.ceil(pos)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def had_retry_wait(meta: dict[str, Any]) -> bool:
    """Vrai si une relance après 429/5xx a gonflé la latence de cette requête."""
    return any(a.startswith("llm_retry") for a in meta.get("guardrail_actions", []))


def split_tokens(version: str, meta: dict[str, Any], extraction_mean: tuple[float, float]) -> dict[str, tuple[float, float]]:
    """Tokens (in, out) par rôle. A : tout à l'agent. B : extraction estimée, reste à l'agent."""
    total_in, total_out = meta["input_tokens"], meta["output_tokens"]
    if version == "A":
        return {"extraction": (0.0, 0.0), "agent": (total_in, total_out)}
    ex_in, ex_out = min(extraction_mean[0], total_in), min(extraction_mean[1], total_out)
    return {"extraction": (ex_in, ex_out), "agent": (total_in - ex_in, total_out - ex_out)}


def extraction_mean_from_cache(model: str, cache_dir: Path) -> tuple[float, float] | None:
    """Moyenne (in, out) des appels mis en cache pour le modèle d'extraction ; None si cache absent."""
    ins, outs = [], []
    for f in cache_dir.glob("*.json") if cache_dir.exists() else []:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if d.get("model") == model:
            ins.append(d.get("input_tokens", 0))
            outs.append(d.get("output_tokens", 0))
    return (st.fmean(ins), st.fmean(outs)) if ins else None


def cost_per_1000(mean_tokens: dict[str, tuple[float, float]], models: tuple[str, str], prices: dict) -> float:
    """Coût USD de 1000 requêtes pour un scénario (extraction_model, agent_model)."""
    total = 0.0
    for role, model in zip(("extraction", "agent"), models):
        t_in, t_out = mean_tokens[role]
        total += (t_in * prices[model]["input"] + t_out * prices[model]["output"]) / 1e6 * 1000
    return total


def fmt_s(ms: float) -> str:
    return "n/a" if ms != ms else f"{ms / 1000:.2f}"


def latency_table(version: str, metas: list[dict[str, Any]]) -> list[str]:
    lines = ["| Étape | p50 (s) | p95 (s) | moyenne (s) |", "|---|---:|---:|---:|"]
    for stage in STAGES[version]:
        vals = [m["latency_ms"][stage] for m in metas if stage in m["latency_ms"]]
        mean = st.fmean(vals) if vals else math.nan
        lines.append(f"| {stage} | {fmt_s(percentile(vals, 50))} | {fmt_s(percentile(vals, 95))} | {fmt_s(mean)} |")
    return lines


def build_report() -> str:
    cfg = load_config()
    prices = cfg["pricing"]["usd_per_million_tokens"]
    ex_model = cfg["llm"]["extraction"]["model"]
    ex_mean = extraction_mean_from_cache(ex_model, ROOT / cfg["paths"]["llm_cache"])
    a_all, b_all = read_runs(RUNS_DIR / "A.jsonl"), read_runs(RUNS_DIR / "B.jsonl")
    ids = sorted(set(a_all) & set(b_all))
    metas = {"A": [a_all[i]["metadata"] for i in ids], "B": [b_all[i]["metadata"] for i in ids]}

    out = ["# Coût et latence : version A vs version B", ""]
    out += [
        f"- Demandes comparées : **{len(ids)}** (présentes dans A **et** B, sans erreur). Source : `eval/runs/A.jsonl`, `eval/runs/B.jsonl`.",
        f"- Tarifs : `config.yaml` (relevés le {cfg['pricing']['as_of']}, sources officielles Groq et Anthropic). "
        "**Coût réel = 0 $** (offres gratuites Groq/Gemini) ; les montants ci-dessous sont le « coût équivalent payant ».",
        "- Latences : elles incluent les attentes dues aux limites gratuites de Groq (429) ; "
        "nous donnons donc aussi les chiffres **sans relance** (requêtes où aucune relance 429/5xx n'a eu lieu), "
        "plus proches de ce que verrait un compte payant.",
        "- p95 sur peu de demandes = presque le maximum : à lire avec prudence. **Préférer la médiane (p50) à la moyenne** : "
        "quelques requêtes isolées (attentes de relance de plusieurs centaines de secondes ; une recherche locale de plus de 2000 s, "
        "cause non établie) tirent les moyennes vers le haut.",
        "- Les refus « hors périmètre » de B n'ont que l'étape `extraction` (pas de `search` ni d'`agent_llm`) : "
        "chaque étape est calculée sur les requêtes qui l'ont réellement exécutée, d'où un p50 `total` pouvant être plus bas que le p50 d'une étape.",
        "- Les réponses déjà en cache disque comptent 0 ms de LLM : elles raccourcissent les latences « sans relance ».",
        "",
    ]
    if not ids:
        return "\n".join(out + ["Aucune demande commune : rien à calculer."])

    out += ["## Latence totale par version", "", "| Version | n | p50 (s) | p95 (s) | n sans relance | p50 sans relance (s) | p95 sans relance (s) |",
            "|---|---:|---:|---:|---:|---:|---:|"]
    for v in "AB":
        tot = [m["latency_ms"]["total"] for m in metas[v]]
        clean = [m["latency_ms"]["total"] for m in metas[v] if not had_retry_wait(m)]
        out.append(f"| {v} | {len(tot)} | {fmt_s(percentile(tot, 50))} | {fmt_s(percentile(tot, 95))} | {len(clean)} | "
                   f"{fmt_s(percentile(clean, 50))} | {fmt_s(percentile(clean, 95))} |")
    for v in "AB":
        out += ["", f"## Latence par étape : version {v} (toutes requêtes)", ""] + latency_table(v, metas[v])
        clean = [m for m in metas[v] if not had_retry_wait(m)]
        out += ["", f"### Version {v}, requêtes sans relance (n={len(clean)})", ""] + latency_table(v, clean)
    out += ["", "Étapes B : `extraction` = petit LLM ; `agent_llm` = LLM de l'agent (tours d'outils + réponse) ; `search` = recherche ; "
            "`guardrails` = garde-fous en code. A : `search` + `llm`.", ""]

    # --- tokens ---
    out += ["## Tokens moyens par requête", "", "| Version | tokens entrée | tokens sortie | appels LLM | appels d'outils |", "|---|---:|---:|---:|---:|"]
    mean_tokens: dict[str, dict[str, tuple[float, float]]] = {}
    for v in "AB":
        ms = metas[v]
        out.append(f"| {v} | {st.fmean(m['input_tokens'] for m in ms):.0f} | {st.fmean(m['output_tokens'] for m in ms):.0f} | "
                   f"{st.fmean(m['llm_calls'] for m in ms):.2f} | {st.fmean(m['tool_calls'] for m in ms):.2f} |")
        splits = [split_tokens(v, m, ex_mean or (0.0, 0.0)) for m in ms]
        mean_tokens[v] = {
            role: (st.fmean(s[role][0] for s in splits), st.fmean(s[role][1] for s in splits)) for role in ("extraction", "agent")
        }
    out += [""]
    if ex_mean:
        out += [f"Répartition B estimée : l'extraction (`{ex_model}`) utilise en moyenne **{ex_mean[0]:.0f} tokens entrée / {ex_mean[1]:.0f} sortie** "
                "par appel (moyenne des appels mis en cache) ; le reste va à l'agent. Les anciens runs n'ont pas le détail par modèle "
                "(les nouvelles requêtes l'ont dans `logs/requests.jsonl`).", ""]
    else:
        out += ["Cache LLM introuvable : tokens d'extraction non estimés (tout est attribué à l'agent).", ""]

    # --- coûts ---
    out += ["## Coût équivalent pour 1000 requêtes (USD)", "", "| Scénario | Version A | Version B | B / A |", "|---|---:|---:|---:|"]
    for name, models in SCENARIOS.items():
        ca, cb = (cost_per_1000(mean_tokens[v], models, prices) for v in "AB")
        out.append(f"| {name} | ${ca:.3f} | ${cb:.3f} | ×{cb / ca:.1f} |")
    out += ["", "- Version A n'a qu'un appel LLM (modèle « agent ») ; version B utilise le modèle d'extraction + le modèle « agent ».",
            "- Dans les scénarios Claude, on suppose que **tous** les appels passent par le modèle indiqué, avec les mêmes nombres de tokens. "
            "Attention : les modèles Claude récents utilisent un tokenizer produisant ~30 % de tokens en plus pour le même texte "
            "(source : page de pricing Anthropic), donc ces coûts sont probablement un peu sous-estimés.",
            "- Le tarif Haiku 5.5 retenu est celui des prompts ≤ 100 000 tokens (nos requêtes en font quelques milliers).",
            "- Hors cache de prompt et hors batch, qui réduiraient encore le coût.", ""]
    return "\n".join(out)


def main() -> None:
    REPORTS.mkdir(parents=True, exist_ok=True)
    path = REPORTS / "cost_latency.md"
    path.write_text(build_report(), encoding="utf-8")
    print(f"écrit : {path}")


if __name__ == "__main__":
    main()
