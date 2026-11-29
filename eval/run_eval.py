"""Fait tourner l'agent (version A puis B) sur les 100 demandes -> eval/runs/A.jsonl, B.jsonl.

- Reprise : les demandes déjà présentes dans le fichier sont sautées (jamais celles en échec réseau).
- Erreurs réseau et 429 : retentées avec backoff (Retry-After respecté), jamais sautées. Si le quota
  JOURNALIER est épuisé (ou une panne dépasse 1 h), le script s'arrête proprement (code 3 ou 4) :
  il suffit de le relancer plus tard.
- Un échec qui n'est pas réseau (ex. extraction invalide deux fois) est enregistré (champ `error`)
  et compté comme tel dans les métriques.
- Pas de cache LLM : les latences et tokens mesurés sont réels.
- Progression : eval/reports/run_eval.txt

Lancer : python -m eval.run_eval [--versions A B] [--limit N]
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from eval.common import EVAL_DIR, REPORTS, QuotaExhausted, load_queries, patiently, stratified_subset
from shopagent.agent.agent import get_engine, run_agent
from shopagent.llm.base import is_retryable
from shopagent.llm.factory import get_llm

RUNS_DIR = EVAL_DIR / "runs"
PROGRESS = REPORTS / "run_eval.txt"
MAX_WAIT = 3600.0  # panne réseau / 429 par minute : on attend jusqu'à 1 h avant de s'arrêter


def log(msg: str) -> None:
    line = f"{time.strftime('%H:%M:%S')} {msg}"
    print(line, flush=True)
    REPORTS.mkdir(parents=True, exist_ok=True)
    with open(PROGRESS, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--versions", nargs="+", default=["A", "B"], choices=["A", "B"])
    ap.add_argument("--limit", type=int, default=None, help="n'exécute que N demandes par version (test)")
    ap.add_argument("--types", nargs="+", default=None, help="ne traite que ces types de demande")
    ap.add_argument("--subset", type=int, default=None,
                    help="traite d'abord un sous-ensemble stratifié de N demandes (graine 42), puis les autres")
    args = ap.parse_args()

    queries = load_queries()
    RUNS_DIR.mkdir(exist_ok=True)
    engine = get_engine()
    engine.search("warm up", mode="B")
    agent_llm = get_llm("agent", use_cache=False)
    extraction_llm = get_llm("extraction", use_cache=False)

    for version in args.versions:
        path = RUNS_DIR / f"{version}.jsonl"
        done = set()
        if path.exists():
            done = {json.loads(l)["query_id"] for l in path.read_text(encoding="utf-8").splitlines() if l.strip()}
        todo = [q for q in queries if q["id"] not in done]
        if args.types:
            todo = [q for q in todo if q["type"] in args.types]
        if args.subset:  # le sous-ensemble d'abord (mêmes demandes pour A et B), le reste ensuite
            first = set(stratified_subset(queries, args.subset))
            todo.sort(key=lambda q: q["id"] not in first)  # tri stable : ordre du fichier conservé dans chaque groupe
        todo = todo[: args.limit]
        log(f"== version {version} : {len(queries)} demandes, {len(done)} déjà faites, {len(todo)} à faire")
        for i, q in enumerate(todo, 1):
            try:
                resp = patiently(
                    lambda: run_agent(q["query"], version, engine=engine, agent_llm=agent_llm,
                                      extraction_llm=extraction_llm),
                    f"{version}/{q['id']}", max_wait=MAX_WAIT, retry_429=True)
                rec = {"query_id": q["id"], "version": version, "error": None, "response": resp.model_dump(mode="json")}
                info = f"{resp.status}, {len(resp.recommendations)} reco, {resp.metadata.input_tokens + resp.metadata.output_tokens} tokens"
            except QuotaExhausted as e:
                log(f"ARRÊT : {e}. {len(done) + i - 1} demandes faites pour {version}. Relancer plus tard (reprise).")
                sys.exit(3)
            except Exception as e:  # noqa: BLE001
                if is_retryable(e):  # panne trop longue : on s'arrête, la demande n'est PAS sautée
                    log(f"ARRÊT : {type(e).__name__} persistante sur {q['id']}. Relancer (reprise).")
                    sys.exit(4)
                rec = {"query_id": q["id"], "version": version, "error": f"{type(e).__name__}: {str(e)[:300]}",
                       "response": None}
                info = f"ERREUR enregistrée: {rec['error'][:120]}"
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            log(f"[{version} {i}/{len(todo)}] {q['id']}: {info}")
    log("TERMINÉ")


if __name__ == "__main__":
    main()
