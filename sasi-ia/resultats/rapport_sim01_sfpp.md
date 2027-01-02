# Rapport SFPP — Site pilote — brasserie

Campagnes : 10 × 30 jours (jumeau numérique, graine 100). Découpage par campagne : entraînement C01, C02, C03, C04, C05, C06 ; validation C07, C08 ; test C09, C10.

Seuils d'alerte choisis sur la validation : le plus haut qui anticipe chaque inflammation de la validation (sensibilité visée par événement : 95 %). Toutes les valeurs ci-dessous sont mesurées sur le test indépendant.

## Prédiction du départ de feu (par minute)

| Équipement | Horizon | Sensibilité | Précision | F1 | PR-AUC | Brier | Positifs |
|---|---|---|---|---|---|---|---|
| Z1-ELV-01 | 5 min | 80.0 % | 13.0 % | 22.3 % | 0.119 | 0.0004 | 35 |
| Z1-ELV-01 | 15 min | 89.5 % | 31.5 % | 46.6 % | 0.325 | 0.0008 | 95 |
| Z1-ELV-01 | 30 min | 85.4 % | 57.5 % | 68.7 % | 0.677 | 0.0010 | 185 |
| Z1-VIS-01 | 5 min | 100.0 % | 8.1 % | 14.9 % | 0.137 | 0.0003 | 27 |
| Z1-VIS-01 | 15 min | 100.0 % | 23.0 % | 37.4 % | 0.314 | 0.0007 | 77 |
| Z1-VIS-01 | 30 min | 100.0 % | 34.2 % | 51.0 % | 0.478 | 0.0012 | 152 |
| Z1-MOU-01 | 5 min | 100.0 % | 11.6 % | 20.8 % | 0.165 | 0.0004 | 41 |
| Z1-MOU-01 | 15 min | 100.0 % | 30.9 % | 47.2 % | 0.359 | 0.0009 | 111 |
| Z1-MOU-01 | 30 min | 93.5 % | 34.7 % | 50.6 % | 0.473 | 0.0016 | 216 |
| Z2-CHE-01 | 5 min | 100.0 % | 16.3 % | 28.1 % | 0.169 | 0.0004 | 41 |
| Z2-CHE-01 | 15 min | 100.0 % | 56.3 % | 72.1 % | 0.476 | 0.0007 | 111 |
| Z2-CHE-01 | 30 min | 97.7 % | 78.1 % | 86.8 % | 0.762 | 0.0006 | 216 |
| Z3-GFG-01 | 5 min | 100.0 % | 14.7 % | 25.7 % | 0.161 | 0.0004 | 41 |
| Z3-GFG-01 | 15 min | 97.3 % | 39.1 % | 55.8 % | 0.464 | 0.0008 | 111 |
| Z3-GFG-01 | 30 min | 50.0 % | 64.3 % | 56.3 % | 0.670 | 0.0011 | 216 |
| Z3-PTR-01 | 5 min | 100.0 % | 14.1 % | 24.7 % | 0.158 | 0.0004 | 42 |
| Z3-PTR-01 | 15 min | 100.0 % | 38.6 % | 55.7 % | 0.369 | 0.0008 | 112 |
| Z3-PTR-01 | 30 min | 91.7 % | 65.5 % | 76.4 % | 0.729 | 0.0010 | 217 |
| Z4-CHV-01 | 5 min | 100.0 % | 14.6 % | 25.5 % | 0.108 | 0.0004 | 36 |
| Z4-CHV-01 | 15 min | 100.0 % | 37.4 % | 54.4 % | 0.453 | 0.0008 | 96 |
| Z4-CHV-01 | 30 min | 96.2 % | 59.9 % | 73.8 % | 0.595 | 0.0010 | 186 |
| Z4-ARM-01-A | 5 min | 70.0 % | 11.1 % | 19.1 % | 0.118 | 0.0004 | 40 |
| Z4-ARM-01-A | 15 min | 66.4 % | 32.6 % | 43.7 % | 0.319 | 0.0009 | 110 |
| Z4-ARM-01-A | 30 min | 99.5 % | 62.4 % | 76.7 % | 0.600 | 0.0011 | 215 |
| Z4-ARM-01-B | 5 min | 100.0 % | 11.8 % | 21.0 % | 0.158 | 0.0005 | 51 |
| Z4-ARM-01-B | 15 min | 95.7 % | 31.6 % | 47.5 % | 0.268 | 0.0012 | 141 |
| Z4-ARM-01-B | 30 min | 88.4 % | 60.2 % | 71.7 % | 0.539 | 0.0016 | 276 |
| Z4-ARM-01-C | 5 min | 88.1 % | 11.6 % | 20.6 % | 0.124 | 0.0006 | 59 |
| Z4-ARM-01-C | 15 min | 95.6 % | 34.0 % | 50.2 % | 0.354 | 0.0013 | 159 |
| Z4-ARM-01-C | 30 min | 100.0 % | 63.1 % | 77.3 % | 0.675 | 0.0016 | 309 |
| Z5-ETQ-01 | 5 min | 63.9 % | 18.5 % | 28.7 % | 0.248 | 0.0004 | 36 |
| Z5-ETQ-01 | 15 min | 63.5 % | 33.2 % | 43.6 % | 0.384 | 0.0010 | 96 |
| Z5-ETQ-01 | 30 min | 70.4 % | 59.5 % | 64.5 % | 0.509 | 0.0017 | 186 |
| Z5-PAS-01 | 5 min | 90.0 % | 14.7 % | 25.2 % | 0.108 | 0.0006 | 60 |
| Z5-PAS-01 | 15 min | 73.1 % | 32.5 % | 45.0 % | 0.305 | 0.0014 | 160 |
| Z5-PAS-01 | 30 min | 28.1 % | 52.1 % | 36.5 % | 0.500 | 0.0022 | 310 |
| Z5-CNV-01 | 5 min | 100.0 % | 13.8 % | 24.3 % | 0.178 | 0.0004 | 35 |
| Z5-CNV-01 | 15 min | 98.9 % | 37.2 % | 54.0 % | 0.382 | 0.0008 | 95 |
| Z5-CNV-01 | 30 min | 87.0 % | 61.2 % | 71.9 % | 0.548 | 0.0012 | 185 |
| Z6-CUV-01 | 5 min | 65.2 % | 13.8 % | 22.8 % | 0.121 | 0.0005 | 46 |
| Z6-CUV-01 | 15 min | 52.4 % | 30.4 % | 38.5 % | 0.303 | 0.0012 | 126 |
| Z6-CUV-01 | 30 min | 58.5 % | 41.6 % | 48.6 % | 0.431 | 0.0023 | 246 |
| Z6-RES-01 | 5 min | 85.7 % | 20.7 % | 33.3 % | 0.163 | 0.0003 | 35 |
| Z6-RES-01 | 15 min | 53.7 % | 35.2 % | 42.5 % | 0.296 | 0.0008 | 95 |
| Z6-RES-01 | 30 min | 13.0 % | 22.0 % | 16.3 % | 0.373 | 0.0025 | 185 |
| Z6-PCI-01 | 5 min | 39.1 % | 17.6 % | 24.3 % | 0.181 | 0.0002 | 23 |
| Z6-PCI-01 | 15 min | 76.2 % | 37.8 % | 50.5 % | 0.715 | 0.0004 | 63 |
| Z6-PCI-01 | 30 min | 56.9 % | 43.5 % | 49.3 % | 0.577 | 0.0012 | 123 |
| Z7-CMP-01 | 5 min | 100.0 % | 16.2 % | 27.9 % | 0.163 | 0.0005 | 52 |
| Z7-CMP-01 | 15 min | 89.4 % | 35.6 % | 50.9 % | 0.359 | 0.0011 | 142 |
| Z7-CMP-01 | 30 min | 94.9 % | 64.9 % | 77.1 % | 0.629 | 0.0013 | 277 |

