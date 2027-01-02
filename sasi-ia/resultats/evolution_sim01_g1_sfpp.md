# Rapport d'évolution — Site pilote — brasserie, génération 1, moteur prédictif

Champion : **v1** · challenger : **v2** · 2026-12-30T21:36:38

## Verdict : ÉQUIVALENTE (non promue par défaut)

- aucune régression, mais aucun gain démontré sur l'examen neuf

## Examens

| Examen | Nature | Événements | Détectés (champion → challenger) | Délai médian | Fausses alertes | Régressions |
|---|---|---:|---:|---:|---:|---|
| S-g0 | fige | 120 | 110 → 116 | 32 min → 33 min | 43 → 50 | aucune |
| S-g1 | neuf | 56 | 52 → 56 | 32 min → 34 min | 22 → 23 | aucune |

## Fausses alertes par zone

### S-g0

| Zone | Champion | Challenger | Écart | Équipements les plus touchés (challenger) |
|---|---:|---:|---:|---|
| 1 | 2 | 2 | +0 | Z1-VIS-01 (1), Z1-ELV-01 (1) |
| 2 | 5 | 5 | +0 | Z2-CHE-01 (5) |
| 3 | 0 | 5 | +5 | Z3-PTR-01 (5) |
| 4 | 11 | 10 | -1 | Z4-CHV-01 (7), Z4-ARM-01-B (2), Z4-ARM-01-C (1) |
| 5 | 5 | 11 | +6 | Z5-PAS-01 (8), Z5-CNV-01 (3) |
| 6 | 20 | 17 | -3 | Z6-CUV-01 (11), Z6-PCI-01 (5), Z6-RES-01 (1) |
| **Total** | **43** | **50** | **+7** | |

### S-g1

| Zone | Champion | Challenger | Écart | Équipements les plus touchés (challenger) |
|---|---:|---:|---:|---|
| 1 | 4 | 4 | +0 | Z1-VIS-01 (2), Z1-MOU-01 (1), Z1-ELV-01 (1) |
| 2 | 3 | 3 | +0 | Z2-CHE-01 (3) |
| 3 | 0 | 3 | +3 | Z3-PTR-01 (2), Z3-GFG-01 (1) |
| 4 | 4 | 3 | -1 | Z4-CHV-01 (3) |
| 5 | 1 | 1 | +0 | Z5-PAS-01 (1) |
| 6 | 10 | 9 | -1 | Z6-CUV-01 (5), Z6-PCI-01 (4) |
| **Total** | **22** | **23** | **+1** | |

## Évolution du raisonnement, décision par décision

### S-g0 (56 décision(s) modifiée(s))

