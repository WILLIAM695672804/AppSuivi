# Projet SASI — IA version 0 : résultats sur Site pilote — brasserie

Date : 23/11/2026 23:59

## Méthode

Un modèle par famille apprend la température normale de chaque équipement à partir de son contexte (charge, marche/arrêt, ambiance, temps depuis le démarrage, heure). Chaque équipement est ensuite calibré sur ses propres mesures. Les écarts persistants déclenchent une alerte (cahier des charges technique, chapitre 6).

- Entraînement : lot A, 14 jours de fonctionnement normal, aucune panne.
- Test : lot B, jamais vu, contenant 60 pannes.

## Erreur de prédiction par famille

| Famille | Erreur moyenne |
|---|---|
| ARM | 0.28 °C |
| CHD | 0.42 °C |
| MOT | 0.28 °C |
| POM | 0.29 °C |
| RES | 0.49 °C |

## Résultats de détection

### Lot B — 60 pannes simulées

- Pannes connues : 60
- Pannes détectées : 60 (**100 %**, objectif ≥ 80 %)
- Alertes émises : 107
- Fausses alertes : 23 (**22 %**, objectif < 10 %)
- Délai médian de détection : 27 min

## Détail par panne

| Panne | Équipement | Type | Détectée | Délai | Cause probable à l'ouverture |
|---|---|---|---|---|---|
| P-01 | Z6-CUV-01 | colmatage_filtre | oui | 91 min | colmatage_filtre (87 %) |
| P-02 | Z4-ARM-01-C | point_chaud_phase | oui | 130 min | point_chaud_phase (100 %) |
| P-03 | Z3-PTR-01 | friction_roulement | oui | 64 min | derive_lente (48 %) |
| P-04 | Z5-ETQ-01 | derive_lente | oui | 26 min | derive_lente (51 %) |
| P-05 | Z6-RES-01 | chauffe_a_vide | oui | 2 min | chauffe_a_vide (100 %) |
| P-06 | Z5-ETQ-01 | derive_lente | oui | 23 min | montee_brutale (100 %) |
| P-07 | Z5-CNV-01 | montee_brutale | oui | 7 min | montee_brutale (55 %) |
| P-08 | Z2-CHE-01 | colmatage_filtre | oui | 230 min | colmatage_filtre (41 %) |
| P-09 | Z3-GFG-01 | derive_froid | oui | 68 min | derive_froid (100 %) |
| P-10 | Z4-CHV-01 | defaut_refroidissement | oui | 14 min | indeterminee (36 %) |
| P-11 | Z1-ELV-01 | montee_brutale | oui | 6 min | montee_brutale (68 %) |
| P-12 | Z4-CHV-01 | surchauffe_bruleur | oui | 27 min | indeterminee (34 %) |
| P-13 | Z5-CNV-01 | montee_brutale | oui | 6 min | montee_brutale (54 %) |
| P-14 | Z5-PAS-01 | surchauffe_bruleur | oui | 9 min | indeterminee (34 %) |
| P-15 | Z3-GFG-01 | derive_froid | oui | 66 min | derive_froid (100 %) |
| P-16 | Z4-ARM-01-C | point_chaud_phase | oui | 97 min | point_chaud_phase (100 %) |
| P-17 | Z6-CUV-01 | colmatage_filtre | oui | 100 min | colmatage_filtre (77 %) |
| P-18 | Z1-ELV-01 | friction_roulement | oui | 63 min | derive_lente (67 %) |
| P-19 | Z1-MOU-01 | derive_lente | oui | 22 min | derive_lente (65 %) |
| P-20 | Z5-ETQ-01 | montee_brutale | oui | 6 min | montee_brutale (87 %) |
| P-21 | Z5-PAS-01 | surchauffe_bruleur | oui | 8 min | indeterminee (34 %) |
| P-22 | Z6-CUV-01 | surchauffe_bruleur | oui | 8 min | indeterminee (35 %) |
| P-23 | Z6-CUV-01 | rupture_calorifuge | oui | 4 min | defaut_refroidissement (50 %) |
| P-24 | Z4-CHV-01 | rupture_calorifuge | oui | 54 min | indeterminee (36 %) |
| P-25 | Z6-CUV-01 | colmatage_filtre | oui | 96 min | colmatage_filtre (85 %) |
| P-26 | Z1-ELV-01 | derive_lente | oui | 24 min | derive_lente (64 %) |
| P-27 | Z4-ARM-01-C | point_chaud_phase | oui | 128 min | point_chaud_phase (100 %) |
| P-28 | Z4-ARM-01-B | point_chaud_phase | oui | 98 min | point_chaud_phase (100 %) |
| P-29 | Z3-GFG-01 | derive_froid | oui | 78 min | derive_froid (100 %) |
| P-30 | Z4-ARM-01-A | point_chaud_phase | oui | 109 min | point_chaud_phase (100 %) |
| P-31 | Z6-CUV-01 | defaut_refroidissement | oui | 14 min | indeterminee (34 %) |
| P-32 | Z5-PAS-01 | rupture_calorifuge | oui | 6 min | indeterminee (34 %) |
| P-33 | Z7-CMP-01 | derive_lente | oui | 25 min | derive_lente (80 %) |
| P-34 | Z1-VIS-01 | montee_brutale | oui | 7 min | montee_brutale (69 %) |
| P-35 | Z6-PCI-01 | defaut_refroidissement | oui | 3 min | defaut_refroidissement (89 %) |
| P-36 | Z1-MOU-01 | derive_lente | oui | 21 min | derive_lente (73 %) |
| P-37 | Z1-VIS-01 | friction_roulement | oui | 55 min | derive_lente (68 %) |
| P-38 | Z4-ARM-01-B | point_chaud_phase | oui | 98 min | point_chaud_phase (100 %) |
| P-39 | Z6-PCI-01 | derive_lente | oui | 28 min | derive_lente (48 %) |
| P-40 | Z7-CMP-01 | defaut_refroidissement | oui | 3 min | defaut_refroidissement (90 %) |
| P-41 | Z6-RES-01 | chauffe_a_vide | oui | 2 min | chauffe_a_vide (100 %) |
| P-42 | Z4-CHV-01 | surchauffe_bruleur | oui | 14 min | indeterminee (34 %) |
| P-43 | Z2-CHE-01 | rupture_calorifuge | oui | 17 min | indeterminee (36 %) |
| P-44 | Z5-CNV-01 | friction_roulement | oui | 58 min | friction_roulement (52 %) |
| P-45 | Z6-PCI-01 | friction_roulement | oui | 63 min | derive_lente (48 %) |
| P-46 | Z4-CHV-01 | defaut_refroidissement | oui | 14 min | indeterminee (33 %) |
| P-47 | Z3-PTR-01 | derive_lente | oui | 31 min | derive_lente (52 %) |
| P-48 | Z1-MOU-01 | montee_brutale | oui | 6 min | montee_brutale (90 %) |
| P-49 | Z2-CHE-01 | colmatage_filtre | oui | 257 min | indeterminee (35 %) |
| P-50 | Z6-RES-01 | chauffe_a_vide | oui | 2 min | chauffe_a_vide (100 %) |
| P-51 | Z3-PTR-01 | derive_lente | oui | 36 min | friction_roulement (46 %) |
| P-52 | Z6-RES-01 | chauffe_a_vide | oui | 2 min | chauffe_a_vide (100 %) |
| P-53 | Z1-VIS-01 | derive_lente | oui | 29 min | derive_lente (67 %) |
| P-54 | Z4-ARM-01-B | point_chaud_phase | oui | 96 min | point_chaud_phase (100 %) |
| P-55 | Z3-GFG-01 | derive_froid | oui | 80 min | derive_froid (100 %) |
| P-56 | Z4-ARM-01-A | point_chaud_phase | oui | 162 min | point_chaud_phase (100 %) |
| P-57 | Z4-ARM-01-A | point_chaud_phase | oui | 113 min | point_chaud_phase (100 %) |
| P-58 | Z7-CMP-01 | derive_lente | oui | 21 min | derive_lente (64 %) |
| P-59 | Z3-GFG-01 | derive_froid | oui | 75 min | derive_froid (100 %) |
| P-60 | Z6-RES-01 | chauffe_a_vide | oui | 2 min | chauffe_a_vide (100 %) |

