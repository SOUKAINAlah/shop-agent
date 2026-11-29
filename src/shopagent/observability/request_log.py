"""Journal JSON des requêtes : une ligne par appel à run_agent dans logs/requests.jsonl.

On n'écrit jamais de clé API : seuls la demande, des statistiques et des messages d'erreur
(nettoyés de tout ce qui ressemble à une clé) sont enregistrés.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from shopagent.config import ROOT
from shopagent.observability.pricing import cost_usd

if TYPE_CHECKING:
    from shopagent.agent.schemas import AgentResponse

log = logging.getLogger(__name__)
LOG_PATH = ROOT / "logs" / "requests.jsonl"
_SECRET = re.compile(r"(gsk_|sk-|AIza|Bearer\s+)[A-Za-z0-9_\-\.]{6,}")


def scrub(text: str) -> str:
    """Masque tout ce qui ressemble à une clé API."""
    return _SECRET.sub(r"\1***", text)


def build_record(
    trace_id: str,
    version: str,
    message: str,
    response: "AgentResponse | None",
    total_ms: float,
    error: BaseException | None,
) -> dict[str, Any]:
    """Construit la ligne de log (dict sérialisable en JSON)."""
    record: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "trace_id": trace_id,
        "version": version,
        "message": scrub(message[:200]),
        "status": "error" if response is None else response.status,
        "latency_ms": {"total": total_ms},
        "tokens_by_model": {},
        "input_tokens": 0,
        "output_tokens": 0,
        "cost_usd_actual": 0.0,  # offres gratuites
        "cost_usd_equivalent": 0.0,
        "tool_calls": 0,
        "guardrails": [],
        "errors": [],
    }
    if response is not None:
        m = response.metadata
        cost, unknown = cost_usd(m.tokens_by_model)
        record.update(
            latency_ms=m.latency_ms or {"total": total_ms},
            tokens_by_model=m.tokens_by_model,
            input_tokens=m.input_tokens,
            output_tokens=m.output_tokens,
            cost_usd_equivalent=cost,
            tool_calls=m.tool_calls,
            guardrails=m.guardrail_actions,
        )
        if unknown:
            record["errors"].append(f"no price for model(s): {', '.join(unknown)}")
    if error is not None:
        record["errors"].append(scrub(f"{type(error).__name__}: {error}")[:500])
    return record


def write_request_log(
    trace_id: str,
    version: str,
    message: str,
    response: "AgentResponse | None",
    total_ms: float,
    error: BaseException | None,
    path: Path | None = None,
) -> None:
    """Ajoute une ligne au journal ; ne fait jamais échouer la requête si l'écriture échoue."""
    target = path or LOG_PATH
    try:
        record = build_record(trace_id, version, message, response, total_ms, error)
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception as write_error:  # noqa: BLE001
        log.warning(json.dumps({"event": "request_log_failed", "error": scrub(str(write_error))}))
