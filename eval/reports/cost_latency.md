# Coût et latence : version A vs version B

- Demandes comparées : **49** (présentes dans A **et** B, sans erreur). Source : `eval/runs/A.jsonl`, `eval/runs/B.jsonl`.
- Tarifs : `config.yaml` (relevés le 2026-11-29, sources officielles Groq et Anthropic). **Coût réel = 0 $** (offres gratuites Groq/Gemini) ; les montants ci-dessous sont le « coût équivalent payant ».
- Latences : elles incluent les attentes dues aux limites gratuites de Groq (429) ; nous donnons donc aussi les chiffres **sans relance** (requêtes où aucune relance 429/5xx n'a eu lieu), plus proches de ce que verrait un compte payant.
- p95 sur peu de demandes = presque le maximum : à lire avec prudence. **Préférer la médiane (p50) à la moyenne** : quelques requêtes isolées (attentes de relance de plusieurs centaines de secondes ; une recherche locale de plus de 2000 s, cause non établie) tirent les moyennes vers le haut.
- Les refus « hors périmètre » de B n'ont que l'étape `extraction` (pas de `search` ni d'`agent_llm`) : chaque étape est calculée sur les requêtes qui l'ont réellement exécutée, d'où un p50 `total` pouvant être plus bas que le p50 d'une étape.
- Les réponses déjà en cache disque comptent 0 ms de LLM : elles raccourcissent les latences « sans relance ».

## Latence totale par version

| Version | n | p50 (s) | p95 (s) | n sans relance | p50 sans relance (s) | p95 sans relance (s) |
|---|---:|---:|---:|---:|---:|---:|
| A | 49 | 5.63 | 7.62 | 12 | 1.09 | 1.42 |
| B | 49 | 16.44 | 730.60 | 13 | 0.54 | 4.52 |

## Latence par étape : version A (toutes requêtes)

| Étape | p50 (s) | p95 (s) | moyenne (s) |
|---|---:|---:|---:|
| search | 0.08 | 0.12 | 0.09 |
| llm | 5.55 | 7.54 | 37.97 |
| total | 5.63 | 7.62 | 38.06 |

### Version A, requêtes sans relance (n=12)

| Étape | p50 (s) | p95 (s) | moyenne (s) |
|---|---:|---:|---:|
| search | 0.08 | 0.37 | 0.12 |
| llm | 0.94 | 1.32 | 0.96 |
| total | 1.09 | 1.42 | 1.08 |

## Latence par étape : version B (toutes requêtes)

| Étape | p50 (s) | p95 (s) | moyenne (s) |
|---|---:|---:|---:|
| extraction | 0.48 | 0.91 | 0.67 |
| agent_llm | 13.46 | 562.67 | 67.00 |
| search | 2.07 | 5.94 | 53.40 |
| guardrails | 0.00 | 2.44 | 51.16 |
| total | 16.44 | 730.60 | 104.08 |

### Version B, requêtes sans relance (n=13)

| Étape | p50 (s) | p95 (s) | moyenne (s) |
|---|---:|---:|---:|
| extraction | 0.39 | 0.87 | 0.44 |
| agent_llm | 1.26 | 1.49 | 1.01 |
| search | 2.01 | 2.24 | 1.57 |
| guardrails | 0.00 | 0.00 | 0.00 |
| total | 0.54 | 4.52 | 1.48 |

Étapes B : `extraction` = petit LLM ; `agent_llm` = LLM de l'agent (tours d'outils + réponse) ; `search` = recherche ; `guardrails` = garde-fous en code. A : `search` + `llm`.

## Tokens moyens par requête

| Version | tokens entrée | tokens sortie | appels LLM | appels d'outils |
|---|---:|---:|---:|---:|
| A | 834 | 178 | 1.00 | 0.00 |
| B | 2643 | 334 | 2.71 | 0.92 |

Répartition B estimée : l'extraction (`openai/gpt-oss-20b`) utilise en moyenne **578 tokens entrée / 147 sortie** par appel (moyenne des appels mis en cache) ; le reste va à l'agent. Les anciens runs n'ont pas le détail par modèle (les nouvelles requêtes l'ont dans `logs/requests.jsonl`).

## Coût équivalent pour 1000 requêtes (USD)

| Scénario | Version A | Version B | B / A |
|---|---:|---:|---:|
| Groq payant (gpt-oss-20b + gpt-oss-120b) | $0.232 | $0.514 | ×2.2 |
| Claude Haiku 5.5 (tout) | $0.173 | $0.431 | ×2.5 |
| Claude Sonnet 5.5 (tout) | $3.451 | $8.623 | ×2.5 |

- Version A n'a qu'un appel LLM (modèle « agent ») ; version B utilise le modèle d'extraction + le modèle « agent ».
- Dans les scénarios Claude, on suppose que **tous** les appels passent par le modèle indiqué, avec les mêmes nombres de tokens. Attention : les modèles Claude récents utilisent un tokenizer produisant ~30 % de tokens en plus pour le même texte (source : page de pricing Anthropic), donc ces coûts sont probablement un peu sous-estimés.
- Le tarif Haiku 5.5 retenu est celui des prompts ≤ 100 000 tokens (nos requêtes en font quelques milliers).
- Hors cache de prompt et hors batch, qui réduiraient encore le coût.