## Par événement (alerte : P30 au-dessus de son seuil)

| Équipement | Événements | Anticipés | Délai médian | Fausses alertes / semaine |
|---|---|---|---|---|
| Z1-ELV-01 | 6 | 6 | 34 min | 0.00 |
| Z1-VIS-01 | 5 | 5 | 61 min | 0.00 |
| Z1-MOU-01 | 7 | 7 | 85 min | 0.23 |
| Z2-CHE-01 | 7 | 7 | 30 min | 0.58 |
| Z3-GFG-01 | 7 | 4 | 30 min | 0.00 |
| Z3-PTR-01 | 7 | 7 | 29 min | 0.00 |
| Z4-CHV-01 | 6 | 6 | 34 min | 0.93 |
| Z4-ARM-01-A | 7 | 7 | 32 min | 0.12 |
| Z4-ARM-01-B | 9 | 9 | 32 min | 0.23 |
| Z4-ARM-01-C | 10 | 10 | 33 min | 0.00 |
| Z5-ETQ-01 | 6 | 5 | 32 min | 0.12 |
| Z5-PAS-01 | 10 | 4 | 28 min | 0.23 |
| Z5-CNV-01 | 6 | 6 | 29 min | 0.23 |
| Z6-CUV-01 | 8 | 8 | 52 min | 1.52 |
| Z6-RES-01 | 6 | 6 | 2 min | 0.00 |
| Z6-PCI-01 | 4 | 4 | 737 min | 0.82 |
| Z7-CMP-01 | 9 | 9 | 30 min | 0.00 |

