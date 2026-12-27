# Jumeau numérique sous Blender — banc d'essai de SASI

Maquette 3D du site pilote SIM01 (brasserie), sur laquelle on lance un
scénario de panne et on regarde SASI le détecter, l'expliquer, puis on compare
son diagnostic à la solution de référence.

| Fichier | Rôle |
|---|---|
| `construire_usine.py` | Construit la maquette (`usine_SIM01.blend`) et la liste de ses objets (`usine_SIM01.objets.json`) |
| `scenarios/*.json` | Les scénarios : pannes, animations, solution de référence |
| `scenarios.py` | Lit, contrôle et déroule un scénario ; compare les alertes de SASI à la solution |
| `extension_sasi.py` | Extension Blender : panneau « SASI », liaison MQTT, couleurs, températures |
| `animations.py` | Effets visuels (vibration, vapeur, fumée, gaz, niveau, bourrage, étincelles, flammes), halo d'échauffement, vue thermique |
| `apercus_animations.py` | Une image par animation et par vue thermique, sans écran |
| `finition_realiste.py` | Version « vitrine » de la maquette, pour les présentations (Cycles) |
| `importer_modeles.py`, `modeles_3d/` | Remplace la géométrie par des modèles 3D publiés, alignés sur les notices des constructeurs (voir `modeles_3d/README.md`) |

## Lancer

En une commande, depuis `sasi-ia/` (démarre SASI, ouvre Blender, arrête SASI
à la fermeture) :

```bash
jumeau_blender/lancer_jumeau.sh              # SASI en direct
jumeau_blender/lancer_jumeau.sh --sans-sasi  # maquette seule
jumeau_blender/lancer_jumeau.sh --vitrine    # version réaliste
```

