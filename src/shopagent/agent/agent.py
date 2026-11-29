"""Agent de recommandation : version A (baseline simple) et version B (complète)."""
from __future__ import annotations

import json
import logging
import re
import time
import uuid
from typing import Literal

from pydantic import ValidationError

from shopagent.agent import prompts
from shopagent.agent.constraints import extract_with_usage, resolve_price_preference
from shopagent.agent.guardrails import (
    apply_guardrails,
    out_of_scope_response,
    pick_cheapest_alternative,
)
from shopagent.agent.schemas import AgentResponse, Constraints, LLMAnswer, Metadata, Recommendation
from shopagent.agent.tools import DEFAULT_K, TOOLS, ToolExecutor, compact_product, to_json
from shopagent.llm.base import LLMClient, LLMResponse
from shopagent.llm.factory import get_llm
from shopagent.observability.request_log import write_request_log
from shopagent.search.engine import SearchEngine
from shopagent.search.filters import SearchFilters

log = logging.getLogger(__name__)

Version = Literal["A", "B"]
MAX_TURNS = 5  # tours de boucle outils ; le dernier tour n'a plus d'outils : le modèle doit répondre
MAX_MESSAGE_CHARS = 1000
_engine: SearchEngine | None = None


def get_engine() -> SearchEngine:
    """Un seul SearchEngine pour tout le processus (chargement des modèles coûteux)."""
    global _engine
    if _engine is None:
        _engine = SearchEngine()
    return _engine


def parse_answer(text: str) -> LLMAnswer:
    """Extrait l'objet JSON de la réponse (même entouré de ```), puis valide avec Pydantic."""
    cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object found")
    return LLMAnswer.model_validate(json.loads(cleaned[start : end + 1]))


class _Usage:
    """Cumule tokens, nombre d'appels, latence LLM, et la trace des relances et des replis."""

    def __init__(self) -> None:
        self.input_tokens = self.output_tokens = self.calls = 0
        self.llm_ms = 0.0
        self.by_model: dict[str, dict[str, int]] = {}
        self.actions: list[str] = []  # copiée dans metadata.guardrail_actions

    def add(self, responses: list[LLMResponse] | LLMResponse) -> None:
        for r in responses if isinstance(responses, list) else [responses]:
            self.input_tokens += r.input_tokens
            self.output_tokens += r.output_tokens
            self.calls += 1
            self.llm_ms += r.latency_ms
            tokens = self.by_model.setdefault(r.model or "unknown", {"input": 0, "output": 0})
            tokens["input"] += r.input_tokens
            tokens["output"] += r.output_tokens
            if r.retries:
                self.actions.append(f"llm_retry: call {self.calls} needed {r.retries} retry(ies) after 429/5xx")


def run_agent(
    message: str,
    version: Version = "B",
    *,
    engine: SearchEngine | None = None,
    agent_llm: LLMClient | None = None,
    extraction_llm: LLMClient | None = None,
) -> AgentResponse:
    """Répond à une demande client. Version A = baseline, version B = extraction + outils + garde-fous."""
    if version not in ("A", "B"):
        raise ValueError(f"version inconnue: {version!r} (attendu 'A' ou 'B')")
    message = message.strip()[:MAX_MESSAGE_CHARS]
    trace_id = uuid.uuid4().hex[:12]
    t0 = time.perf_counter()
    try:
        engine = engine or get_engine()
        agent_llm = agent_llm or get_llm("agent")
        if version == "A":
            response = _run_a(message, engine, agent_llm)
        else:
            response = _run_b(message, engine, agent_llm, extraction_llm or get_llm("extraction"))
    except Exception as error:
        write_request_log(trace_id, version, message, None, _ms(t0), error)  # trace l'échec, puis on le relance
        raise
    response.metadata.trace_id = trace_id
    write_request_log(trace_id, version, message, response, _ms(t0), None)
    return response


