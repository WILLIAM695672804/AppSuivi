# Modèles 3D d'équipements et de capteurs

Ce dossier remplace la géométrie procédurale de la maquette par des modèles 3D
publiés. Seul le maillage change : le nom de l'objet, ses propriétés SASI, sa
collection, sa couleur (avis de SASI) et son halo restent intacts. Le panneau,
les scénarios et les animations fonctionnent donc à l'identique.

| Fichier | Rôle |
|---|---|
| `catalogue.json` | Pour chaque objet : produit de référence du constructeur, données des notices, comparaison avec les seuils SASI, modèle 3D retenu et son mode d'ajustement |
| `telecharger.py` | Télécharge les modèles Sketchfab et écrit `ATTRIBUTIONS.md` |
| `../importer_modeles.py` | Importe les modèles dans la maquette (Blender, sans écran) |
| `fichiers/` | Modèles téléchargés. Ce dossier n'est pas versionné (licences tierces). |

## Procédure

```bash
# 1. Télécharger (compte Sketchfab gratuit, jeton dans
#    https://sketchfab.com/settings/password, rubrique « API Token »)
python3 jumeau_blender/modeles_3d/telecharger.py --liste
SKETCHFAB_TOKEN=xxxxxxxx python3 jumeau_blender/modeles_3d/telecharger.py

# 2. Produire la maquette équipée (l'original n'est pas modifié)
~/Téléchargements/blender-5.3.0-linux-x64/blender -b jumeau_blender/usine_SIM01.blend \
    -P jumeau_blender/importer_modeles.py -- jumeau_blender/usine_SIM01_modeles.blend

# 3. L'ouvrir comme d'habitude
~/Téléchargements/blender-5.3.0-linux-x64/blender jumeau_blender/usine_SIM01_modeles.blend \
    -P jumeau_blender/extension_sasi.py
```

Options de `importer_modeles.py` :

- `--seulement Z3-PTR-01,Z6-PCI-01` limite l'import à certains objets ;
- `--materiaux-origine` garde les matériaux du modèle importé, pour la vitrine.
  La couleur de l'avis SASI ne s'y affiche plus ; le halo, lui, reste visible.

Un modèle absent est signalé « en attente » : l'objet garde alors sa géométrie
procédurale.

## Modes d'ajustement

| Mode | Effet |
|---|---|
| `gabarit` | Le modèle tient dans l'encombrement de l'objet d'origine (échelle uniforme, axe long aligné) |
| `hauteur` | Le modèle prend la hauteur de l'objet d'origine (élévateur, cuve) |
| `repetition` | Des modules sont répétés sur la longueur (convoyeur) |
| `sommet` | L'appareil est posé aux cotes du constructeur en tête d'un potelet (détecteurs, sirènes) |
| `cotes` | La géométrie est générée aux cotes du constructeur (FLIR A70 : 107 × 67 × 57 mm, objectif dans l'axe de visée) |

Les pièces importées sont fusionnées en un seul maillage. Les silhouettes
humaines et les sols de présentation sont écartés. Le maillage est ensuite
allégé sous `budget_faces` triangles : fusion des faces coplanaires d'abord,
puis effondrement d'arêtes sans descendre sous 25 % des faces. Le maillage
procédural reste dans le fichier ; son nom est noté dans la propriété
`sasi_maillage_procedural`.

## Licences

Les modèles Sketchfab retenus sont sous licence CC BY 4.0. Toute image ou tout
fichier diffusé doit citer leurs auteurs (voir `ATTRIBUTIONS.md`). Le convoyeur
provient du modèle NVIDIA SimReady du dossier `WILLY`. Vérifier les conditions
NVIDIA avant de le diffuser hors du projet.

## Avertissement

Les produits de référence (Alfa Laval LKH, Grundfos CRN, Bosch UL-S,
FLIR A70, Dräger Polytron, Pfannenberg PA X 20…) sont des choix
représentatifs. Ce ne sont pas les équipements réellement installés sur le site
SIM01. Dès que les plaques signalétiques sont relevées, corriger
`catalogue.json` en conséquence.