Sous Windows (PowerShell, depuis `sasi-ia\`, non essayé à ce jour) :

```powershell
powershell -ExecutionPolicy Bypass -File jumeau_blender\lancer_jumeau.ps1 [-SansSasi] [-Vitrine]
```

Rapport complet (Word et PDF) : `jumeau_blender/rapport/`.

Ou à la main :

```bash
# 1. SASI : connecteur, IA, alertes (depuis sasi-ia/, un terminal chacun)
./venv/bin/python -m connecteur.main
./venv/bin/python -m ia.service
./venv/bin/python -m alertes.service

# 2. la maquette et son extension
~/Téléchargements/blender-5.3.0-linux-x64/blender jumeau_blender/usine_SIM01.blend \
    -P jumeau_blender/extension_sasi.py
```

Dans Blender : vue 3D, touche **N**, onglet **SASI**.

- **Lancer le scénario** : trois heures de mise en route sont publiées d'une
  traite, puis le scénario se déroule à la vitesse choisie.
- **Prévisualiser sans SASI** : mêmes mesures et mêmes animations, sans rien
  publier — pour regarder un scénario ou mettre au point une animation.
- **Regarder** : voir la maquette depuis un point de vue (`VUE-…`) ou depuis
  une caméra thermique (`CAM-Z…`).
- **Vue thermique** : palette « fer chaud » des caméras FLIR, bornes réglables.
- **Solution de référence** : masquée par défaut, pour formuler d'abord son
  propre diagnostic.

Lecture de la maquette :

| Ce qu'on voit | Ce que cela dit |
|---|---|
| Nombre au-dessus d'un équipement | Température simulée — bleu foncé, orange au-delà du seuil d'inspection, rouge au-delà du seuil d'urgence |
| Couleur de l'équipement | Avis de SASI — vert normal, bleu information, jaune surveillance, orange inspection, rouge urgence |
| Halo orangé à rouge | L'équipement dépasse le haut de sa plage normale |
| Sirènes clignotantes | Au moins un équipement en urgence selon SASI |

SASI garde ses alertes ouvertes d'un scénario à l'autre : elles restent
colorées sur la maquette, mais le bilan les écarte. Pour repartir d'un état
vierge, redémarrer les trois services.

À l'arrêt, le bilan est écrit dans `jumeau_blender/resultats/`.

## Écrire un scénario

Copier un fichier de `scenarios/`, puis le contrôler :

```bash
python3 jumeau_blender/scenarios.py verifier
python3 jumeau_blender/scenarios.py montrer S6-NEP-marche-a-sec
python3 jumeau_blender/scenarios.py jouer S6-NEP-marche-a-sec --sortie flux.jsonl
./venv/bin/python integration/verificateur.py --fichier flux.jsonl \
    --referentiel integration/referentiel_SIM01.json
```

`montrer` calcule quand les seuils fixes sont franchis ; `verifier` refuse un
équipement inconnu, une animation inconnue, un objet absent de la maquette ou
un niveau attendu que la panne n'atteint pas.

Signatures de panne : celles du contrat (`integration/contrat.py`). Animations :
`vibration`, `vapeur`, `fumee`, `nappe_gaz` (NH3, CH4, CO2, C3H8), `niveau`,
`bourrage`, `etincelles`, `flamme` — chacune avec `objet`, `debut_min`,
`fin_min` et ses paramètres (voir `scenarios.ANIMATIONS`).

Pour voir le résultat sans ouvrir Blender :

```bash
~/Téléchargements/blender-5.3.0-linux-x64/blender -b jumeau_blender/usine_SIM01.blend \
    -P jumeau_blender/apercus_animations.py -- /tmp/apercus S6-NEP-marche-a-sec
```

## Vitrine réaliste

```bash
~/Téléchargements/blender-5.3.0-linux-x64/blender -b jumeau_blender/usine_SIM01.blend \
    -P jumeau_blender/finition_realiste.py -- jumeau_blender/usine_SIM01_vitrine.blend \
    jumeau_blender/images_vitrine            # --rapide pour un essai, --vues A,B pour choisir
```

Produit `usine_SIM01_vitrine.blend` (la maquette de travail reste intacte) et
une image 1920×1080 par point de vue `VITRINE-*` : vue aérienne, salle de
brassage, cuverie, conditionnement, utilités.

- Matériaux physiques procéduraux, sans texture à télécharger : inox brossé,
  cuivre, béton, résine de sol, bardage et bac acier nervurés, asphalte,
  pelouse, acier galvanisé, eau ; salissure dans les creux.
- Arêtes chanfreinées, ciel physique et soleil de matinée, rendu AgX.
- Tuyauteries et rack vapeur ajoutés (collection « Tuyauteries (vitrine) »).
- Les dix-sept équipements surveillés sont dessinés avec leurs organes
  (`construire_usine.py`) : moteurs à ailettes, brides boulonnées, vannes à
  volant, protège-accouplements, échelles à crinoline, plateformes et
  garde-corps. Chaque face porte un numéro de pièce — corps, métal, organe
  sombre, sécurité — que la vitrine habille d'inox, d'anthracite ou de jaune ;
  la maquette de travail garde une couleur unique par équipement, celle de
  l'avis de SASI.
- Étiquettes, légende et cônes de vision exclus du rendu.

L'extension SASI s'ouvre aussi sur la vitrine : la peinture garde sa teinte et
l'avis de SASI s'y ajoute en lueur (rouge pour l'urgence). Pour travailler en
direct, préférer la maquette de travail ; le rendu Cycles sert aux images.

## Limites connues

- Les murs ne sont pas pris en compte dans la couverture des caméras : CAM-Z4
  ne voit pas l'armoire Z4-ARM-01, derrière la cloison du local électrique (la
  vue thermique de CAM-Z4 le montre).
- Le seuil d'inspection du moulin Z1-MOU-01 (35 °C) égale le haut de sa plage
  normale : il est franchi l'après-midi sans panne.
- Les identifiants des détecteurs de gaz (`Z3-NH3-01`…) sont proposés, pas
  encore au référentiel.
