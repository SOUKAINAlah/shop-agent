# Évaluation de la recherche (étape 5a)

- Demandes évaluées : **82** (sur 82 notées ; 0 exclues car aucun produit pertinent dans le pool : aucune).
- Juge : `gemini-3.5-flash-lite` ; pool = union des top-10 des 4 configurations.
- Résultats non notés (hors pool) : 0 (comptés 0) ; extraction en repli sur la requête brute : 4 demande(s).
- Pertinent = note ≥ 1 pour MRR et Recall ; nDCG utilise le gain 2^note − 1. Le rappel est relatif au pool noté, pas au catalogue entier.

## Global

| Configuration | nDCG@3 | nDCG@10 | MRR | Recall@10 |
|---|---:|---:|---:|---:|
| A | 0.632 | 0.655 | 0.798 | 0.614 |
| A+extraction | 0.735 | 0.768 | 0.902 | 0.709 |
| B | **0.802** | **0.820** | 0.923 | 0.745 |
| B sans rerank | 0.774 | 0.806 | **0.927** | **0.751** |

## Par type de demande

### brand (n=7)

| Configuration | nDCG@3 | nDCG@10 | MRR | Recall@10 |
|---|---:|---:|---:|---:|
| A | 0.941 | 0.885 | **1.000** | 0.771 |
| A+extraction | 0.941 | 0.903 | **1.000** | 0.802 |
| B | 0.958 | **0.939** | **1.000** | **0.851** |
| B sans rerank | **0.975** | 0.925 | **1.000** | 0.813 |

### budget (n=15)

| Configuration | nDCG@3 | nDCG@10 | MRR | Recall@10 |
|---|---:|---:|---:|---:|
| A | 0.610 | 0.669 | 0.822 | 0.611 |
| A+extraction | 0.706 | 0.782 | 0.883 | 0.737 |
| B | **0.796** | **0.829** | **0.933** | 0.721 |
| B sans rerank | 0.747 | 0.807 | **0.933** | **0.773** |

### multi_constraint (n=12)

| Configuration | nDCG@3 | nDCG@10 | MRR | Recall@10 |
|---|---:|---:|---:|---:|
| A | 0.656 | 0.682 | 0.762 | 0.574 |
| A+extraction | 0.803 | 0.866 | **1.000** | 0.807 |
| B | **0.892** | 0.917 | **1.000** | 0.811 |
| B sans rerank | 0.882 | **0.937** | **1.000** | **0.867** |

### simple_en (n=20)

| Configuration | nDCG@3 | nDCG@10 | MRR | Recall@10 |
|---|---:|---:|---:|---:|
| A | 0.734 | 0.778 | **0.967** | 0.746 |
| A+extraction | 0.716 | 0.736 | 0.906 | 0.710 |
| B | **0.769** | **0.786** | 0.925 | **0.750** |
| B sans rerank | 0.729 | 0.753 | 0.925 | 0.736 |

### simple_fr (n=20)

| Configuration | nDCG@3 | nDCG@10 | MRR | Recall@10 |
|---|---:|---:|---:|---:|
| A | 0.450 | 0.449 | 0.609 | 0.463 |
| A+extraction | 0.717 | 0.736 | **0.908** | 0.631 |
| B | 0.722 | 0.753 | 0.858 | 0.658 |
| B sans rerank | **0.731** | **0.757** | 0.875 | **0.661** |

### vague_price (n=8)

| Configuration | nDCG@3 | nDCG@10 | MRR | Recall@10 |
|---|---:|---:|---:|---:|
| A | 0.565 | 0.600 | 0.682 | 0.587 |
| A+extraction | 0.596 | 0.637 | 0.682 | 0.619 |
| B | **0.823** | **0.807** | **0.875** | **0.803** |
| B sans rerank | 0.709 | 0.754 | **0.875** | 0.747 |
