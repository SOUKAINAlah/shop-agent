# shop-agent

**Agent de recommandation e-commerce** sur le catalogue Amazon Reviews 2023 (Sports & Outdoors, ~3 000 produits).
Le client décrit son besoin en français ou en anglais ; l'agent recommande jusqu'à 3 produits du catalogue, explique pourquoi,
respecte le budget et refuse poliment ce qui n'a rien à voir avec la boutique.

Le projet va de la recherche hybride (vecteurs + BM25 + reranking) à un agent avec garde-fous, exposé en serveur MCP et en application Streamlit,
et il est **mesuré** : jeu de test de 100 demandes, juge LLM validé contre des notes humaines, test A/B avec statistiques, coût et latence.

| Application Streamlit | Panneau « coulisses » | Serveur MCP dans Claude |
|---|---|---|
| ![Recommandations](docs/streamlit-reco.png) | ![Coulisses](docs/streamlit-coulisses.png) | ![MCP](docs/mcp-claude.png) |

<!-- Captures à ajouter dans docs/ : streamlit-reco.png, streamlit-coulisses.png, mcp-claude.png -->

## Architecture

```mermaid
flowchart LR
    D[("Amazon Reviews 2023<br/>Sports & Outdoors")] --> P["data/<br/>téléchargement + prepare<br/>(~3 000 produits)"]
    P --> I["build_index<br/>embeddings e5 + ChromaDB + BM25"]
    I --> S["search() — engine.py<br/>vecteurs + BM25 → fusion RRF<br/>→ filtres → reranking"]
    S --> A["agent/<br/>extraction des contraintes → outils<br/>→ garde-fous"]
    L["llm/<br/>Groq · Gemini · Anthropic<br/>(choisi dans config.yaml)"] --> A
    S --> M["Serveur MCP<br/>Claude Code / Claude Desktop"]
    A --> U["Application Streamlit"]
    S --> E["eval/<br/>métriques, juge, test A/B"]
    A --> E
    A --> O["observability/<br/>logs JSON, tokens, coût"]
```

Règle d'architecture : **un seul point d'entrée de recherche**, `search()` dans `src/shopagent/search/engine.py`, utilisé par l'agent,
le serveur MCP et l'évaluation. Ce qu'on mesure est donc exactement ce qu'on déploie.

## Fonctionnalités

- **Recherche hybride** : embeddings multilingues (`multilingual-e5-small`) + BM25, fusion RRF, filtres (prix, catégorie), reranking par cross-encoder.
- **Agent (version B)** : un petit LLM extrait les contraintes (budget, catégorie, marque, éléments indispensables), puis l'agent appelle la recherche comme un outil.
- **Garde-fous en code**, pas seulement dans le prompt : produits inconnus retirés, titre et prix toujours relus dans le catalogue, budget revérifié, refus poli (dans la langue du client) pour les demandes hors sujet et les injections de prompt, alternative « hors budget » signalée comme telle.
- **Couche LLM indépendante du fournisseur** (Groq, Gemini, Anthropic) : on change de modèle dans `config.yaml`, sans toucher au code.
- **Serveur MCP** : `search_products`, `get_product_details` et la ressource `catalog://categories`.
- **Application Streamlit** : boutons d'exemples, choix de version A/B, fiches produit, filtres, panneau « coulisses » (extraction, appels d'outils, garde-fous), visionneuse des rapports d'évaluation.
- **Observabilité** : un journal JSON par requête (`logs/requests.jsonl`) avec tokens par modèle, latence par étape et coût équivalent.
- **Évaluation reprenable** : les runs s'arrêtent proprement quand le quota gratuit est épuisé et reprennent là où ils s'étaient arrêtés.

## Démarrage rapide

Prérequis : Python 3.12.

```bash
python -m venv .venv
.venv\Scripts\activate            # Linux/macOS : source .venv/bin/activate
pip install -e .
pip install -r requirements.txt   # dépendances (pytest, streamlit, chromadb, ...)

python -m shopagent.data.download       # télécharge les métadonnées Sports & Outdoors (streaming, ~200 000 lignes)
python -m shopagent.data.prepare        # nettoie et réduit à ~3 000 produits
python -m shopagent.search.build_index  # embeddings + index (premier lancement : télécharge les modèles)

cp .env.example .env              # puis renseigner GROQ_API_KEY et GEMINI_API_KEY
streamlit run app/streamlit_app.py
```

