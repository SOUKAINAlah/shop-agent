"""Schémas Pydantic de l'agent."""
from __future__ import annotations

from typing import Literal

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
