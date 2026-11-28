"""Exploration des données brutes (aucun nettoyage)."""
from __future__ import annotations

import json
from collections import Counter

import pandas as pd

from shopagent.config import ROOT, load_config


def main() -> None:
    cfg = load_config()
    path = ROOT / cfg["paths"]["raw"] / "meta_sports_200k.jsonl"
    rows = [json.loads(line) for line in open(path, encoding="utf-8")]
    df = pd.DataFrame(rows)
    n = len(df)
    print(f"Produits: {n}\nChamps: {list(df.columns)}\n")
    ex = {k: (str(v)[:150]) for k, v in rows[0].items()}
    print("Exemple:", json.dumps(ex, indent=2, ensure_ascii=False), "\n")

    price = pd.to_numeric(df["price"], errors="coerce")
    checks = {
        "prix valide (>0)": price.notna() & (price > 0),
        "catégories non vides": df["categories"].map(lambda c: bool(c)),
        "description": df["description"].map(lambda c: bool(c)),
        "features": df["features"].map(lambda c: bool(c)),
    }
    for name, mask in checks.items():
        print(f"{name:25s} {mask.mean():6.1%}")

    q = [0, .01, .05, .25, .5, .75, .95, .99, 1]
    print("\nPrix (valides):\n", price[price > 0].quantile(q).round(2).to_string())
    print("\nrating_number:\n", df["rating_number"].quantile(q).to_string())
    print("\naverage_rating (manquants):", f"{df['average_rating'].isna().mean():.1%}")

    sub = Counter(c[1] for c in df["categories"] if len(c) > 1)
    print("\nTop 20 sous-catégories (niveau 2):")
    for name, k in sub.most_common(20):
        print(f"  {k:7d}  {name}")
    print("\nProduits avec categories de profondeur >=2:", f"{sum(sub.values())/n:.1%}")
    print("Top main_category:\n", df["main_category"].value_counts().head(8).to_string())


if __name__ == "__main__":
    main()