## Modules et références

| Équipement | Classes C0–C3 (F1 macro) : forêt adaptative | XGBoost | Anomalie (PR-AUC) : autoencodeur | Isolation Forest | Scénario juste (C2) | Disponibilité |
|---|---|---|---|---|---|---|
| Z1-ELV-01 | 67.6 % | 86.2 % | 0.987 | 0.963 | 63.2 % | 100.0 % |
| Z1-VIS-01 | 65.3 % | 88.9 % | 0.934 | 0.917 | 85.7 % | 100.0 % |
| Z1-MOU-01 | 67.3 % | 95.4 % | 0.964 | 0.959 | 76.3 % | 100.0 % |
| Z2-CHE-01 | 91.8 % | 93.4 % | 0.965 | 0.701 | 96.3 % | 98.1 % |
| Z3-GFG-01 | 92.7 % | 99.3 % | 0.769 | 0.883 | 100.0 % | 100.0 % |
| Z3-PTR-01 | 76.1 % | 86.3 % | 0.954 | 0.949 | 91.8 % | 100.0 % |
| Z4-CHV-01 | 97.3 % | 99.0 % | 0.932 | 0.450 | 96.3 % | 98.8 % |
| Z4-ARM-01-A | 93.3 % | 95.8 % | 0.866 | 0.940 | 72.8 % | 100.0 % |
| Z4-ARM-01-B | 97.0 % | 98.5 % | 0.866 | 0.929 | 86.3 % | 100.0 % |
| Z4-ARM-01-C | 94.1 % | 98.6 % | 0.823 | 0.932 | 88.0 % | 100.0 % |
| Z5-ETQ-01 | 70.1 % | 94.8 % | 0.970 | 0.969 | 86.3 % | 100.0 % |
| Z5-PAS-01 | 96.1 % | 98.8 % | 0.923 | 0.922 | 73.2 % | 100.0 % |
| Z5-CNV-01 | 89.5 % | 93.1 % | 0.975 | 0.976 | 87.8 % | 100.0 % |
| Z6-CUV-01 | 90.8 % | 96.4 % | 0.976 | 0.925 | 61.4 % | 100.0 % |
| Z6-RES-01 | 85.3 % | 86.4 % | 0.952 | 0.884 | 96.5 % | 100.0 % |
| Z6-PCI-01 | 76.4 % | 85.8 % | 0.996 | 0.897 | 99.8 % | 100.0 % |
| Z7-CMP-01 | 95.6 % | 98.9 % | 0.852 | 0.973 | 100.0 % | 100.0 % |

## Objectifs de recherche du document