## Seuils conformes par zone (I-01)

Objectif : 1 fausse(s) alerte(s) par semaine et par zone, estimé sur la fin du lot A.

| Zone | Seuil de surveillance | Facteur | Épisodes de calibrage | Taux estimé / semaine | Statut |
|---|---|---|---|---|---|
| 1 | 1.50 | 0.50 | 0 | 0.86 | tenu |
| 2 | 4.50 | 1.50 | 6 | 0.86 | inatteignable |
| 3 | 2.08 | 0.69 | 3 | 0.86 | tenu |
| 4 | 4.50 | 1.50 | 11 | 0.86 | inatteignable |
| 5 | 1.65 | 0.55 | 2 | 0.86 | tenu |
| 6 | 1.60 | 0.53 | 6 | 0.86 | tenu |
| 7 | 1.50 | 0.50 | 1 | 0.86 | tenu |

## Cause probable (I-02)

- Pannes détectées dont la cause a été proposée : 60
- Cause juste : 41 ; indéterminée : 12
- La bibliothèque reprend les signatures du simulateur : ce chiffre mesure la cohérence de la méthode, pas sa justesse sur le terrain.

## Exemples d'alertes expliquées

**URGENCE — Z6-CUV-01**

- Raison : La cuve de nettoyage est 31.0 °C plus chaud que d'habitude (58.4 °C mesurés pour 27.4 °C attendus) pour une ambiance de 27.3 °C et la température monte encore de 0.06 °C par minute depuis 4 h 46.
- Facteur : la charge des 30 dernières minutes diminue la température attendue de 18.2 °C
- Facteur : le temps écoulé depuis l'arrêt diminue la température attendue de 10.3 °C
- Facteur : la chaleur ambiante diminue la température attendue de 10.2 °C
- Action conseillée : Contrôler le brûleur ou la régulation ; vérifier l'isolation et l'évacuation des fumées.

