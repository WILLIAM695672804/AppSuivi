# Rapport d'évolution — Site pilote — brasserie, génération 1, IA de température

Champion : **v22** · challenger : **v23** · 2026-12-30T21:36:38

## Verdict : REFUSÉE

- T-B : fausses alertes en hausse significative : 23 → 55 (p = 0.000)
- T-C : fausses alertes en hausse significative : 31 → 65 (p = 0.001)
- examen neuf : fausses alertes en hausse significative : 32 → 62 (p = 0.003)

## Examens

| Examen | Nature | Événements | Détectés (champion → challenger) | Délai médian | Fausses alertes | Régressions |
|---|---|---:|---:|---:|---:|---|
| T-B | fige | 60 | 60 → 60 | 27 min → 25 min | 23 → 55 | fausses alertes en hausse significative : 23 → 55 (p = 0.000) |
| T-C | fige | 60 | 60 → 60 | 25 min → 24 min | 31 → 65 | fausses alertes en hausse significative : 31 → 65 (p = 0.001) |
| T-E1 | neuf | 60 | 60 → 60 | 30 min → 25 min | 32 → 62 | fausses alertes en hausse significative : 32 → 62 (p = 0.003) |

## Fausses alertes par zone

### T-B

| Zone | Champion | Challenger | Écart | Équipements les plus touchés (challenger) |
|---|---:|---:|---:|---|
| 1 | 18 | 21 | +3 | Z1-MOU-01 (18), Z1-ELV-01 (3) |
| 4 | 0 | 4 | +4 | Z4-CHV-01 (3), Z4-ARM-01-C (1) |
| 5 | 2 | 1 | -1 | Z5-PAS-01 (1) |
| 6 | 3 | 29 | +26 | Z6-RES-01 (26), Z6-PCI-01 (3) |
| **Total** | **23** | **55** | **+32** | |

### T-C

| Zone | Champion | Challenger | Écart | Équipements les plus touchés (challenger) |
|---|---:|---:|---:|---|
| 1 | 27 | 28 | +1 | Z1-MOU-01 (26), Z1-VIS-01 (1), Z1-ELV-01 (1) |
| 4 | 1 | 3 | +2 | Z4-CHV-01 (2), Z4-ARM-01-B (1) |
| 5 | 2 | 4 | +2 | Z5-PAS-01 (4) |
| 6 | 1 | 30 | +29 | Z6-RES-01 (28), Z6-PCI-01 (2) |
| **Total** | **31** | **65** | **+34** | |

### T-E1

| Zone | Champion | Challenger | Écart | Équipements les plus touchés (challenger) |
|---|---:|---:|---:|---|
| 1 | 20 | 22 | +2 | Z1-MOU-01 (20), Z1-VIS-01 (1), Z1-ELV-01 (1) |
| 2 | 1 | 1 | +0 | Z2-CHE-01 (1) |
| 4 | 5 | 9 | +4 | Z4-CHV-01 (5), Z4-ARM-01-C (2), Z4-ARM-01-B (1) |
| 5 | 5 | 4 | -1 | Z5-PAS-01 (4) |
| 6 | 1 | 26 | +25 | Z6-RES-01 (26) |
| **Total** | **32** | **62** | **+30** | |

## Évolution du raisonnement, décision par décision

### T-B (28 décision(s) modifiée(s))

- P-01 (Z6-CUV-01) : délai +91 → +77 min
- P-03 (Z3-PTR-01) : délai +64 → +54 min
- P-08 (Z2-CHE-01) : niveau inspection → urgence, cause colmatage_filtre → ambigue, délai +230 → +173 min
- P-09 (Z3-GFG-01) : délai +68 → +53 min
- P-10 (Z4-CHV-01) : délai +14 → +8 min
- P-12 (Z4-CHV-01) : niveau inspection → urgence, délai +27 → +19 min
- P-15 (Z3-GFG-01) : délai +66 → +51 min
- P-17 (Z6-CUV-01) : délai +100 → +90 min
- P-18 (Z1-ELV-01) : délai +63 → +74 min
- P-24 (Z4-CHV-01) : niveau surveillance → inspection, délai +54 → +15 min
- P-25 (Z6-CUV-01) : délai +96 → +83 min
- P-26 (Z1-ELV-01) : délai +24 → +35 min
- P-28 (Z4-ARM-01-B) : délai +98 → +120 min
- P-29 (Z3-GFG-01) : délai +78 → +56 min
- P-31 (Z6-CUV-01) : délai +14 → +7 min
- P-38 (Z4-ARM-01-B) : délai +98 → +112 min
- P-39 (Z6-PCI-01) : délai +28 → +19 min
- P-43 (Z2-CHE-01) : niveau inspection → urgence, délai +17 → +6 min
- P-45 (Z6-PCI-01) : délai +63 → +48 min
- P-46 (Z4-CHV-01) : niveau surveillance → urgence, délai +14 → +9 min
- P-47 (Z3-PTR-01) : délai +31 → +25 min
- P-49 (Z2-CHE-01) : niveau inspection → urgence, cause indeterminee → ambigue, délai +257 → +189 min
- P-51 (Z3-PTR-01) : délai +36 → +27 min
- P-53 (Z1-VIS-01) : délai +29 → +35 min
- P-54 (Z4-ARM-01-B) : délai +96 → +155 min
- P-55 (Z3-GFG-01) : délai +80 → +65 min
- P-56 (Z4-ARM-01-A) : délai +162 → +151 min
- P-59 (Z3-GFG-01) : délai +75 → +58 min

