# Rapport d'évolution — Site pilote — brasserie, génération 2, IA de température

Champion : **v22** · challenger : **v24** · 2026-12-30T21:36:38

## Verdict : ÉQUIVALENTE (non promue par défaut)

- aucune régression, mais aucun gain démontré sur l'examen neuf

## Examens

| Examen | Nature | Événements | Détectés (champion → challenger) | Délai médian | Fausses alertes | Régressions |
|---|---|---:|---:|---:|---:|---|
| T-B | fige | 60 | 60 → 60 | 27 min → 24 min | 23 → 21 | aucune |
| T-C | fige | 60 | 60 → 60 | 25 min → 24 min | 31 → 30 | aucune |
| T-E1 | fige | 60 | 60 → 60 | 30 min → 26 min | 32 → 30 | aucune |
| T-E2 | neuf | 60 | 59 → 60 | 27 min → 26 min | 16 → 18 | aucune |

## Fausses alertes par zone

### T-B

| Zone | Champion | Challenger | Écart | Équipements les plus touchés (challenger) |
|---|---:|---:|---:|---|
| 1 | 18 | 20 | +2 | Z1-MOU-01 (18), Z1-ELV-01 (2) |
| 5 | 2 | 1 | -1 | Z5-PAS-01 (1) |
| 6 | 3 | 0 | -3 | — |
| **Total** | **23** | **21** | **-2** | |

### T-C

| Zone | Champion | Challenger | Écart | Équipements les plus touchés (challenger) |
|---|---:|---:|---:|---|
| 1 | 27 | 27 | +0 | Z1-MOU-01 (26), Z1-VIS-01 (1) |
| 4 | 1 | 1 | +0 | Z4-ARM-01-B (1) |
| 5 | 2 | 2 | +0 | Z5-PAS-01 (2) |
| 6 | 1 | 0 | -1 | — |
| **Total** | **31** | **30** | **-1** | |

### T-E1

| Zone | Champion | Challenger | Écart | Équipements les plus touchés (challenger) |
|---|---:|---:|---:|---|
| 1 | 20 | 20 | +0 | Z1-MOU-01 (20) |
| 2 | 1 | 2 | +1 | Z2-CHE-01 (2) |
| 4 | 5 | 4 | -1 | Z4-ARM-01-A (2), Z4-CHV-01 (1), Z4-ARM-01-B (1) |
| 5 | 5 | 1 | -4 | Z5-PAS-01 (1) |
| 6 | 1 | 3 | +2 | Z6-PCI-01 (2), Z6-RES-01 (1) |
| **Total** | **32** | **30** | **-2** | |

### T-E2

| Zone | Champion | Challenger | Écart | Équipements les plus touchés (challenger) |
|---|---:|---:|---:|---|
| 1 | 11 | 11 | +0 | Z1-MOU-01 (11) |
| 2 | 0 | 2 | +2 | Z2-CHE-01 (2) |
| 4 | 3 | 3 | +0 | Z4-CHV-01 (2), Z4-ARM-01-B (1) |
| 5 | 1 | 1 | +0 | Z5-PAS-01 (1) |
| 6 | 1 | 1 | +0 | Z6-RES-01 (1) |
| **Total** | **16** | **18** | **+2** | |

## Évolution du raisonnement, décision par décision

### T-B (26 décision(s) modifiée(s))

- P-01 (Z6-CUV-01) : délai +91 → +75 min
- P-03 (Z3-PTR-01) : délai +64 → +92 min
- P-08 (Z2-CHE-01) : niveau inspection → urgence, délai +230 → +150 min
- P-09 (Z3-GFG-01) : délai +68 → +134 min
- P-10 (Z4-CHV-01) : délai +14 → +9 min
- P-12 (Z4-CHV-01) : niveau inspection → urgence, délai +27 → +18 min
- P-15 (Z3-GFG-01) : délai +66 → +133 min
- P-17 (Z6-CUV-01) : délai +100 → +86 min
- P-18 (Z1-ELV-01) : délai +63 → +56 min
- P-24 (Z4-CHV-01) : niveau surveillance → inspection, délai +54 → +14 min
- P-25 (Z6-CUV-01) : délai +96 → +83 min
- P-28 (Z4-ARM-01-B) : délai +98 → +113 min
- P-29 (Z3-GFG-01) : délai +78 → +166 min
- P-31 (Z6-CUV-01) : délai +14 → +7 min
- P-38 (Z4-ARM-01-B) : délai +98 → +112 min
- P-39 (Z6-PCI-01) : délai +28 → +16 min
- P-43 (Z2-CHE-01) : niveau inspection → urgence, délai +17 → +6 min
- P-45 (Z6-PCI-01) : délai +63 → +45 min
- P-46 (Z4-CHV-01) : niveau surveillance → urgence, délai +14 → +7 min
- P-47 (Z3-PTR-01) : délai +31 → +57 min
- P-49 (Z2-CHE-01) : niveau inspection → urgence, cause indeterminee → ambigue, délai +257 → +177 min
- P-51 (Z3-PTR-01) : délai +36 → +67 min
- P-54 (Z4-ARM-01-B) : délai +96 → +168 min
- P-55 (Z3-GFG-01) : délai +80 → +153 min
- P-56 (Z4-ARM-01-A) : délai +162 → +151 min
- P-59 (Z3-GFG-01) : délai +75 → +134 min

### T-C (21 décision(s) modifiée(s))