# --- Version A : message brut -> recherche vectorielle -> 1 appel LLM, aucun garde-fou ----------
def _run_a(message: str, engine: SearchEngine, llm: LLMClient) -> AgentResponse:
    t0 = time.perf_counter()
    usage = _Usage()
    results, timings = engine.search_with_timings(message, None, mode="A", k=DEFAULT_K)
    products = [p for r in results if (p := engine.get_product(r.product_id))]
    messages = [
        {"role": "system", "content": prompts.BASELINE_SYSTEM.format()},
        {
            "role": "user",
            "content": prompts.BASELINE_USER.format(
                message=message, products=to_json([compact_product(p) for p in products])
            ),
        },
    ]
    response = llm.chat(messages, json_mode=True, temperature=0)
    usage.add(response)
    try:
        answer = parse_answer(response.text)
        status, recs, text = answer.status, answer.recommendations[:3], answer.message
    except (ValueError, ValidationError):
        status, recs, text = "no_match", [], "Invalid answer from the model."
    metadata = Metadata(
        version="A",
        latency_ms={"search": timings["total"], "llm": usage.llm_ms, "total": _ms(t0)},
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        llm_calls=usage.calls,
        guardrail_actions=usage.actions,
        tokens_by_model=usage.by_model,
    )
    return AgentResponse(status=status, recommendations=recs, message=text, metadata=metadata)


# --- Version B : extraction -> boucle d'outils -> JSON validé -> garde-fous ----------------------
def _run_b(message: str, engine: SearchEngine, llm: LLMClient, extraction_llm: LLMClient) -> AgentResponse:
    t0 = time.perf_counter()
    usage = _Usage()
    latency: dict[str, float] = {}

    t = time.perf_counter()
    constraints, extraction_responses = extract_with_usage(message, extraction_llm)
    usage.add(extraction_responses)
    latency["extraction"] = _ms(t)

    def finish(response: AgentResponse, **extra: float) -> AgentResponse:
        response.metadata.latency_ms.update(extra)
        response.metadata.latency_ms["total"] = _ms(t0)
        return response

    meta = Metadata(version="B", llm_calls=usage.calls, input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens, latency_ms=latency, tokens_by_model=usage.by_model)
    if not constraints.in_scope:  # garde-fou 3 : refus poli, aucune recherche
        meta.guardrail_actions += [*usage.actions, "out_of_scope: refused without search"]
        return finish(out_of_scope_response(constraints.language, meta))

    constraints, price_note = resolve_price_preference(constraints, engine.df)  # décision (a)
    executor = ToolExecutor(engine, constraints, mode="B")
    answer = _tool_loop(message, constraints, price_note, executor, llm, usage)

    t = time.perf_counter()
    outcome = apply_guardrails(
        answer, executor.seen, constraints, lambda: _find_alternative(engine, constraints, executor)
    )
    latency.update(guardrails=_ms(t), agent_llm=round(usage.llm_ms - sum(r.latency_ms for r in extraction_responses), 1),
                   search=round(executor.search_ms, 1))

    category_dropped = any("category" in r for r in executor.relaxations)
    applied = {
        k: v
        for k, v in {
            "min_price": constraints.min_price,
            "max_price": constraints.max_price,
            "category": None if category_dropped else constraints.category,
        }.items()
        if v is not None
    }
    metadata = Metadata(
        version="B",
        latency_ms=latency,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        llm_calls=usage.calls,
        tool_calls=executor.n_calls,
        guardrail_actions=[*outcome.actions, *usage.actions],
        tokens_by_model=usage.by_model,
    )
    response = AgentResponse(
        status=outcome.status,
        recommendations=outcome.recommendations,
        message=outcome.message,
        applied_filters=applied,
        relaxations=executor.relaxations,
        notes=[price_note] if price_note else [],
        metadata=metadata,
    )
    return finish(response)


