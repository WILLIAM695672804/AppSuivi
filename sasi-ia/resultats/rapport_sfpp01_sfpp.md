# Rapport SFPP — Démonstrateur SFPP — trois équipements pilotes

Campagnes : 10 × 30 jours (jumeau numérique, graine 100). Découpage par campagne : entraînement C01, C02, C03, C04, C05, C06 ; validation C07, C08 ; test C09, C10.

Seuils d'alerte choisis sur la validation : le plus haut qui anticipe chaque inflammation de la validation (sensibilité visée par événement : 95 %). Toutes les valeurs ci-dessous sont mesurées sur le test indépendant.

## Prédiction du départ de feu (par minute)

| Équipement | Horizon | Sensibilité | Précision | F1 | PR-AUC | Brier | Positifs |
|---|---|---|---|---|---|---|---|
| Z1-TGBT-01 | 5 min | 80.0 % | 6.2 % | 11.6 % | 0.067 | 0.0007 | 60 |
| Z1-TGBT-01 | 15 min | 52.5 % | 13.4 % | 21.3 % | 0.148 | 0.0018 | 160 |
| Z1-TGBT-01 | 30 min | 53.9 % | 23.1 % | 32.3 % | 0.265 | 0.0031 | 310 |
| Z2-MOT-01 | 5 min | 96.4 % | 10.1 % | 18.3 % | 0.159 | 0.0003 | 28 |
| Z2-MOT-01 | 15 min | 94.9 % | 26.8 % | 41.8 % | 0.320 | 0.0007 | 78 |
| Z2-MOT-01 | 30 min | 98.0 % | 40.8 % | 57.6 % | 0.581 | 0.0012 | 153 |
| Z3-SIL-01 | 5 min | 100.0 % | 1.2 % | 2.3 % | 0.014 | 0.0002 | 18 |
| Z3-SIL-01 | 15 min | 100.0 % | 3.2 % | 6.2 % | 0.034 | 0.0006 | 48 |
| Z3-SIL-01 | 30 min | 100.0 % | 6.2 % | 11.6 % | 0.060 | 0.0011 | 93 |

## Par événement (alerte : P30 au-dessus de son seuil)

| Équipement | Événements | Anticipés | Délai médian | Fausses alertes / semaine |
|---|---|---|---|---|
| Z1-TGBT-01 | 10 | 7 | 32 min | 0.70 |
| Z2-MOT-01 | 5 | 5 | 48 min | 0.35 |
| Z3-SIL-01 | 3 | 3 | 34 min | 0.23 |

## Modules et références

| Équipement | Classes C0–C3 (F1 macro) : forêt adaptative | XGBoost | Anomalie (PR-AUC) : autoencodeur | Isolation Forest | Scénario juste (C2) | Disponibilité |
|---|---|---|---|---|---|---|
| Z1-TGBT-01 | 80.3 % | 86.8 % | 0.557 | 0.482 | 98.2 % | 99.4 % |
| Z2-MOT-01 | 65.5 % | 74.1 % | 0.757 | 0.759 | 79.8 % | 99.7 % |
| Z3-SIL-01 | 74.3 % | 99.1 % | 0.962 | 0.935 | 100.0 % | 100.0 % |

## Objectifs de recherche du document

| Équipement | Sensibilité ≥ 95 % | Précision ≥ 85 % | F1 ≥ 90 % | Disponibilité ≥ 99 % |
|---|---|---|---|---|
| Z1-TGBT-01 (P15) | non | non | non | oui |
| Z2-MOT-01 (P15) | non | non | non | oui |
| Z3-SIL-01 (P15) | oui | non | non | oui |

## Apprentissage

| Équipement | Détails |
|---|---|
| Z1-TGBT-01 | {"lignes_entrainement": 259200, "lignes_validation": 86400, "flux_foret": 178284, "exemples_scenarios": 69723, "sequences_lstm": 254100, "variables": 34, "poids_fusion": [0.0, 0.152, 0.848], "duree_s": 105.5, "seuils": {"p5": 0.0354, "p15": 0.0806, "p30": 0.1393}} |
| Z2-MOT-01 | {"lignes_entrainement": 259200, "lignes_validation": 86400, "flux_foret": 346803, "exemples_scenarios": 268791, "sequences_lstm": 253350, "variables": 43, "poids_fusion": [0.004, 0.043, 0.953], "duree_s": 123.8, "seuils": {"p5": 0.0701, "p15": 0.1769, "p30": 0.227}} |
| Z3-SIL-01 | {"lignes_entrainement": 259200, "lignes_validation": 86400, "flux_foret": 404109, "exemples_scenarios": 292608, "sequences_lstm": 71100, "variables": 33, "poids_fusion": [0.0, 0.0, 1.0], "duree_s": 69.9, "seuils": {"p5": 0.0033, "p15": 0.007, "p30": 0.0143}} |

Ces résultats proviennent du jumeau numérique : ils mesurent la cohérence de la chaîne, pas sa justesse sur une installation réelle (phase 6 : essai en mode observation sur équipement pilote).
