# shop-agent

## But
Agent de recommandation e-commerce sur le catalogue Amazon Reviews 2023,
catégorie Sports & Outdoors (~3000 produits). Un client décrit son besoin ;
l'agent recommande 3 produits et explique pourquoi.

## Architecture
- Un seul point d'entrée `search()` dans `src/shopagent/search/engine.py`,
  utilisé par l'agent, le serveur MCP et l'évaluation (`eval/`).
- Couche `src/shopagent/llm/` indépendante du fournisseur (groq, gemini,
  anthropic), choisi dans `config.yaml`.
- Autres modules : `data/`, `agent/`, `mcp_server/`, `observability/`,
  plus `app/` (Streamlit), `eval/` et `tests/`.

## Conventions
- Type hints partout, docstrings courtes.
- Pydantic pour les schémas.
- Logs au format JSON.
- Jamais de clé API dans le code ni dans les logs.
- Ne jamais lire ni afficher `.env` (seul `.env.example` est lisible).

## Commandes
- `pip install -e .`
- `pytest`
- `streamlit run app/streamlit_app.py`

## Règles de travail
- Avancer par petites étapes, un commit par étape.
- Expliquer les choix simplement : l'utilisatrice est débutante sur certains
  sujets et doit pouvoir les expliquer en entretien.
- Ne jamais modifier `eval/queries.jsonl` sans demander.
- Écrire les sorties de scripts dans `eval/reports/` (dans le projet), jamais dans le dossier temporaire.
