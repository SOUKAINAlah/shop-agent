# Limites du jeu de test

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
