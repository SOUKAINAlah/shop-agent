"""Schémas Pydantic de l'agent."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

# Les 20 catégories du catalogue (niveau 3). Un test vérifie qu'elles collent au parquet.
Category = Literal[
    "Airsoft",
    "Archery",
    "Boating & Sailing",
    "Camping & Hiking",
    "Climbing",
    "Cycling",
    "Fishing",
    "Golf",
    "Hunting",
    "Leisure Sports & Game Room",
    "Shooting",
    "Skates, Skateboards & Scooters",
    "Sports Water Bottles",
    "Strength Training Equipment",
    "Tactical & Personal Defense",
    "Team Sports",
    "Tennis & Racquet Sports",
    "Water Sports",
    "Winter Sports",
    "Yoga",
]


class Constraints(BaseModel):
    """Ce que le client demande, sous forme structurée."""

    query_en: str = Field(description="Requête de recherche en anglais, mots-clés produit")
    min_price: float | None = Field(default=None, ge=0)
    max_price: float | None = Field(default=None, ge=0)
    category: Category | None = None
    price_preference: Literal["low", "high"] | None = None  # "low" = bon marché, "high" = haut de gamme
    must_have: list[str] = Field(default_factory=list)
    language: str = "en"  # "fr", "en" ou autre code de langue
    in_scope: bool = True  # la demande concerne-t-elle un produit de sport / outdoor ?
    notes: str = ""

    @field_validator("language")
    @classmethod
    def _normalize_language(cls, v: str) -> str:
        return v.strip().lower() or "en"

    @field_validator("must_have")
    @classmethod
    def _clean_must_have(cls, v: list[str]) -> list[str]:
        return [x.strip() for x in v if x and x.strip()]

    @model_validator(mode="after")
    def _check_consistency(self) -> "Constraints":
        if self.min_price is not None and self.max_price is not None and self.min_price > self.max_price:
            raise ValueError("min_price doit être <= max_price")
        if self.in_scope and not self.query_en.strip():
            raise ValueError("query_en ne peut pas être vide quand in_scope est vrai")
        return self


class Recommendation(BaseModel):
    """Un produit recommandé. Titre et prix sont toujours remplacés par ceux du catalogue (garde-fou 2)."""

    product_id: str
    title: str = ""
    price: float = Field(default=0.0, ge=0)
    reason: str
    matched_constraints: list[str] = Field(default_factory=list)
    out_of_budget: bool = False  # vrai pour l'alternative signalée hors budget


class LLMAnswer(BaseModel):
    """Réponse JSON attendue du LLM, avant garde-fous."""

    status: Literal["ok", "partial", "no_match"] = "ok"
    recommendations: list[Recommendation] = Field(default_factory=list)
    message: str = ""


class Metadata(BaseModel):
    """Traçabilité d'une réponse : version, latences par étape (ms), tokens, outils, garde-fous."""

    version: str  # version de l'agent : "A" ou "B"
    latency_ms: dict[str, float] = Field(default_factory=dict)
    input_tokens: int = 0
    output_tokens: int = 0
    llm_calls: int = 0
    tool_calls: int = 0
    guardrail_actions: list[str] = Field(default_factory=list)
    tokens_by_model: dict[str, dict[str, int]] = Field(default_factory=dict)  # {"modèle": {"input": n, "output": n}}
    trace_id: str = ""  # identifiant de la requête (retrouvable dans logs/requests.jsonl)


class AgentResponse(BaseModel):
    """Réponse finale de l'agent."""

    status: Literal["ok", "partial", "no_match", "out_of_scope"]
    recommendations: list[Recommendation] = Field(default_factory=list, max_length=3)
    message: str  # dans la langue du client
    applied_filters: dict[str, Any] = Field(default_factory=dict)
    relaxations: list[str] = Field(default_factory=list)  # contraintes souples relâchées (jamais le budget)
    notes: list[str] = Field(default_factory=list)  # hypothèses du code (ex. budget déduit de « pas cher »)
    metadata: Metadata
