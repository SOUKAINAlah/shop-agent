"""Encode le catalogue et construit l'index ChromaDB (à lancer une seule fois)."""
from __future__ import annotations

import argparse
import time

import pandas as pd

from shopagent.config import ROOT, load_config
from shopagent.search.embeddings import Embedder
from shopagent.search.vector_store import VectorStore


def build_index(force: bool = False) -> int:
    """Indexe catalog.parquet ; ne fait rien si l'index est déjà complet (sauf force=True)."""
    cfg = load_config()
    df = pd.read_parquet(ROOT / cfg["paths"]["processed"] / "catalog.parquet")
    store = VectorStore(ROOT / cfg["paths"]["index"] / "chroma", cfg["search"]["collection"])
    if not force and store.count() == len(df):
        print(f"Index déjà à jour ({len(df)} produits). Utiliser --force pour reconstruire.")
        return len(df)
    t0 = time.perf_counter()
    embeddings = Embedder(cfg["search"]["embedding_model"]).encode_passages(df["search_text"].tolist())
    store.build(df, embeddings)
    print(f"{store.count()} produits indexés en {time.perf_counter() - t0:.0f} s")
    return store.count()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="reconstruire même si l'index existe")
    build_index(parser.parse_args().force)