- C09/Z1-ELV-01/1789041520 (Z1-ELV-01) : manquée
- C09/Z1-ELV-01/1789803720 (Z1-ELV-01) : délai +30 → +18 min
- C09/Z1-ELV-01/1790578490 (Z1-ELV-01) : délai +40 → +100 min
- C09/Z1-MOU-01/1789203760 (Z1-MOU-01) : délai +1297 → +67 min
- C09/Z1-MOU-01/1790235320 (Z1-MOU-01) : délai +1122 → +35 min
- C09/Z1-MOU-01/1790677220 (Z1-MOU-01) : délai +39 → +32 min
- C09/Z1-VIS-01/1788519280 (Z1-VIS-01) : délai +61 → +47 min
- C09/Z1-VIS-01/1789817520 (Z1-VIS-01) : délai +146 → +112 min
- C09/Z3-GFG-01/1788969630 (Z3-GFG-01) : détectée
- C09/Z3-PTR-01/1789202800 (Z3-PTR-01) : délai +30 → +60 min
- C09/Z3-PTR-01/1790254960 (Z3-PTR-01) : délai +26 → +124 min
- C09/Z3-PTR-01/1790677330 (Z3-PTR-01) : délai +29 → +55 min
- C09/Z4-ARM-01-B/1788873970 (Z4-ARM-01-B) : délai +43 → +36 min
- C09/Z4-CHV-01/1789707220 (Z4-CHV-01) : délai +494 → +53 min
- C09/Z5-CNV-01/1789107790 (Z5-CNV-01) : délai +27 → +16 min
- C09/Z5-CNV-01/1789481040 (Z5-CNV-01) : délai +29 → +146 min
- C09/Z5-ETQ-01/1789150650 (Z5-ETQ-01) : délai +26 → +344 min
- C09/Z5-ETQ-01/1789980320 (Z5-ETQ-01) : détectée
- C09/Z5-ETQ-01/1790274200 (Z5-ETQ-01) : délai +34 → +85 min
- C09/Z5-PAS-01/1788521080 (Z5-PAS-01) : détectée
- C09/Z5-PAS-01/1788845730 (Z5-PAS-01) : délai +30 → +618 min
- C09/Z5-PAS-01/1789103430 (Z5-PAS-01) : délai +510 → +522 min
- C09/Z5-PAS-01/1789408280 (Z5-PAS-01) : détectée
- C09/Z6-CUV-01/1788558700 (Z6-CUV-01) : délai +39 → +29 min
- C09/Z6-CUV-01/1790716380 (Z6-CUV-01) : délai +1363 → +13 min
- C09/Z6-PCI-01/1788816040 (Z6-PCI-01) : délai +45 → +33 min
- C09/Z6-RES-01/1790285980 (Z6-RES-01) : délai +2 → +26 min
- C10/Z1-ELV-01/1791366160 (Z1-ELV-01) : délai +35 → +44 min
- C10/Z1-ELV-01/1792488320 (Z1-ELV-01) : délai +57 → +162 min
- C10/Z1-ELV-01/1793189150 (Z1-ELV-01) : manquée
- C10/Z1-MOU-01/1791456890 (Z1-MOU-01) : délai +85 → +46 min
- C10/Z1-MOU-01/1792758070 (Z1-MOU-01) : délai +87 → +46 min
- C10/Z1-MOU-01/1793103530 (Z1-MOU-01) : délai +49 → +39 min
- C10/Z1-VIS-01/1791973200 (Z1-VIS-01) : délai +93 → +74 min
- C10/Z3-GFG-01/1793014270 (Z3-GFG-01) : détectée
- C10/Z3-GFG-01/1793210170 (Z3-GFG-01) : détectée
- C10/Z3-PTR-01/1791627890 (Z3-PTR-01) : délai +29 → +54 min
- C10/Z3-PTR-01/1791971730 (Z3-PTR-01) : délai +22 → +106 min
- C10/Z3-PTR-01/1793005400 (Z3-PTR-01) : délai +40 → +168 min
- C10/Z4-ARM-01-C/1791012500 (Z4-ARM-01-C) : délai +43 → +38 min
- C10/Z4-CHV-01/1791525820 (Z4-CHV-01) : délai +34 → +29 min
- C10/Z5-CNV-01/1791041590 (Z5-CNV-01) : délai +28 → +118 min
- C10/Z5-CNV-01/1791956670 (Z5-CNV-01) : délai +540 → +836 min
- C10/Z5-CNV-01/1792602470 (Z5-CNV-01) : délai +25 → +74 min
- C10/Z5-CNV-01/1792835730 (Z5-CNV-01) : délai +32 → +44 min
- C10/Z5-ETQ-01/1791468870 (Z5-ETQ-01) : délai +16 → +266 min
- C10/Z5-ETQ-01/1792486190 (Z5-ETQ-01) : délai +40 → +67 min
- C10/Z5-ETQ-01/1793182070 (Z5-ETQ-01) : délai +32 → +44 min
- C10/Z5-PAS-01/1791548140 (Z5-PAS-01) : détectée
- C10/Z5-PAS-01/1792238790 (Z5-PAS-01) : détectée
- C10/Z6-CUV-01/1791064670 (Z6-CUV-01) : délai +26 → +31 min
- C10/Z6-CUV-01/1792099480 (Z6-CUV-01) : délai +25 → +1375 min
- C10/Z6-PCI-01/1791671280 (Z6-PCI-01) : délai +109 → +94 min
- C10/Z6-RES-01/1792620620 (Z6-RES-01) : délai +10 → +70 min
- C10/Z7-CMP-01/1791531640 (Z7-CMP-01) : délai +37 → +23 min
- C10/Z7-CMP-01/1792772860 (Z7-CMP-01) : délai +37 → +31 min

