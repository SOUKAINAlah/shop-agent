"""Télécharge (en streaming) les N premières lignes des métadonnées Sports & Outdoors."""
from __future__ import annotations

import logging
from pathlib import Path

from huggingface_hub import HfFileSystem
from tqdm import tqdm

from shopagent.config import ROOT, load_config

REPO = "datasets/McAuley-Lab/Amazon-Reviews-2023"
META_PATH = f"{REPO}/raw/meta_categories/meta_Sports_and_Outdoors.jsonl"
N_LINES = 200_000

log = logging.getLogger(__name__)


def download_meta(n_lines: int = N_LINES, out: Path | None = None) -> Path:
    """Garde les n_lines premières lignes du fichier méta, sans tout télécharger."""
    cfg = load_config()
    out = out or ROOT / cfg["paths"]["raw"] / "meta_sports_200k.jsonl"
    if out.exists():
        log.info("déjà présent, rien à faire: %s", out)
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    fs = HfFileSystem()
    with fs.open(META_PATH, "rb") as src, open(tmp, "wb") as dst:
        for i, line in enumerate(tqdm(src, total=n_lines, desc="meta")):
            if i >= n_lines:
                break
            dst.write(line)
    tmp.replace(out)  # le fichier final n'existe que si le téléchargement est complet
    return out


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(download_meta())
