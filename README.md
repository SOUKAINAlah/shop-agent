# shop-agent

Agent de recommandation e-commerce (Python 3.12).

## Démarrage

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env   # puis renseigner les clés API
```

La configuration se trouve dans `config.yaml`.

## Serveur MCP (Claude Desktop)

Le serveur expose le catalogue (~3000 produits Sports & Outdoors) à tout client MCP, en stdio.

**Outils**
- `search_products(query, max_price?, min_price?, category?, k=5)` : recherche hybride (vecteurs + BM25 + reranking).
  Le catalogue est en **anglais** et les prix en **USD**.
- `get_product_details(product_id)` : fiche complète d'un produit.

**Ressource** : `catalog://categories` (les 20 catégories, nombre de produits et prix médian de chacune).

**Prérequis** : `pip install -e .`, le catalogue (`python -m shopagent.data.prepare`) et l'index
(`python -m shopagent.search.build_index`) construits une fois. Le serveur est lancé en mode hors ligne
(les modèles doivent être dans le cache local, ce qui est le cas après `build_index`).

**Brancher Claude Desktop** : ajouter ce bloc dans `%APPDATA%\Claude\claude_desktop_config.json`
(fusionner avec `mcpServers` s'il existe déjà), puis redémarrer Claude Desktop. Le bloc est aussi dans
`eval/reports/claude_desktop_config_block.json`.

```json
{
  "mcpServers": {
    "shopagent": {
      "command": "C:\Users\HP\projects\shop-agent\.venv\Scripts\python.exe",
      "args": ["-m", "shopagent.mcp_server.server"]
    }
  }
}
```

**Tester sans Claude Desktop** : `pytest tests/test_mcp_server.py` démarre le vrai serveur et l'interroge.
Le démarrage prend ~20 s (chargement des modèles) ; ensuite chaque recherche prend ~1,3 s.
Les logs (JSON) sont sur stderr ; stdout est réservé au protocole MCP.