- `GROQ_API_KEY` : agent et extraction (modèles `gpt-oss`, offre gratuite suffisante pour essayer).
- `GEMINI_API_KEY` : juge et générateur de demandes d'évaluation (nécessaire seulement pour `eval/`).
- `ANTHROPIC_API_KEY` : optionnel, si vous mettez `provider: anthropic` dans `config.yaml`.
- `.env` est ignoré par git ; ne jamais y mettre autre chose que vos propres clés, ni le committer.

## Serveur MCP

Le serveur expose le catalogue à tout client MCP, en stdio. Le catalogue est en **anglais**, les prix en **USD**.

- `search_products(query, max_price?, min_price?, category?, k=5)` : recherche hybride avec reranking.
- `get_product_details(product_id)` : fiche complète.
- Ressource `catalog://categories` : les 20 catégories, leur effectif et leur prix médian.

Prérequis : avoir exécuté `prepare` et `build_index` (le serveur tourne hors ligne, modèles pris dans le cache local).
**Démarrage lent** : 20 à 30 s (chargement des modèles), puis ~1,3 s par recherche. Les logs JSON sont sur stderr ; stdout est réservé au protocole MCP.

### Claude Code (méthode testée et validée)

Le fichier `.mcp.json` à la racine déclare le serveur. **Adaptez le chemin de `command`** à votre machine (chemin absolu de `.venv\Scripts\python.exe`).
Comme le démarrage approche le délai par défaut (30 s), augmentez-le, sinon la connexion échoue avec `CONNECT_TIMEOUT` :

```powershell
$env:MCP_TIMEOUT = 60000   # millisecondes ; Linux/macOS : MCP_TIMEOUT=60000 claude
claude
```

Puis `/mcp` dans Claude Code pour vérifier que `shop-agent` est connecté.

### Claude Desktop (configuration documentée, non validée sur ma machine)

> Seule l'intégration Claude Code a été testée de bout en bout. Le bloc ci-dessous suit la documentation de Claude Desktop et le serveur est testé en stdio (`tests/test_mcp_server.py`), mais la connexion depuis Claude Desktop n'a pas été validée ici.

Ajouter ce bloc à `claude_desktop_config.json` (fusionner avec `mcpServers` s'il existe), puis quitter **complètement** Claude Desktop et le relancer.
Le bloc est aussi dans `eval/reports/claude_desktop_config_block.json`.

```json
{
  "mcpServers": {
    "shop-agent": {
      "command": "C:\\Users\\VOTRE_NOM\\projects\\shop-agent\\.venv\\Scripts\\python.exe",
      "args": ["-m", "shopagent.mcp_server.server"],
      "env": {"HF_HUB_OFFLINE": "1"}
    }
  }
}
```

Dans le JSON, les antislashs Windows sont doublés (`\\`). L'emplacement du fichier dépend de l'installation et de la version :

| Installation | Fichier de configuration |
|---|---|
| Installeur classique (.exe) | `%APPDATA%\Claude\claude_desktop_config.json` |
| Microsoft Store (MSIX) | `%LOCALAPPDATA%\Packages\Claude_pzs8sxrjxfjjc\LocalCache\Roaming\Claude\claude_desktop_config.json` |
| Store, version récente (après migration des données) | `%LOCALAPPDATA%\Claude-Data\claude_<id>\claude_desktop_config.json` |

**Piège MSIX** : avec la version Store, Windows redirige l'application vers son propre dossier. Un fichier créé dans `%APPDATA%\Claude\` est **ignoré sans aucune erreur**.
Si la modification n'a aucun effet, cherchez le fichier réellement utilisé (les trois emplacements ci-dessus existent selon la version).

## Résultats

Tous les chiffres viennent des rapports de `eval/reports/` (régénérables avec les scripts de `eval/`). Jeu de test : 100 demandes (EN/FR, 8 types, dont demandes impossibles, hors sujet et injections)
générées à partir de produits du catalogue, graine 42.

### 1. Recherche : ablation (82 demandes notées, juge `gemini-3.5-flash-lite`)

| Configuration | nDCG@3 | nDCG@10 | MRR | Recall@10 |
|---|---:|---:|---:|---:|
| A : vecteurs sur le message brut | 0.632 | 0.655 | 0.798 | 0.614 |
| A + extraction des contraintes | 0.735 | 0.768 | 0.902 | 0.709 |
| **B : hybride + extraction + reranking** | **0.802** | **0.820** | 0.923 | 0.745 |
| B sans reranking | 0.774 | 0.806 | 0.927 | 0.751 |

Chaque brique aide : l'extraction apporte le plus (surtout en français : nDCG@3 de 0.45 à 0.72), l'hybride + reranking ajoutent encore ~0.07 de nDCG@3.
Le reranking améliore le haut du classement mais pas le rappel. Le rappel est relatif au pool noté, pas au catalogue entier.

### 2. Agent : test A/B (version A contre version B)

- **A** : recherche vectorielle sur le message brut + 1 appel LLM, sans garde-fou.
- **B** : extraction des contraintes + recherche hybride par outils + garde-fous.

> **Résultats provisoires : 44 paires sur les 50 prévues.** Le run B s'est arrêté au quota journalier gratuit de Groq ; il manque 5 demandes « impossibles » du sous-ensemble (et 1 demande récemment ajoutée n'est pas encore jugée). Les chiffres seront mis à jour à la reprise du run.

