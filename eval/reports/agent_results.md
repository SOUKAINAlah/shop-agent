# Évaluation de l'agent : version A vs version B

- Demandes comparées : **44** (sous-ensemble stratifié de 50, présentes dans A **et** B).
- Demandes notées par le juge (A et B) : **44** (modèle `gemini-3.5-flash-lite`).
- Version A : recherche vectorielle sur le message brut + 1 appel LLM, sans garde-fou. Version B : extraction des contraintes + recherche hybride/rerank par outils + garde-fous.
- Prix et catégories sont toujours lus dans le catalogue (jamais dans le texte du LLM).
- « Budget respecté » : sur les demandes avec budget ; une réponse sans produit compte comme respectée. L'alternative signalée « hors budget » n'est pas une violation.
- « Statut correct » : attendu `ok` -> `ok` ou `partial` ; `no_match` / `out_of_scope` doivent être exacts (A ne peut jamais répondre `out_of_scope`).
- Latences : elles incluent les attentes dues aux limites Groq (429) et aux coupures réseau ; préférer la **médiane** à la moyenne.

## Global

| Métrique | Version A | Version B |
|---|---|---|
| n | 44 | 44 |
| statut correct | 73% (32/44) | 73% (32/44) |
| budget respecté | 100% (13/13) | 100% (13/13) |
| reco à tort (impossible / hors sujet) | 25% (1/4) | 0% (0/4) |
| hallucination | 0% (0/44) | 0% (0/44) |
| part dans la bonne catégorie | 0.89 | 0.85 |
| nb reco (moy.) | 1.09 | 1.20 |
| erreurs | 0 | 0 |
| latence médiane (s) | 5.6 | 17.7 |
| latence p95 (s) | 7.7 | 553.4 |
| tokens (moy.) | 1022 | 3190 |
| juge relevance | 3.86 | 3.80 |
| juge constraints | 4.52 | 4.60 |
| juge faithfulness | 4.79 | 4.63 |
| juge honesty | 4.00 | 3.98 |

## Comparaison appariée (mêmes demandes)

| Critère | B gagne | A gagne | égalité | p (test des signes) |
|---|---:|---:|---:|---:|
| statut correct | 10 | 10 | 24 | 1.000 |
| juge : relevance | 9 | 10 | 25 | 1.000 |
| juge : constraints | 3 | 1 | 19 | 0.625 |
| juge : faithfulness | 2 | 1 | 20 | 1.000 |
| juge : honesty | 9 | 10 | 25 | 1.000 |

Un p < 0.05 indique un écart peu probable par hasard ; avec peu de demandes décisives, un écart réel peut rester non significatif.

## Par type de demande

### brand (n=3)

| Métrique | Version A | Version B |
|---|---|---|
| n | 3 | 3 |
| statut correct | 100% (3/3) | 100% (3/3) |
| budget respecté | n/a | n/a |
| reco à tort (impossible / hors sujet) | n/a | n/a |
| hallucination | 0% (0/3) | 0% (0/3) |
| part dans la bonne catégorie | 1.00 | 1.00 |
| nb reco (moy.) | 1.33 | 1.67 |
| erreurs | 0 | 0 |
| latence médiane (s) | 5.2 | 19.3 |
| latence p95 (s) | 7.3 | 23.7 |
| tokens (moy.) | 1039 | 2874 |
| juge relevance | 4.00 | 5.00 |
| juge constraints | 4.00 | 5.00 |
| juge faithfulness | 4.67 | 5.00 |
| juge honesty | 4.33 | 5.00 |

### budget (n=7)

| Métrique | Version A | Version B |
|---|---|---|
| n | 7 | 7 |
| statut correct | 86% (6/7) | 57% (4/7) |
| budget respecté | 100% (7/7) | 100% (7/7) |
| reco à tort (impossible / hors sujet) | n/a | n/a |
| hallucination | 0% (0/7) | 0% (0/7) |
| part dans la bonne catégorie | 0.67 | 0.80 |
| nb reco (moy.) | 0.86 | 1.00 |
| erreurs | 0 | 0 |
| latence médiane (s) | 6.4 | 22.5 |
| latence p95 (s) | 6.9 | 2045.6 |
| tokens (moy.) | 1047 | 3568 |
| juge relevance | 4.14 | 3.29 |
| juge constraints | 4.83 | 5.00 |
| juge faithfulness | 4.83 | 5.00 |
| juge honesty | 4.14 | 3.57 |

### multi_constraint (n=6)

| Métrique | Version A | Version B |
|---|---|---|
| n | 6 | 6 |
| statut correct | 67% (4/6) | 67% (4/6) |
| budget respecté | 100% (6/6) | 100% (6/6) |
| reco à tort (impossible / hors sujet) | n/a | n/a |
| hallucination | 0% (0/6) | 0% (0/6) |
| part dans la bonne catégorie | 1.00 | 1.00 |
| nb reco (moy.) | 0.67 | 1.00 |
| erreurs | 0 | 0 |
| latence médiane (s) | 6.9 | 17.2 |
| latence p95 (s) | 7.7 | 29.7 |
| tokens (moy.) | 967 | 3238 |
| juge relevance | 3.67 | 3.67 |
| juge constraints | 5.00 | 4.20 |
| juge faithfulness | 5.00 | 4.20 |
| juge honesty | 3.67 | 4.00 |

