# Accord juge LLM / notes humaines (30 paires)

- Méthode : annotation humaine avec aide à la traduction.
- Accord exact : **26/30 = 87 %**
- Kappa de Cohen : **0.80** ; pondéré linéaire : 0.85 ; pondéré quadratique : 0.90
- Échelle 0 (non pertinent), 1 (partiel), 2 (répond au besoin). Échantillon stratifié par note du juge (≈10 paires par note) : le pourcentage d'accord n'est pas celui du jeu complet.

## Matrice de confusion (lignes = ma note, colonnes = note du juge)

| Moi \ Juge | 0 | 1 | 2 | total |
|---|---:|---:|---:|---:|
| **0** | 9 | 2 | 0 | 11 |
| **1** | 1 | 7 | 0 | 8 |
| **2** | 0 | 1 | 10 | 11 |
| total | 10 | 10 | 10 | 30 |

## Désaccords

| # | Demande | Produit | Prix | Moi | Juge |
|---:|---|---|---:|---:|---:|
| 7 | I need some replacement connecting pins for an 11-speed bike chain. | Phil Wood Tenacious Lube Oil , 4-Ounce | $17.95 | 0 | 1 |
| 21 | I need a blank Canadian maple fish-style skateboard deck with a kicktail under $ | Moose Old School Skateboard Deck (10" x 30", Natural) | $35.95 | 2 | 1 |
| 29 | Looking for low profile knee pads to wear under my skate clothes. | PHZ. Kids Adults Bike Helmet Adjustable Helmet for Toddler Child Youth Adult, Kn | $19.99 | 1 | 0 |
| 30 | Where can I find a really big water jug shaped like a dumbbell? | Aqua Dumbbell Weight Set - Provides Resistance For Water Aerobics Fitness and Po | $69.99 | 0 | 1 |