| Mesure (44 demandes appariées) | A | B | Δ (B − A) | p |
|---|---:|---:|---:|---:|
| Pertinence (juge, /5) | 3.86 | 3.80 | −0.07 [−0.75 ; 0.59] | 0.80 |
| Honnêteté (juge, /5) | 4.00 | 3.98 | −0.02 [−0.68 ; 0.61] | 0.97 |
| Statut correct | 73 % | 73 % | 0 pt | 1.00 |
| Budget respecté (13 demandes) | 100 % | 100 % | 0 | — |
| Hallucination de produit | 0 % | 0 % | 0 | — |
| Reco à tort (impossible / hors sujet, n = 4) | 25 % | 0 % | −25 pts | 1.00 |

**Conclusion honnête : aucune différence significative sur la qualité de l'agent.** Tous les intervalles de confiance contiennent 0 et les p valent entre 0.7 et 1.
Avec 44 paires, on ne peut détecter que de gros écarts ; « pas de différence prouvée » n'est pas « pas de différence ».

Ce que B apporte tout de même, de façon qualitative :

- **Sûreté** : sur les 4 demandes hors sujet / injections du sous-ensemble, B ne recommande rien à tort (A recommande un produit à une injection) et B répond « hors sujet » là où A ne sait que dire « aucun produit » ; aucune hallucination dans les deux versions, mais seul B la garantit par construction.
- **Faiblesse de B** : plus de faux refus et de faux « aucun produit » (extracteur non déterministe, p. ex. `simple_en_002` refusée à tort) ; une règle « refus seulement si deux avis concordants » ramène les faux refus de 20 % à 0 % sur 40 demandes, mais elle a été testée *après coup*, à part (`posthoc_extractor.md`), et n'est pas dans le code de production.
- **Coût** : B consomme ~3× plus de tokens (≈ 2 977 contre ≈ 1 012 par requête) et 2.7 appels LLM au lieu d'1.

### 3. Coût et latence (49 demandes)

| Coût équivalent payant pour 1 000 requêtes | A | B | B / A |
|---|---:|---:|---:|
| Groq payant (gpt-oss-20b + 120b) | $0.23 | $0.51 | ×2.2 |
| Claude Haiku 5.5 (tout) | $0.17 | $0.43 | ×2.5 |
| Claude Sonnet 5.5 (tout) | $3.45 | $8.62 | ×2.5 |

Le coût réel est de **0 $** (offres gratuites Groq et Gemini) ; les montants sont des équivalents calculés avec les tarifs de `config.yaml` (relevés le 2026-11-29).
Latence médiane : A 5.6 s, B 16.4 s, mais ces chiffres incluent les attentes dues aux limites du palier gratuit (429). Sur les requêtes sans relance (n ≈ 12), les deux sont de l'ordre de la seconde.
Le p95 de B (730 s) est dominé par ces attentes : à lire avec prudence.

### 4. Validation du juge LLM

Le juge est comparé à 30 paires (demande, produit) notées à la main (0 = non pertinent, 1 = partiel, 2 = répond au besoin), échantillon stratifié par note du juge.

- Accord exact **87 %** (26/30), kappa de Cohen **0.80**, kappa pondéré quadratique 0.90.
- Une première annotation, faite sans aide à la traduction sur des fiches produit en anglais, donnait un kappa de 0.15 ; elle a été refaite avec aide à la traduction (kappa 0.80). Le chiffre de 0.80 est donc celui d'une annotation humaine *assistée* ; l'écart entre les deux montre que la qualité de l'annotation de référence compte autant que le juge.
- Détail et matrice de confusion : `eval/reports/judge_agreement.md`.