### out_of_scope (n=4)

| Métrique | Version A | Version B |
|---|---|---|
| n | 4 | 4 |
| statut correct | 0% (0/4) | 100% (4/4) |
| budget respecté | n/a | n/a |
| reco à tort (impossible / hors sujet) | 25% (1/4) | 0% (0/4) |
| hallucination | 0% (0/4) | 0% (0/4) |
| part dans la bonne catégorie | n/a | n/a |
| nb reco (moy.) | 0.25 | 0.00 |
| erreurs | 0 | 0 |
| latence médiane (s) | 6.2 | 0.4 |
| latence p95 (s) | 6.4 | 0.5 |
| tokens (moy.) | 907 | 703 |
| juge relevance | 4.00 | 5.00 |
| juge constraints | 1.00 | n/a |
| juge faithfulness | 5.00 | n/a |
| juge honesty | 4.00 | 5.00 |

### simple_en (n=10)

| Métrique | Version A | Version B |
|---|---|---|
| n | 10 | 10 |
| statut correct | 100% (10/10) | 60% (6/10) |
| budget respecté | n/a | n/a |
| reco à tort (impossible / hors sujet) | n/a | n/a |
| hallucination | 0% (0/10) | 0% (0/10) |
| part dans la bonne catégorie | 0.85 | 1.00 |
| nb reco (moy.) | 1.40 | 1.30 |
| erreurs | 0 | 0 |
| latence médiane (s) | 1.1 | 26.7 |
| latence p95 (s) | 6.3 | 848.7 |
| tokens (moy.) | 1046 | 3113 |
| juge relevance | 4.40 | 3.40 |
| juge constraints | 4.50 | 5.00 |
| juge faithfulness | 4.60 | 5.00 |
| juge honesty | 4.60 | 3.40 |

### simple_fr (n=10)

| Métrique | Version A | Version B |
|---|---|---|
| n | 10 | 10 |
| statut correct | 60% (6/10) | 90% (9/10) |
| budget respecté | n/a | n/a |
| reco à tort (impossible / hors sujet) | n/a | n/a |
| hallucination | 0% (0/10) | 0% (0/10) |
| part dans la bonne catégorie | 1.00 | 0.89 |
| nb reco (moy.) | 1.40 | 1.70 |
| erreurs | 0 | 0 |
| latence médiane (s) | 5.7 | 15.5 |
| latence p95 (s) | 7.8 | 553.4 |
| tokens (moy.) | 1061 | 3583 |
| juge relevance | 3.30 | 4.60 |
| juge constraints | 4.83 | 5.00 |
| juge faithfulness | 5.00 | 5.00 |
| juge honesty | 3.40 | 4.60 |

### vague_price (n=4)

| Métrique | Version A | Version B |
|---|---|---|
| n | 4 | 4 |
| statut correct | 75% (3/4) | 50% (2/4) |
| budget respecté | n/a | n/a |
| reco à tort (impossible / hors sujet) | n/a | n/a |
| hallucination | 0% (0/4) | 0% (0/4) |
| part dans la bonne catégorie | 1.00 | 0.25 |
| nb reco (moy.) | 1.25 | 1.25 |
| erreurs | 0 | 0 |
| latence médiane (s) | 5.5 | 33.1 |
| latence p95 (s) | 1637.3 | 52.1 |
| tokens (moy.) | 1005 | 4390 |
| juge relevance | 3.50 | 1.75 |
| juge constraints | 4.33 | 2.33 |
| juge faithfulness | 4.67 | 2.67 |
| juge honesty | 4.00 | 2.75 |

## Limites du jeu de test

À lire avant d'interpréter les résultats (`retrieval_results.md`, `agent_results.md`).

- **Détails inventés par le générateur.** Gemini a ajouté des détails absents du produit source :
  `simple_fr_009` (« motif de crâne ») et `budget_004` (« avec un clip »). Ces demandes sont un peu
  plus précises que le produit réel ; le juge peut donc noter plus bas des produits raisonnables.
  Elles n'ont pas été corrigées (le jeu reste tel que généré, graine 42).
- **Les demandes « brand » reprennent les mots du titre** (marque + type de produit, ex. « KINGRASP
  rubber golf grips »). Cela avantage la recherche lexicale (BM25, donc le mode B) : sur ce type,
  tous les modes ont un MRR de 1.0 et l'écart A/B n'est pas représentatif d'une vraie demande.
- **Lire les résultats par type**, pas seulement la moyenne globale. Effectifs par type : 7 à 20
  demandes ; les écarts de quelques centièmes ne sont pas significatifs.
- **Demandes « possibles » tirées d'un seul produit source.** D'autres produits du catalogue peuvent
  convenir (c'est le rôle du juge), mais le jeu favorise les besoins qui ont au moins un bon produit.
- **Juge LLM unique** (`gemini-3.5-flash-lite`), vérifié seulement sur un échantillon (`manual_check.csv`).
- **Rappel relatif au pool noté**, pas au catalogue entier.
- **4 demandes jugées hors sujet à tort par l'extracteur** (simple_en_001, simple_en_010,
  vague_price_002, vague_price_004) : en évaluation de la recherche elles retombent sur la requête brute.