### T-C (23 décision(s) modifiée(s))

- P-01 (Z6-CUV-01) : délai +91 → +79 min
- P-08 (Z2-CHE-01) : niveau inspection → urgence, cause colmatage_filtre → ambigue, délai +230 → +176 min
- P-09 (Z3-GFG-01) : délai +69 → +55 min
- P-10 (Z4-CHV-01) : délai +14 → +9 min
- P-15 (Z3-GFG-01) : délai +71 → +55 min
- P-17 (Z6-CUV-01) : délai +102 → +87 min
- P-18 (Z1-ELV-01) : délai +60 → +72 min
- P-25 (Z6-CUV-01) : cause ambigue → colmatage_filtre, délai +98 → +87 min
- P-26 (Z1-ELV-01) : délai +26 → +34 min
- P-28 (Z4-ARM-01-B) : délai +99 → +119 min
- P-29 (Z3-GFG-01) : délai +85 → +59 min
- P-38 (Z4-ARM-01-B) : délai +99 → +150 min
- P-39 (Z6-PCI-01) : délai +27 → +19 min
- P-43 (Z2-CHE-01) : niveau inspection → urgence, délai +16 → +10 min
- P-45 (Z6-PCI-01) : délai +60 → +50 min
- P-46 (Z4-CHV-01) : délai +15 → +8 min
- P-49 (Z2-CHE-01) : niveau inspection → urgence, cause colmatage_filtre → ambigue, délai +251 → +198 min
- P-51 (Z3-PTR-01) : délai +32 → +26 min
- P-53 (Z1-VIS-01) : délai +28 → +36 min
- P-54 (Z4-ARM-01-B) : délai +103 → +110 min
- P-55 (Z3-GFG-01) : délai +77 → +61 min
- P-57 (Z4-ARM-01-A) : délai +126 → +118 min
- P-59 (Z3-GFG-01) : délai +65 → +54 min

### T-E1 (29 décision(s) modifiée(s))

- N1-01 (Z1-VIS-01) : délai +27 → +35 min
- N1-02 (Z1-ELV-01) : délai +62 → +75 min
- N1-03 (Z3-GFG-01) : délai +71 → +54 min
- N1-05 (Z2-CHE-01) : niveau inspection → urgence, cause indeterminee → ambigue, délai +244 → +182 min
- N1-10 (Z6-PCI-01) : délai +30 → +20 min
- N1-11 (Z4-ARM-01-B) : délai +110 → +164 min
- N1-13 (Z4-CHV-01) : niveau surveillance → urgence, délai +29 → +20 min
- N1-14 (Z6-PCI-01) : délai +24 → +17 min
- N1-15 (Z6-PCI-01) : délai +27 → +19 min
- N1-16 (Z6-PCI-01) : délai +62 → +51 min
- N1-19 (Z3-GFG-01) : délai +91 → +61 min
- N1-22 (Z4-ARM-01-B) : délai +100 → +113 min
- N1-23 (Z1-MOU-01) : délai +28 → +34 min
- N1-26 (Z6-CUV-01) : délai +89 → +70 min
- N1-29 (Z4-ARM-01-B) : délai +86 → +133 min
- N1-31 (Z3-GFG-01) : délai +67 → +48 min
- N1-32 (Z1-ELV-01) : délai +28 → +41 min
- N1-33 (Z4-CHV-01) : niveau surveillance → urgence, délai +33 → +22 min
- N1-36 (Z4-CHV-01) : délai +39 → +8 min
- N1-38 (Z6-PCI-01) : délai +61 → +48 min
- N1-40 (Z6-CUV-01) : délai +96 → +86 min
- N1-41 (Z4-CHV-01) : délai +75 → +22 min
- N1-44 (Z6-CUV-01) : délai +107 → +86 min
- N1-45 (Z2-CHE-01) : niveau surveillance → urgence, délai +259 → +198 min
- N1-47 (Z4-ARM-01-A) : délai +97 → +87 min
- N1-49 (Z1-ELV-01) : délai +31 → +41 min
- N1-52 (Z3-PTR-01) : délai +40 → +29 min
- N1-56 (Z1-ELV-01) : délai +28 → +37 min
- N1-58 (Z4-ARM-01-C) : délai +144 → +128 min

## Tests statistiques (examen neuf)

- Détection : 0 gagnée(s), 0 perdue(s), p = 1.000
- Délai : 24 plus tôt, 13 plus tard, p = 0.099
- Fausses alertes : 32 → 62, p = 0.003

La mise en service reste une décision de l'administrateur : `./venv/bin/python outils/generations.py promouvoir 1`.