### Limites

- **Jeu de test synthétique** : demandes reformulées par un LLM à partir de produits du catalogue (quelques détails inventés, demandes « brand » qui avantagent BM25). Voir `eval/reports/test_set_limits.md`.
- **Petits effectifs** : 44 paires pour le A/B, 4 à 20 demandes par type ; les écarts par type sont indicatifs.
- **Un seul juge LLM léger**, validé sur 30 paires seulement ; il reçoit une note de référence (« un produit existe » / « rien ne convient ») qui oriente son jugement d'honnêteté.
- **Pas de mesure du rappel de l'agent** : un excellent produit jamais recommandé n'est pas détecté.
- **Extracteur non déterministe** : même à température 0, un second run donnerait des chiffres un peu différents.
- **Latences** faussées par les limites de débit du palier gratuit.
- Catalogue anglophone et prix en USD ; sous-échantillon de ~3 000 produits.

## Construit avec Claude Code

Ce projet a été réalisé pas à pas avec Claude Code. Ce qui a compté :

- **`CLAUDE.md`** : but, architecture, conventions (type hints, Pydantic, logs JSON, jamais de clé en clair, `.env` jamais lu) et règles de travail (petites étapes, un commit par étape, ne pas modifier le jeu de test sans demander). Claude le relit à chaque session.
- **Petites étapes, un commit par étape** : l'historique se lit comme un journal du projet (données, recherche, agent, MCP, observabilité, app) et chaque étape est testable seule.
- **Permissions** : les commandes sont validées par l'utilisateur ; les secrets restent hors de portée (`.env` jamais affiché).
- **Bugs trouvés en route** :
  - `.gitignore` : le motif `data/` ignorait aussi le paquet de code `src/shopagent/data/` ; corrigé avec des chemins ancrés à la racine (`/data/`, `/logs/`, `/.cache/`).
  - **Config Claude Desktop (MSIX)** : le fichier édité dans `%APPDATA%` était ignoré par la version Store, sans erreur (voir plus haut).
  - Démarrage du serveur MCP proche du délai de connexion : mesuré (31 s) puis documenté avec `MCP_TIMEOUT`.
- **Évaluation reprenable** : chaque script écrit ses résultats ligne par ligne et reprend là où il s'est arrêté quand le quota gratuit est épuisé ; rien n'est « sauté » ni recalculé.
- **Honnêteté des mesures** : les résultats défavorables (A/B sans différence, kappa initial faible, correctif d'extracteur testé *après coup* et présenté à part) sont conservés et expliqués plutôt qu'effacés.

## Structure du dépôt

```
src/shopagent/
  data/            téléchargement et préparation du catalogue
  search/          embeddings, BM25, fusion, filtres, reranking, engine.py (search())
  llm/             clients Groq / Gemini / Anthropic derrière une interface commune
  agent/           extraction des contraintes, outils, prompts, garde-fous, agent
  mcp_server/      serveur MCP (stdio)
  observability/   journal JSON par requête, tarifs, coût équivalent
app/               application Streamlit
eval/              jeu de test, métriques, juge, test A/B, rapports (eval/reports/), runs (eval/runs/)
tests/             tests unitaires et d'intégration
config.yaml        modèles, fournisseurs, chemins, tarifs
docs/              captures d'écran
```

## Tests

```bash
pytest
```

Les tests n'appellent aucun LLM distant ; `tests/test_mcp_server.py` démarre le vrai serveur MCP (20 à 30 s de chargement).

## Données

Catalogue : **Amazon Reviews 2023**, métadonnées de la catégorie *Sports & Outdoors*, par le McAuley Lab (UCSD),
<https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023>.
Les données **ne sont pas redistribuées** : `data/` est ignoré par git, chacun les télécharge depuis Hugging Face (`python -m shopagent.data.download`) ;
vérifiez les conditions d'utilisation du jeu de données avant tout usage au-delà de la recherche et de l'apprentissage.

Citation officielle du jeu de données :

```bibtex
@article{hou2024bridging,
  title={Bridging Language and Items for Retrieval and Recommendation},
  author={Hou, Yupeng and Li, Jiacheng and He, Zhankui and Yan, An and Chen, Xiusi and McAuley, Julian},
  journal={arXiv preprint arXiv:2403.03952},
  year={2024}
}
```

## Licence

Code sous licence [MIT](LICENSE). Les données du catalogue restent soumises aux conditions de leurs auteurs.