| Équipement | Sensibilité ≥ 95 % | Précision ≥ 85 % | F1 ≥ 90 % | Disponibilité ≥ 99 % |
|---|---|---|---|---|
| Z1-ELV-01 (P15) | non | non | non | oui |
| Z1-VIS-01 (P15) | oui | non | non | oui |
| Z1-MOU-01 (P15) | oui | non | non | oui |
| Z2-CHE-01 (P15) | oui | non | non | non |
| Z3-GFG-01 (P15) | oui | non | non | oui |
| Z3-PTR-01 (P15) | oui | non | non | oui |
| Z4-CHV-01 (P15) | oui | non | non | non |
| Z4-ARM-01-A (P15) | non | non | non | oui |
| Z4-ARM-01-B (P15) | oui | non | non | oui |
| Z4-ARM-01-C (P15) | oui | non | non | oui |
| Z5-ETQ-01 (P15) | non | non | non | oui |
| Z5-PAS-01 (P15) | non | non | non | oui |
| Z5-CNV-01 (P15) | oui | non | non | oui |
| Z6-CUV-01 (P15) | non | non | non | oui |
| Z6-RES-01 (P15) | non | non | non | oui |
| Z6-PCI-01 (P15) | non | non | non | oui |
| Z7-CMP-01 (P15) | non | non | non | oui |

## Apprentissage