**URGENCE — Z4-ARM-01-C**

- Raison : La phase C de l'armoire est 13.2 °C plus chaud que d'habitude (47.8 °C mesurés pour 34.6 °C attendus) pour une ambiance de 33.5 °C depuis 4 h 14.
- Facteur : la chaleur ambiante augmente la température attendue de 0.6 °C
- Facteur : l'heure de la journée augmente la température attendue de 0.6 °C
- Facteur : le refroidissement en cours augmente la température attendue de 0.3 °C
- Action conseillée : Vérifier la ventilation de l'armoire et la charge des départs.

**URGENCE — Z3-PTR-01**

- Raison : La pompe de transfert est 54.3 °C plus chaud que d'habitude (109.9 °C mesurés pour 55.6 °C attendus) pour une charge de 84 % et une ambiance de 15.2 °C et la température monte encore de 0.44 °C par minute depuis 3 h 01.
- Facteur : le bas de la plage normale de l'équipement augmente la température attendue de 18.1 °C
- Facteur : le temps écoulé depuis l'arrêt augmente la température attendue de 10.4 °C
- Facteur : le temps écoulé depuis le démarrage augmente la température attendue de 2.8 °C
- Action conseillée : Vérifier la ventilation, les filtres et les roulements ; contrôler le niveau d'huile.


## Limites

- Les données sont simulées par nos soins : elles suivent nos propres hypothèses.
- Un bon résultat prouve que la chaîne fonctionne, pas que l'IA réussira sur site.
- Étape suivante : rejouer cette évaluation sur les lots livrés par le jumeau numérique, puis sur les mesures d'un site réel.