- P-01 (Z6-CUV-01) : délai +91 → +75 min
- P-03 (Z3-PTR-01) : délai +60 → +92 min
- P-08 (Z2-CHE-01) : niveau inspection → urgence, cause colmatage_filtre → ambigue, délai +230 → +152 min
- P-09 (Z3-GFG-01) : délai +69 → +130 min
- P-10 (Z4-CHV-01) : niveau surveillance → urgence, délai +14 → +8 min
- P-15 (Z3-GFG-01) : délai +71 → +130 min
- P-17 (Z6-CUV-01) : délai +102 → +86 min
- P-25 (Z6-CUV-01) : délai +98 → +81 min
- P-28 (Z4-ARM-01-B) : délai +99 → +119 min
- P-29 (Z3-GFG-01) : délai +85 → +166 min
- P-38 (Z4-ARM-01-B) : délai +99 → +161 min
- P-39 (Z6-PCI-01) : délai +27 → +17 min
- P-43 (Z2-CHE-01) : niveau inspection → urgence, délai +16 → +6 min
- P-45 (Z6-PCI-01) : délai +60 → +45 min
- P-46 (Z4-CHV-01) : délai +15 → +7 min
- P-47 (Z3-PTR-01) : délai +30 → +57 min
- P-49 (Z2-CHE-01) : niveau inspection → urgence, cause colmatage_filtre → ambigue, délai +251 → +187 min
- P-51 (Z3-PTR-01) : délai +32 → +70 min
- P-54 (Z4-ARM-01-B) : délai +103 → +110 min
- P-55 (Z3-GFG-01) : délai +77 → +158 min
- P-59 (Z3-GFG-01) : délai +65 → +126 min

### T-E1 (21 décision(s) modifiée(s))

- N1-03 (Z3-GFG-01) : délai +71 → +136 min
- N1-05 (Z2-CHE-01) : niveau inspection → urgence, cause indeterminee → ambigue, délai +244 → +144 min
- N1-10 (Z6-PCI-01) : délai +30 → +18 min
- N1-11 (Z4-ARM-01-B) : délai +110 → +167 min
- N1-13 (Z4-CHV-01) : niveau surveillance → urgence, délai +29 → +19 min
- N1-14 (Z6-PCI-01) : délai +24 → +15 min
- N1-15 (Z6-PCI-01) : délai +27 → +17 min
- N1-16 (Z6-PCI-01) : délai +62 → +43 min
- N1-19 (Z3-GFG-01) : délai +91 → +182 min
- N1-22 (Z4-ARM-01-B) : délai +100 → +113 min
- N1-26 (Z6-CUV-01) : délai +89 → +70 min
- N1-28 (Z4-ARM-01-C) : délai +110 → +122 min
- N1-29 (Z4-ARM-01-B) : délai +86 → +142 min
- N1-31 (Z3-GFG-01) : délai +67 → +119 min
- N1-33 (Z4-CHV-01) : niveau surveillance → urgence, délai +33 → +20 min
- N1-38 (Z6-PCI-01) : délai +61 → +44 min
- N1-40 (Z6-CUV-01) : délai +96 → +82 min
- N1-41 (Z4-CHV-01) : délai +75 → +20 min
- N1-44 (Z6-CUV-01) : cause ambigue → colmatage_filtre, délai +107 → +86 min
- N1-45 (Z2-CHE-01) : niveau surveillance → urgence, cause colmatage_filtre → ambigue, délai +259 → +171 min
- N1-52 (Z3-PTR-01) : délai +40 → +82 min

### T-E2 (19 décision(s) modifiée(s))

- N2-02 (Z2-CHE-01) : niveau inspection → urgence, délai +19 → +8 min
- N2-04 (Z6-PCI-01) : délai +63 → +48 min
- N2-08 (Z1-VIS-01) : délai +65 → +60 min
- N2-14 (Z4-CHV-01) : niveau surveillance → urgence, délai +31 → +19 min
- N2-17 (Z6-CUV-01) : cause ambigue → colmatage_filtre, délai +100 → +87 min
- N2-19 (Z1-ELV-01) : délai +33 → +21 min
- N2-20 (Z2-CHE-01) : cause colmatage_filtre → ambigue, délai +152 → +146 min
- N2-23 (Z2-CHE-01) : détectée
- N2-26 (Z2-CHE-01) : niveau surveillance → urgence, délai +238 → +159 min
- N2-27 (Z2-CHE-01) : niveau surveillance → urgence, délai +257 → +152 min
- N2-31 (Z4-CHV-01) : niveau inspection → urgence
- N2-34 (Z3-GFG-01) : délai +70 → +127 min
- N2-39 (Z4-ARM-01-B) : délai +84 → +141 min
- N2-42 (Z3-GFG-01) : délai +76 → +149 min
- N2-45 (Z3-PTR-01) : délai +30 → +60 min
- N2-46 (Z3-GFG-01) : délai +62 → +119 min
- N2-47 (Z3-PTR-01) : délai +69 → +100 min
- N2-52 (Z6-PCI-01) : délai +24 → +15 min
- N2-54 (Z6-CUV-01) : délai +111 → +80 min

## Tests statistiques (examen neuf)

- Détection : 1 gagnée(s), 0 perdue(s), p = 1.000
- Délai : 20 plus tôt, 9 plus tard, p = 0.061
- Fausses alertes : 16 → 18, p = 0.864

La mise en service reste une décision de l'administrateur : `./venv/bin/python outils/generations.py promouvoir 2`.