| Équipement | Détails |
|---|---|
| Z1-ELV-01 | {"lignes_entrainement": 259200, "lignes_validation": 86400, "flux_foret": 306837, "exemples_scenarios": 219903, "sequences_lstm": 255686, "variables": 37, "poids_fusion": [0.0, 0.0, 1.0], "duree_s": 125.7, "seuils": {"p5": 0.0919, "p15": 0.2575, "p30": 0.4708}} |
| Z1-VIS-01 | {"lignes_entrainement": 259200, "lignes_validation": 86400, "flux_foret": 328605, "exemples_scenarios": 247047, "sequences_lstm": 255007, "variables": 37, "poids_fusion": [0.0, 0.108, 0.892], "duree_s": 129.9, "seuils": {"p5": 0.0602, "p15": 0.1252, "p30": 0.1582}} |
| Z1-MOU-01 | {"lignes_entrainement": 259200, "lignes_validation": 86400, "flux_foret": 296187, "exemples_scenarios": 207504, "sequences_lstm": 255684, "variables": 37, "poids_fusion": [0.0, 0.0, 1.0], "duree_s": 111.8, "seuils": {"p5": 0.0684, "p15": 0.1508, "p30": 0.1584}} |
| Z2-CHE-01 | {"lignes_entrainement": 259200, "lignes_validation": 86400, "flux_foret": 200217, "exemples_scenarios": 93759, "sequences_lstm": 253482, "variables": 28, "poids_fusion": [0.0, 0.02, 0.98], "duree_s": 94.9, "seuils": {"p5": 0.1432, "p15": 0.3782, "p30": 0.6287}} |
| Z3-GFG-01 | {"lignes_entrainement": 259200, "lignes_validation": 86400, "flux_foret": 198045, "exemples_scenarios": 89799, "sequences_lstm": 253877, "variables": 38, "poids_fusion": [0.0, 0.018, 0.982], "duree_s": 96.5, "seuils": {"p5": 0.0942, "p15": 0.2742, "p30": 0.4227}} |
| Z3-PTR-01 | {"lignes_entrainement": 259200, "lignes_validation": 86400, "flux_foret": 292254, "exemples_scenarios": 200904, "sequences_lstm": 254598, "variables": 38, "poids_fusion": [0.0, 0.0, 1.0], "duree_s": 105.6, "seuils": {"p5": 0.1038, "p15": 0.3181, "p30": 0.5379}} |
| Z4-CHV-01 | {"lignes_entrainement": 259200, "lignes_validation": 86400, "flux_foret": 161547, "exemples_scenarios": 49410, "sequences_lstm": 252713, "variables": 28, "poids_fusion": [0.0, 0.0, 1.0], "duree_s": 91.4, "seuils": {"p5": 0.1297, "p15": 0.2567, "p30": 0.3492}} |
| Z4-ARM-01-A | {"lignes_entrainement": 259200, "lignes_validation": 86400, "flux_foret": 175083, "exemples_scenarios": 64725, "sequences_lstm": 254103, "variables": 23, "poids_fusion": [0.0, 0.043, 0.957], "duree_s": 87.4, "seuils": {"p5": 0.0866, "p15": 0.2135, "p30": 0.3773}} |
| Z4-ARM-01-B | {"lignes_entrainement": 259200, "lignes_validation": 86400, "flux_foret": 195636, "exemples_scenarios": 89187, "sequences_lstm": 253958, "variables": 23, "poids_fusion": [0.0, 0.0, 1.0], "duree_s": 89.2, "seuils": {"p5": 0.1044, "p15": 0.2926, "p30": 0.56}} |
| Z4-ARM-01-C | {"lignes_entrainement": 259200, "lignes_validation": 86400, "flux_foret": 197151, "exemples_scenarios": 90693, "sequences_lstm": 253196, "variables": 23, "poids_fusion": [0.0, 0.054, 0.946], "duree_s": 91.2, "seuils": {"p5": 0.0882, "p15": 0.2279, "p30": 0.3668}} |
| Z5-ETQ-01 | {"lignes_entrainement": 259200, "lignes_validation": 86400, "flux_foret": 291636, "exemples_scenarios": 202521, "sequences_lstm": 254108, "variables": 37, "poids_fusion": [0.0, 0.215, 0.785], "duree_s": 108.2, "seuils": {"p5": 0.0235, "p15": 0.0583, "p30": 0.1194}} |
| Z5-PAS-01 | {"lignes_entrainement": 259200, "lignes_validation": 86400, "flux_foret": 156036, "exemples_scenarios": 42762, "sequences_lstm": 252750, "variables": 28, "poids_fusion": [0.0, 0.066, 0.934], "duree_s": 89.5, "seuils": {"p5": 0.1135, "p15": 0.3254, "p30": 0.4889}} |
| Z5-CNV-01 | {"lignes_entrainement": 259200, "lignes_validation": 86400, "flux_foret": 266496, "exemples_scenarios": 173484, "sequences_lstm": 253428, "variables": 37, "poids_fusion": [0.0, 0.017, 0.983], "duree_s": 110.9, "seuils": {"p5": 0.0799, "p15": 0.173, "p30": 0.3259}} |
| Z6-CUV-01 | {"lignes_entrainement": 259200, "lignes_validation": 86400, "flux_foret": 281736, "exemples_scenarios": 188913, "sequences_lstm": 254555, "variables": 28, "poids_fusion": [0.0, 0.0, 1.0], "duree_s": 110.1, "seuils": {"p5": 0.1348, "p15": 0.3934, "p30": 0.3412}} |
| Z6-RES-01 | {"lignes_entrainement": 259200, "lignes_validation": 86400, "flux_foret": 318216, "exemples_scenarios": 230535, "sequences_lstm": 255007, "variables": 22, "poids_fusion": [0.0, 0.125, 0.875], "duree_s": 103.6, "seuils": {"p5": 0.1577, "p15": 0.3582, "p30": 0.1789}} |
| Z6-PCI-01 | {"lignes_entrainement": 259200, "lignes_validation": 86400, "flux_foret": 346740, "exemples_scenarios": 263826, "sequences_lstm": 256138, "variables": 38, "poids_fusion": [0.0, 0.0, 1.0], "duree_s": 113.7, "seuils": {"p5": 0.1231, "p15": 0.1932, "p30": 0.1398}} |
| Z7-CMP-01 | {"lignes_entrainement": 259200, "lignes_validation": 86400, "flux_foret": 199485, "exemples_scenarios": 90798, "sequences_lstm": 254559, "variables": 38, "poids_fusion": [0.013, 0.136, 0.851], "duree_s": 94.7, "seuils": {"p5": 0.0729, "p15": 0.2128, "p30": 0.4926}} |

Ces résultats proviennent du jumeau numérique : ils mesurent la cohérence de la chaîne, pas sa justesse sur une installation réelle (phase 6 : essai en mode observation sur équipement pilote).