def _tool_loop(
    message: str,
    constraints: Constraints,
    price_note: str | None,
    executor: ToolExecutor,
    llm: LLMClient,
    usage: _Usage,
) -> LLMAnswer:
    """Boucle d'appels d'outils (max 5 tours), puis réponse finale JSON validée (1 nouvelle tentative)."""
    user = prompts.AGENT_USER.format(
        message=message,
        constraints=to_json(compact_constraints(constraints)),
        budget_note=("\nBudget note: " + price_note) if price_note else "",
    )
    messages: list[dict] = [
        {"role": "system", "content": prompts.AGENT_SYSTEM.format(language=constraints.language)},
        {"role": "user", "content": user},
    ]
    text = ""
    for turn in range(MAX_TURNS):
        last = turn == MAX_TURNS - 1
        response, forced_final = _chat_turn(llm, messages, None if last else TOOLS, usage, turn)
        if response is None:  # le fournisseur a tout rejeté : les garde-fous produiront un no_match honnête
            break
        usage.add(response)
        if last or forced_final or not response.tool_calls:  # dernier tour : on ignore les outils, il faut répondre
            text = response.text
            break
        messages.append(
            {
                "role": "assistant",
                "content": response.text or None,
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.name, "arguments": json.dumps(tc.arguments, ensure_ascii=False)},
                    }
                    for tc in response.tool_calls
                ],
            }
        )
        for tc in response.tool_calls:
            messages.append(
                {"role": "tool", "tool_call_id": tc.id, "content": executor.execute(tc.name, tc.arguments)}
            )

    try:
        return parse_answer(text)
    except (ValueError, ValidationError) as error:
        messages += [
            {"role": "assistant", "content": text or "(empty)"},
            {"role": "user", "content": prompts.AGENT_RETRY.format(error=str(error)[:800])},
        ]
        try:
            retry = llm.chat(messages, json_mode=True, temperature=0)
        except Exception as provider_error:
            if not _is_400(provider_error):
                raise
            usage.actions.append("provider_400: answer retry rejected, giving up with no_match")
            return LLMAnswer(status="no_match")
        usage.add(retry)
        try:
            return parse_answer(retry.text)
        except (ValueError, ValidationError):
            log.warning(json.dumps({"event": "agent_invalid_answer"}))
            return LLMAnswer(status="no_match")  # les garde-fous produiront un no_match honnête


def _is_400(error: Exception) -> bool:
    return getattr(error, "status_code", None) == 400


def _chat_turn(
    llm: LLMClient, messages: list[dict], tools: list[dict] | None, usage: _Usage, turn: int
) -> tuple[LLMResponse | None, bool]:
    """Un tour de conversation, robuste au quirk de Groq/gpt-oss (erreur 400 sur un appel d'outil mal formé,
    p. ex. un outil « json » inexistant). Chaque étape est tracée dans usage.actions :
    1) l'appel normal ; 2) si 400 : redemander la réponse finale sans outils (JSON) ; 3) idem en texte libre ;
    4) abandonner (None). On ne relance pas l'appel identique : à température 0 il échoue pareil (constaté).
    Renvoie (réponse, réponse_finale_forcée).
    """
    try:
        return llm.chat(messages, tools=tools, temperature=0), False
    except Exception as error:
        if not _is_400(error):
            raise
        log.warning(json.dumps({"event": "tool_call_rejected_by_provider", "turn": turn}))
        usage.actions.append(f"provider_400: tool call rejected (turn {turn + 1})")
    usage.actions.append(f"fallback: final answer requested without tools (turn {turn + 1})")
    for json_mode in (True, False):
        try:
            return llm.chat(messages, json_mode=json_mode, temperature=0), True
        except Exception as error:
            if not _is_400(error):
                raise
            usage.actions.append(f"provider_400: fallback rejected (json_mode={json_mode})")
    return None, True


def compact_constraints(c: Constraints) -> dict:
    """Contraintes sans les champs vides ni in_scope (toujours vrai ici) : moins de tokens pour le LLM."""
    data = c.model_dump(exclude_none=True)
    data.pop("in_scope", None)
    return {k: v for k, v in data.items() if v not in ([], "")}


def _find_alternative(engine: SearchEngine, c: Constraints, executor: ToolExecutor) -> Recommendation | None:
    """Alternative hors budget : produit le moins cher parmi les 10 plus pertinents SANS le budget, qui respecte must_have.

    Elle est toujours signalée « hors budget » ; ce n'est pas un relâchement de la recherche.
    """
    query = c.query_en
    for category in ([c.category] if c.category else []) + [None]:  # d'abord avec la catégorie, puis sans
        results, timings = engine.search_with_timings(query, SearchFilters(category=category), mode="B", k=10)
        executor.search_ms += timings.get("total", 0.0)
        products = [p for r in results if (p := engine.get_product(r.product_id))]
        alternative = pick_cheapest_alternative(products, c.min_price, c.max_price, c.language, c.must_have)
        if alternative:
            return alternative
    return None


def _ms(since: float) -> float:
    return round((time.perf_counter() - since) * 1000, 1)
