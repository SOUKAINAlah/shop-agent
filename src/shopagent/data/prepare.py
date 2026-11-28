"""Nettoyage du catalogue brut et échantillonnage équilibré par catégorie.

Les petites fonctions (parse_price, clean_text, ...) sont pures : mêmes entrées,
mêmes sorties, aucun accès fichier. Seul `run()` lit et écrit sur le disque.
"""
from __future__ import annotations

import html
import json
import math
import re
from pathlib import Path
from typing import Any

import pandas as pd

from shopagent.config import ROOT, load_config

PRICE_MIN, PRICE_MAX = 1.0, 1000.0
MIN_RATINGS = 20
MAIN_CATEGORY = "Sports & Outdoors"
PER_CATEGORY = 150
N_CATEGORIES = 20
SEED = 42
EXCLUDED_CATEGORIES = frozenset({"Accessories", "Other Sports"})  # fourre-tout peu parlants
MAX_FEATURES = 8
DESC_MAX = 1000

_TAG_RE = re.compile(r"</?[a-zA-Z][^>]*>")  # vraies balises seulement ("<0.4W" est conservé)
_SPACE_RE = re.compile(r"\s+")


def parse_price(value: Any, lo: float = PRICE_MIN, hi: float = PRICE_MAX) -> float | None:
    """Convertit un prix (nombre ou texte type '$12.50') ; None si absent ou hors [lo, hi]."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        cleaned = value.replace("$", "").replace(",", "").strip()
        try:
            value = float(cleaned)
        except ValueError:
            return None
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(price) or not lo <= price <= hi:
        return None
    return price


def clean_text(text: Any) -> str:
    """Retire les balises HTML, décode les entités (&amp;) et normalise les espaces."""
    if not isinstance(text, str):
        return ""
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    return _SPACE_RE.sub(" ", text).strip()


def is_promo_label(label: str) -> bool:
    """Vrai pour une étiquette promotionnelle ('|', 'Deal', 'Amazon.com')."""
    return "|" in label or "Deal" in label or "Amazon.com" in label


def clean_categories(categories: Any) -> list[str]:
    """Nettoie la liste de catégories : espaces normalisés, étiquettes promo et vides retirées."""
    if not isinstance(categories, list):
        return []
    cleaned = (clean_text(c) for c in categories)
    return [c for c in cleaned if c and not is_promo_label(c)]


def pick_category(path: list[str]) -> str | None:
    """Niveau 3 du chemin (index 2), sinon niveau 2 ; None si le chemin est trop court."""
    if len(path) >= 3:
        return path[2]
    if len(path) == 2:
        return path[1]
    return None


def clean_features(features: Any, limit: int = MAX_FEATURES) -> list[str]:
    """Liste de features nettoyées, sans vides, au plus `limit`."""
    if not isinstance(features, list):
        return []
    cleaned = (clean_text(f) for f in features)
    return [f for f in cleaned if f][:limit]


def clean_description(description: Any, limit: int = DESC_MAX) -> str:
    """Description (liste de paragraphes) nettoyée, jointe puis tronquée à `limit` caractères."""
    if isinstance(description, list):
        description = " ".join(str(d) for d in description)
    return clean_text(description)[:limit]


def first_image_url(images: Any) -> str | None:
    """URL 'large' de la première image qui en a une."""
    if isinstance(images, list):
        for img in images:
            if isinstance(img, dict) and img.get("large"):
                return img["large"]
    return None


def build_search_text(title: str, category_path: str, features: list[str], description: str) -> str:
    """Texte pour la recherche : titre + chemin + 5 premières features + 300 car. de description."""
    parts = [title, category_path, " ".join(features[:5]), description[:300]]
    return ". ".join(p for p in parts if p)


def normalize(rec: dict[str, Any]) -> dict[str, Any]:
    """Transforme un produit brut en ligne propre (champs dérivés inclus)."""
    path = clean_categories(rec.get("categories"))
    features = clean_features(rec.get("features"))
    description = clean_description(rec.get("description"))
    title = clean_text(rec.get("title"))
    path_str = " > ".join(path)
    return {
        "product_id": rec.get("parent_asin"),
        "title": title,
        "price": parse_price(rec.get("price")),
        "average_rating": rec.get("average_rating"),
        "rating_number": rec.get("rating_number") or 0,
        "store": clean_text(rec.get("store")) or None,
        "category": pick_category(path),
        "category_path": path_str,
        "features": features,
        "description": description,
        "image_url": first_image_url(rec.get("images")),
        "search_text": build_search_text(title, path_str, features, description),
        # champs de travail, retirés avant l'écriture
        "_main_category": rec.get("main_category"),
        "_raw_categories": rec.get("categories") or [],
    }


def _is_fan_shop(row: dict[str, Any]) -> bool:
    return any("Fan Shop" in str(c) for c in row["_raw_categories"])


def apply_filters(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[tuple[str, int]]]:
    """Applique les filtres dans l'ordre ; renvoie les lignes et l'entonnoir (étape, restants)."""
    funnel = [("Produits bruts", len(rows))]

    def step(name: str, keep) -> None:
        nonlocal rows
        rows = [r for r in rows if keep(r)]
        funnel.append((name, len(rows)))

    step(f"Prix valide entre {PRICE_MIN:g} et {PRICE_MAX:g}", lambda r: r["price"] is not None)
    step(f"rating_number >= {MIN_RATINGS}", lambda r: r["rating_number"] >= MIN_RATINGS)
    step(f'main_category == "{MAIN_CATEGORY}"', lambda r: r["_main_category"] == MAIN_CATEGORY)
    step('Sans "Fan Shop" dans les catégories', lambda r: not _is_fan_shop(r))
    step("Titre non vide", lambda r: bool(r["title"]))
    step("Features ou description non vide", lambda r: bool(r["features"] or r["description"]))
    step("product_id présent", lambda r: bool(r["product_id"]))

    # Doublons : on garde le produit le plus commenté, puis on dédoublonne
    rows.sort(key=lambda r: -r["rating_number"])
    seen: set[str] = set()
    rows = [r for r in rows if not (r["product_id"] in seen or seen.add(r["product_id"]))]
    funnel.append(("Dédoublonnage parent_asin", len(rows)))
    seen = set()
    rows = [r for r in rows if not (r["title"].lower() in seen or seen.add(r["title"].lower()))]
    funnel.append(("Dédoublonnage titre identique", len(rows)))

    step("Catégorie exploitable (niveau 2 ou 3)", lambda r: r["category"] is not None)
    return rows, funnel


def sample_balanced(
    df: pd.DataFrame,
    per_category: int = PER_CATEGORY,
    n_categories: int = N_CATEGORIES,
    seed: int = SEED,
    excluded: frozenset[str] = EXCLUDED_CATEGORIES,
) -> pd.DataFrame:
    """Prend les `n_categories` plus grosses catégories (>= per_category produits), `per_category` chacune.

    Les catégories de `excluded` sont ignorées : on passe aux suivantes.
    """
    counts = df.loc[~df["category"].isin(excluded), "category"].value_counts()
    eligible = counts[counts >= per_category].sort_index().sort_values(ascending=False, kind="stable")
    chosen = list(eligible.index[:n_categories])
    parts = [
        g.sample(n=min(per_category, len(g)), random_state=seed)
        for _, g in df[df["category"].isin(chosen)].groupby("category")
    ]
    return pd.concat(parts).sort_values(["category", "product_id"]).reset_index(drop=True)


def build_report(funnel: list[tuple[str, int]], pool: pd.DataFrame, catalog: pd.DataFrame) -> str:
    """Rapport Markdown : entonnoir, répartition par catégorie, stats prix et notes."""
    lines = ["# Rapport du catalogue", "", "## Entonnoir de nettoyage", "",
             "| Étape | Produits restants |", "|---|---:|"]
    lines += [f"| {name} | {n:,} |" for name, n in funnel]
    lines += [f"| **Échantillon équilibré final** | **{len(catalog):,}** |", ""]
    lines += [f"Catégories (niveau 3) distinctes avant échantillonnage : {pool['category'].nunique():,}", "",
              "## Répartition par catégorie (échantillon)", "",
              "| Catégorie | Échantillon | Disponibles avant échantillonnage |", "|---|---:|---:|"]
    avail = pool["category"].value_counts()
    for cat, n in catalog["category"].value_counts().items():
        lines.append(f"| {cat} | {n} | {avail[cat]:,} |")
    q = [0, 0.05, 0.25, 0.5, 0.75, 0.95, 1]
    for title, col in [("Prix ($)", "price"), ("Note moyenne", "average_rating"),
                       ("Nombre d'avis (rating_number)", "rating_number")]:
        lines += ["", f"## {title}", "", "| min | 5% | 25% | médiane | 75% | 95% | max | moyenne |",
                  "|---:|---:|---:|---:|---:|---:|---:|---:|"]
        vals = catalog[col].quantile(q).round(2).tolist() + [round(catalog[col].mean(), 2)]
        lines.append("| " + " | ".join(f"{v:g}" for v in vals) + " |")
    lines += ["", "## Complétude (échantillon)", "",
              f"- image_url présente : {catalog['image_url'].notna().mean():.1%}",
              f"- description non vide : {(catalog['description'] != '').mean():.1%}",
              f"- features non vides : {catalog['features'].map(len).gt(0).mean():.1%}",
              f"- store présent : {catalog['store'].notna().mean():.1%}", ""]
    return "\n".join(lines)


def run(raw_path: Path | None = None) -> pd.DataFrame:
    """Pipeline complet : lecture du brut, nettoyage, échantillon, écriture parquet + rapport."""
    cfg = load_config()
    raw_path = raw_path or ROOT / cfg["paths"]["raw"] / "meta_sports_200k.jsonl"
    out_dir = ROOT / cfg["paths"]["processed"]
    out_dir.mkdir(parents=True, exist_ok=True)

    with open(raw_path, encoding="utf-8") as f:
        rows = [normalize(json.loads(line)) for line in f]
    rows, funnel = apply_filters(rows)
    pool = pd.DataFrame(rows)
    catalog = sample_balanced(pool).drop(columns=["_main_category", "_raw_categories"])

    catalog.to_parquet(out_dir / "catalog.parquet", index=False)
    (out_dir / "catalog_report.md").write_text(build_report(funnel, pool, catalog), encoding="utf-8")
    return catalog


if __name__ == "__main__":
    print(f"{len(run())} produits écrits")