### S-g1 (30 décision(s) modifiée(s))

- C14/Z1-ELV-01/1770104370 (Z1-ELV-01) : délai +26 → +34 min
- C14/Z1-ELV-01/1770805220 (Z1-ELV-01) : délai +23 → +49 min
- C14/Z1-MOU-01/1770632600 (Z1-MOU-01) : délai +64 → +40 min
- C14/Z1-MOU-01/1771402850 (Z1-MOU-01) : délai +1216 → +52 min
- C14/Z1-MOU-01/1772283100 (Z1-MOU-01) : délai +33 → +11 min
- C14/Z1-VIS-01/1771573670 (Z1-VIS-01) : délai +1160 → +1136 min
- C14/Z1-VIS-01/1772446410 (Z1-VIS-01) : délai +44 → +36 min
- C14/Z3-GFG-01/1771720690 (Z3-GFG-01) : délai +30 → +6 min
- C14/Z3-GFG-01/1771932210 (Z3-GFG-01) : détectée
- C14/Z3-PTR-01/1771244970 (Z3-PTR-01) : délai +28 → +70 min
- C14/Z3-PTR-01/1771496710 (Z3-PTR-01) : délai +29 → +55 min
- C14/Z3-PTR-01/1772113150 (Z3-PTR-01) : délai +27 → +115 min
- C14/Z4-ARM-01-C/1771056320 (Z4-ARM-01-C) : délai +44 → +35 min
- C14/Z4-CHV-01/1770640670 (Z4-CHV-01) : délai +28 → +58 min
- C14/Z4-CHV-01/1771825240 (Z4-CHV-01) : délai +36 → +30 min
- C14/Z4-CHV-01/1772100920 (Z4-CHV-01) : délai +52 → +63 min
- C14/Z5-CNV-01/1770288510 (Z5-CNV-01) : délai +36 → +104 min
- C14/Z5-CNV-01/1771073370 (Z5-CNV-01) : délai +40 → +124 min
- C14/Z5-CNV-01/1771949610 (Z5-CNV-01) : délai +30 → +154 min
- C14/Z5-ETQ-01/1770278170 (Z5-ETQ-01) : délai +52 → +73 min
- C14/Z5-PAS-01/1770450520 (Z5-PAS-01) : délai +32 → +54 min
- C14/Z5-PAS-01/1770618510 (Z5-PAS-01) : délai +32 → +44 min
- C14/Z6-CUV-01/1771017580 (Z6-CUV-01) : délai +20 → +1370 min
- C14/Z6-CUV-01/1772316830 (Z6-CUV-01) : délai +21 → +29 min
- C14/Z6-PCI-01/1770155750 (Z6-PCI-01) : détectée
- C14/Z6-PCI-01/1770502750 (Z6-PCI-01) : détectée
- C14/Z6-PCI-01/1771021760 (Z6-PCI-01) : détectée
- C14/Z6-PCI-01/1771881410 (Z6-PCI-01) : délai +37 → +1470 min
- C14/Z6-RES-01/1770498620 (Z6-RES-01) : délai +7 → +21 min
- C14/Z6-RES-01/1772226980 (Z6-RES-01) : délai +10 → +16 min

## Tests statistiques (examen neuf)

- Détection : 4 gagnée(s), 0 perdue(s), p = 0.125
- Délai : 24 plus tôt, 15 plus tard, p = 0.200
- Fausses alertes : 22 → 23, p = 1.000

La mise en service reste une décision de l'administrateur : `./venv/bin/python outils/generations.py promouvoir 1`.
