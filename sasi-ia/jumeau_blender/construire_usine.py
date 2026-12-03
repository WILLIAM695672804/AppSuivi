"""Construit la maquette 3D du site SIM01 (grande brasserie) dans Blender.

Usage (sans ouvrir l'interface) :

    ~/Téléchargements/blender-5.3.0-linux-x64/blender -b --factory-startup \
        -P jumeau_blender/construire_usine.py -- \
        integration/referentiel_SIM01.json jumeau_blender/usine_SIM01.blend [dossier_apercus]

Sources :
  - équipements surveillés : integration/referentiel_SIM01.json (17 identifiants) ;
  - équipements sans capteur de température et capteurs par zone : document
    « Inventaire des équipements brasserie » ;
  - implantation : principes d'implantation des grandes brasseries (flux
    matières premières → brassage → cave → conditionnement → magasin, utilités
    à part, cuverie de fermentation en extérieur, ligne d'embouteillage
    dépalettiseur → rinceuse → tireuse → pasteurisateur → étiqueteuse →
    encartonneuse → palettiseur).

Règles du contrat (Conventions jumeau numérique, 6.2) :
  - chaque équipement surveillé est UN objet nommé par son identifiant officiel ;
  - chaque caméra thermique est un objet caméra nommé CAM-Z1 … CAM-Z7 ;
  - la couleur d'un objet est sa « couleur d'objet » (obj.color), que le futur
    module complémentaire changera selon le niveau envoyé par l'IA.

Les autres capteurs (gaz, CO2, poussière, niveau) portent des identifiants
PROPOSÉS, construits comme ceux du site SFPP (sites/sfpp_pilote.json) ; ils ne
figurent pas encore au référentiel. Les capteurs sont dessinés trois fois plus
grands que nature pour rester visibles à l'échelle du site.
"""

import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

# ---------------------------------------------------------------- paramètres

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
REFERENTIEL = Path(argv[0]) if argv else Path("integration/referentiel_SIM01.json")
SORTIE = Path(argv[1]) if len(argv) > 1 else Path("jumeau_blender/usine_SIM01.blend")
APERCUS = Path(argv[2]) if len(argv) > 2 else None

LONGUEUR, LARGEUR = 244.0, 150.0         # emprise du site, en mètres
DECALAGE = Vector((-LONGUEUR / 2, -LARGEUR / 2, 0))   # site centré sur l'origine
D90 = math.radians(90)

# Zones SASI : emprise au sol (x0, y0, x1, y1), en mètres sur le plan.
ZONES = {
    1: (6, 76, 62, 146),   2: (66, 76, 112, 128), 3: (118, 76, 172, 146),
    5: (178, 74, 238, 146), 4: (66, 14, 112, 62), 6: (118, 14, 150, 62),
    7: (154, 14, 174, 62),
}
TEINTE_ZONE = {
    1: (0.86, 0.80, 0.62), 2: (0.90, 0.74, 0.64), 3: (0.68, 0.80, 0.90),
    4: (0.82, 0.76, 0.76), 5: (0.72, 0.86, 0.70), 6: (0.66, 0.84, 0.84), 7: (0.80, 0.76, 0.90),
}
TEINTE_FAMILLE = {
    "MOT": (0.30, 0.42, 0.56), "CHD": (0.78, 0.48, 0.20), "POM": (0.18, 0.40, 0.68),
    "ARM": (0.86, 0.84, 0.70), "RES": (0.70, 0.28, 0.22),
}
C_DECOR = (0.74, 0.75, 0.78)
C_INOX = (0.84, 0.85, 0.87)
C_MUR, C_DALLE, C_SOL = (0.90, 0.89, 0.86), (0.62, 0.62, 0.62), (0.52, 0.55, 0.50)
C_ROUTE, C_EAU, C_ROUGE = (0.30, 0.31, 0.33), (0.35, 0.55, 0.70), (0.85, 0.12, 0.10)
C_CAMERA, C_GAZ, C_NIVEAU, C_SASI = (1.0, 0.82, 0.0), (0.85, 0.15, 0.75), (0.0, 0.80, 0.85), (1.0, 0.40, 0.0)
C_TEXTE, C_TEXTE_DECOR = (0.05, 0.06, 0.08), (0.30, 0.32, 0.36)

# Équipements surveillés : position (x, y) et orientation (degrés).
POSITIONS = {
    "Z1-ELV-01": (44.0, 106.0, 0), "Z1-VIS-01": (48.0, 99.0, 180), "Z1-MOU-01": (55.0, 87.0, 0),
    "Z2-CHE-01": (97.0, 112.0, 0),
    "Z3-GFG-01": (163.0, 87.0, 0), "Z3-PTR-01": (128.0, 85.0, 0),
    "Z4-CHV-01": (77.0, 48.0, 0),
    "Z4-ARM-01-A": (99.15, 24.5, 0), "Z4-ARM-01-B": (100.0, 24.5, 0), "Z4-ARM-01-C": (100.85, 24.5, 0),
    "Z5-ETQ-01": (192.0, 86.0, 0), "Z5-PAS-01": (192.0, 103.0, 90), "Z5-CNV-01": (207.0, 81.0, 0),
    "Z6-CUV-01": (123.0, 50.0, 0), "Z6-RES-01": (125.0, 35.0, 0), "Z6-PCI-01": (132.0, 35.0, 0),
    "Z7-CMP-01": (161.0, 25.0, 0),
}

# Caméras thermiques : position (x, y, z) ; la visée et l'objectif sont calculés.
POSES_CAMERAS = {
    1: (61.0, 111.0, 11.0), 2: (67.5, 78.0, 12.0), 3: (171.0, 99.0, 9.0),
    4: (67.0, 15.5, 9.0), 5: (183.0, 77.5, 9.0), 6: (149.0, 15.5, 7.0), 7: (155.0, 15.0, 6.0),
}
# FLIR A70 : 640 × 480 pixels, trois objectifs (champ horizontal × vertical, degrés).
OBJECTIFS_A70 = [(29, 22), (51, 38), (95, 74)]
MARGE_DEG = 4.0
ECHELLE_CAPTEURS = 3.0

# ---------------------------------------------------------------- primitives
# Chaque face porte un numéro de pièce (material_index). La maquette de travail
# donne le même matériau à toutes les pièces : l'objet garde une seule couleur,
# celle de l'avis de SASI. La vitrine (finition_realiste.py) habille chaque pièce.
CORPS, METAL, SOMBRE, SECURITE = 0, 1, 2, 3
_PIECE = [CORPS]


class piece:
    """with piece(METAL): … — les faces créées dans le bloc sont de cette pièce."""

    def __init__(self, indice):
        self.indice = indice

    def __enter__(self):
        _PIECE.append(self.indice)

    def __exit__(self, *_):
        _PIECE.pop()


def _marquer(sommets):
    for f in {f for v in sommets for f in v.link_faces}:
        f.material_index = _PIECE[-1]


def matrice(position=(0, 0, 0), rotation=(0, 0, 0), echelle=(1, 1, 1)):
    rot = rotation if not isinstance(rotation, tuple) else Euler(rotation)
    return Matrix.LocRotScale(Vector(position), rot, Vector(echelle))


def _lisser(sommets, quadrangles_seulement):
    for f in {f for v in sommets for f in v.link_faces}:
        f.smooth = (len(f.verts) == 4) if quadrangles_seulement else True


def boite(bm, taille, position, rotation=(0, 0, 0)):
    r = bmesh.ops.create_cube(bm, size=1.0, matrix=matrice(position, rotation, taille))
    _marquer(r["verts"])


def cylindre(bm, rayon, hauteur, position, rotation=(0, 0, 0), rayon_haut=None, segments=32):
    """Cylindre (ou tronc de cône) d'axe Z local, centré sur `position`."""
    r = bmesh.ops.create_cone(
        bm, cap_ends=True, cap_tris=False, segments=segments,
        radius1=rayon, radius2=rayon if rayon_haut is None else rayon_haut,
        depth=hauteur, matrix=matrice(position, rotation))
    _lisser(r["verts"], quadrangles_seulement=True)
    _marquer(r["verts"])


def sphere(bm, rayon, position, echelle=(1, 1, 1)):
    r = bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=rayon,
                                  matrix=matrice(position, (0, 0, 0), echelle))
    _lisser(r["verts"], quadrangles_seulement=False)
    _marquer(r["verts"])


def troncon(bm, a, b, rayon, segments=8):
    """Tube droit entre deux points."""
    a, b = Vector(a), Vector(b)
    axe = b - a
    rotation = Vector((0, 0, 1)).rotation_difference(axe.normalized())
    cylindre(bm, rayon, axe.length, (a + b) / 2, rotation, segments=segments)


def pieds(bm, rayon, hauteur, nombre=4, section=0.3):
    for k in range(nombre):
        t = 2 * math.pi * k / nombre + math.pi / 4
        boite(bm, (section, section, hauteur), (rayon * math.cos(t), rayon * math.sin(t), hauteur / 2))


# ---------------------------------------------------------------- organes
# Pièces d'usine réutilisées par les équipements : ce sont elles qui font qu'on
# reconnaît une pompe ou une chaudière, plus que la forme générale.
ROT_X, ROT_Y = (0, D90, 0), (D90, 0, 0)          # axe local Z couché le long de X, de Y


def _le_long(centre, d, axe):
    x, y, z = centre
    return (x + d, y, z) if axe == "X" else (x, y + d, z)


def bride(bm, position, rayon, axe="Z"):
    """Bride boulonnée : disque épais et couronne de boulons."""
    rotation = {"Z": (0, 0, 0), "X": ROT_X, "Y": ROT_Y}[axe]
    with piece(METAL):
        cylindre(bm, rayon * 1.6, 0.05, position, rotation, segments=24)
        for k in range(8):
            t = 2 * math.pi * k / 8
            u, v = rayon * 1.35 * math.cos(t), rayon * 1.35 * math.sin(t)
            x, y, z = position
            p = {"Z": (x + u, y + v, z), "X": (x, y + u, z + v), "Y": (x + u, y, z + v)}[axe]
            cylindre(bm, rayon * 0.1, 0.09, p, rotation, segments=6)


def vanne(bm, position, rayon, axe="X"):
    """Vanne à volant sur une conduite d'axe `axe` (corps, chapeau, tige, volant)."""
    x, y, z = position
    with piece(METAL):
        sphere(bm, rayon * 1.5, position)
        bride(bm, _le_long(position, -rayon * 1.6, axe), rayon, axe)
        bride(bm, _le_long(position, rayon * 1.6, axe), rayon, axe)
        cylindre(bm, rayon * 0.9, rayon * 2.0, (x, y, z + rayon * 2.0), segments=12)
        cylindre(bm, rayon * 0.15, rayon * 2.0, (x, y, z + rayon * 3.8), segments=8)
    with piece(SECURITE):
        cylindre(bm, rayon * 1.5, rayon * 0.25, (x, y, z + rayon * 4.8), segments=20)


def conduite(bm, points, rayon):
    """Tuyauterie : tronçons droits, coudes arrondis, brides aux extrémités."""
    with piece(METAL):
        for a, b in zip(points, points[1:]):
            troncon(bm, a, b, rayon, segments=16)
        for p in points[1:-1]:
            sphere(bm, rayon, p)
    for p, q in ((points[0], points[1]), (points[-1], points[-2])):
        d = Vector(q) - Vector(p)
        axe = "XYZ"[max(range(3), key=lambda i: abs(d[i]))]
        bride(bm, p, rayon, axe)


def moteur(bm, centre, rayon, longueur, axe="X", sens=1, pieces=SOMBRE):
    """Moteur asynchrone : carcasse à ailettes, capot de ventilateur, boîte à
    bornes, pattes, bout d'arbre du côté `sens`."""
    rotation = ROT_X if axe == "X" else ROT_Y
    x, y, z = centre
    with piece(pieces):
        cylindre(bm, rayon, longueur * 0.75, centre, rotation)
        for k in range(9):
            d = -longueur * 0.33 + k * longueur * 0.66 / 8
            cylindre(bm, rayon * 1.07, 0.025, _le_long(centre, d, axe), rotation, segments=24)
        cylindre(bm, rayon * 0.92, longueur * 0.22,
                 _le_long(centre, -sens * longueur * 0.47, axe), rotation)       # capot
        cote = rayon * 0.9
        boite(bm, (cote, cote, rayon * 0.55), (x, y, z + rayon * 1.05))        # boîte à bornes
        for d in (-longueur * 0.25, longueur * 0.25):
            px, py, _ = _le_long(centre, d, axe)
            boite(bm, (rayon * 0.5 if axe == "X" else rayon * 2.0,
                       rayon * 2.0 if axe == "X" else rayon * 0.5, rayon * 0.7),
                  (px, py, z - rayon * 0.8))                                    # pattes
    with piece(METAL):
        cylindre(bm, rayon * 0.18, longueur * 0.15,
                 _le_long(centre, sens * longueur * 0.45, axe), rotation, segments=12)


def garde_corps(bm, x0, y0, x1, y1, z, cotes="NSEO", pas=1.5):
    """Garde-corps jaune (lisse, sous-lisse, montants) autour d'un rectangle."""
    segments = {"S": ((x0, y0), (x1, y0)), "N": ((x0, y1), (x1, y1)),
                "O": ((x0, y0), (x0, y1)), "E": ((x1, y0), (x1, y1))}
    with piece(SECURITE):
        for c in cotes:
            (ax, ay), (bx, by) = segments[c]
            for h in (0.5, 1.0):
                troncon(bm, (ax, ay, z + h), (bx, by, z + h), 0.025, segments=8)
            n = max(1, round(max(abs(bx - ax), abs(by - ay)) / pas))
            for k in range(n + 1):
                px, py = ax + (bx - ax) * k / n, ay + (by - ay) * k / n
                troncon(bm, (px, py, z), (px, py, z + 1.0), 0.025, segments=8)


def plateforme(bm, x0, y0, x1, y1, z, cotes="NSEO"):
    """Caillebotis sur consoles, avec garde-corps."""
    with piece(METAL):
        boite(bm, (x1 - x0, y1 - y0, 0.06), ((x0 + x1) / 2, (y0 + y1) / 2, z))
        for x in (x0 + 0.1, x1 - 0.1):
            boite(bm, (0.1, y1 - y0, 0.18), (x, (y0 + y1) / 2, z - 0.12))
    garde_corps(bm, x0, y0, x1, y1, z + 0.03, cotes)


def echelle(bm, x, y, z0, z1, face="S", crinoline=True):
    """Échelle à crinoline, plaquée contre une paroi ; `face` : côté où l'on grimpe."""
    dx, dy = (0.25, 0.0) if face in "NS" else (0.0, 0.25)
    with piece(METAL):
        for s in (-1, 1):
            troncon(bm, (x + s * dx, y + s * dy, z0), (x + s * dx, y + s * dy, z1), 0.025)
        z = z0 + 0.3
        while z < z1:
            troncon(bm, (x - dx, y - dy, z), (x + dx, y + dy, z), 0.015, segments=6)
            z += 0.3
    if not crinoline or z1 - z0 < 3.0:
        return
    ex, ey = {"S": (0, -0.45), "N": (0, 0.45), "O": (-0.45, 0), "E": (0.45, 0)}[face]
    with piece(SECURITE):
        z = z0 + 2.3
        while z < z1:
            troncon(bm, (x - dx + ex * 0.2, y - dy + ey * 0.2, z),
                    (x + ex - dx * 0.3, y + ey - dy * 0.3, z), 0.02, segments=6)
            troncon(bm, (x + ex - dx * 0.3, y + ey - dy * 0.3, z),
                    (x + ex + dx * 0.3, y + ey + dy * 0.3, z), 0.02, segments=6)
            troncon(bm, (x + ex + dx * 0.3, y + ey + dy * 0.3, z),
                    (x + dx + ex * 0.2, y + dy + ey * 0.2, z), 0.02, segments=6)
            z += 0.9


def cerclages(bm, rayon, z0, z1, pas=1.0, axe="Z", centre=(0, 0, 0)):
    """Bandes de tôle de calorifuge (ou de virole) le long d'une enveloppe."""
    rotation = {"Z": (0, 0, 0), "X": ROT_X}[axe]
    with piece(METAL):
        z = z0
        while z <= z1 + 1e-6:
            cx, cy, cz = centre
            p = (cx, cy, z) if axe == "Z" else (z, cy, cz)
            cylindre(bm, rayon * 1.01 + 0.01, 0.05, p, rotation, segments=32)
            z += pas


def coffret(bm, taille, position):
    """Coffret électrique : caisson, porte en léger relief, voyants."""
    lx, ly, lz = taille
    x, y, z = position
    with piece(CORPS):
        boite(bm, taille, position)
    with piece(SOMBRE):
        boite(bm, (lx * 0.86, 0.02, lz * 0.86), (x, y - ly / 2 - 0.01, z))
        for k in range(3):
            cylindre(bm, 0.03, 0.04, (x - lx * 0.25 + k * lx * 0.25, y - ly / 2 - 0.04,
                                      z + lz * 0.3), ROT_Y, segments=10)


# ------------------------------------------------- équipements surveillés (SASI)
# Chaque fonction dessine autour de l'origine, sol à z = 0, dimensions réelles.


def elevateur(bm):
    with piece(CORPS):
        boite(bm, (3.0, 3.0, 2.0), (0, 0, 1.0))                     # pied
        for y in (-0.6, 0.6):                                       # gaines montante, descendante
            boite(bm, (1.6, 0.95, 28.0), (0, y, 16.0))
        boite(bm, (3.2, 2.6, 2.5), (0, 0, 31.25))                   # tête
        boite(bm, (3.4, 2.8, 0.15), (0, 0, 32.6))                   # toit de la tête
    with piece(METAL):
        for z in range(4, 30, 3):                                   # jonctions des tronçons
            for y in (-0.6, 0.6):
                boite(bm, (1.72, 1.07, 0.08), (0, y, z))
        boite(bm, (0.9, 0.04, 0.7), (0, -1.52, 1.1))                # trappe de visite du pied
        boite(bm, (0.7, 0.04, 0.7), (0.35, -1.08, 15.0))            # trappe de visite
        troncon(bm, (-1.6, 0, 31.0), (-3.6, 0, 29.0), 0.25, 16)     # goulotte de jetée
    moteur(bm, (2.6, 0.5, 31.5), 0.45, 1.4)
    with piece(SOMBRE):
        boite(bm, (0.9, 1.0, 1.0), (1.9, -0.4, 31.3))               # réducteur
    echelle(bm, -0.55, -1.6, 0.0, 30.0, face="S")
    plateforme(bm, -1.8, -2.4, 1.8, -1.3, 30.0, cotes="SEO")


def vis_a_grain(bm):
    a = Vector((-5.64, 0, 0.55))                                    # extrémités du tube
    b = Vector((5.64, 0, 4.65))
    axe = (b - a).normalized()
    with piece(CORPS):
        cylindre(bm, 0.4, 12.0, (0, 0, 2.6), (0, math.radians(70), 0))   # 20° de pente
        cylindre(bm, 0.3, 1.0, (a.x + 0.3, 0, a.z + 0.75), rayon_haut=0.8)  # trémie d'alimentation
    with piece(METAL):
        for k in range(1, 6):                                       # brides des tronçons
            p = a + axe * (2.0 * k)
            cylindre(bm, 0.46, 0.06, p, (0, math.radians(70), 0))
        boite(bm, (0.25, 0.25, 1.15), (-4.0, 0, 0.58))              # palées
        boite(bm, (0.25, 0.25, 4.05), (4.0, 0, 2.03))
        troncon(bm, (5.2, 0, 4.1), (5.2, 0, 2.8), 0.22, 12)         # goulotte de sortie
    with piece(SOMBRE):
        boite(bm, (0.8, 0.8, 0.8), (5.9, 0, 5.0))                   # motoréducteur
    moteur(bm, (5.9, 0.95, 5.0), 0.28, 0.9, axe="Y", sens=-1)


def moulin(bm):
    with piece(CORPS):
        boite(bm, (5.0, 3.5, 2.0), (0, 0, 1.0))                     # bâti
        boite(bm, (4.0, 3.0, 2.5), (0, 0, 3.25))                    # corps des cylindres
        cylindre(bm, 0.6, 2.5, (0, 0, 5.75), rayon_haut=2.0)        # trémie
    with piece(METAL):
        for x in (-1.0, 1.0):                                       # portes de visite
            boite(bm, (1.4, 0.04, 1.6), (x, -1.52, 3.3))
            boite(bm, (0.06, 0.08, 0.3), (x + 0.5, -1.56, 3.3))
        cylindre(bm, 2.05, 0.08, (0, 0, 7.0))                       # cerclage de la trémie
        boite(bm, (0.2, 0.05, 0.8), (0.9, -0.95, 5.8), (math.radians(-17), 0, 0))  # regard
        troncon(bm, (0, 0, 7.0), (0, 0, 8.5), 0.3, 16)              # arrivée du malt
    moteur(bm, (3.4, 0.4, 1.0), 0.6, 1.8, axe="Y")
    with piece(SECURITE):
        boite(bm, (2.4, 0.3, 3.0), (2.7, 1.95, 2.1))                # carter de courroies
    with piece(SOMBRE):
        boite(bm, (5.4, 3.9, 0.15), (0, 0, 0.075))                  # semelle antivibratile


def chaudiere_ebullition(bm):
    with piece(CORPS):
        cylindre(bm, 3.6, 2.0, (0, 0, 1.0))                         # jupe
        cylindre(bm, 4.0, 5.0, (0, 0, 4.5))                         # cuve
        sphere(bm, 4.0, (0, 0, 7.0), (1, 1, 0.4))                   # dôme
        cylindre(bm, 0.7, 14.0, (0, 0, 14.0))                       # cheminée des buées
    cerclages(bm, 4.0, 2.4, 6.6, pas=1.4)
    with piece(METAL):
        cylindre(bm, 1.1, 0.8, (0, 0, 12.0))                        # condenseur de buées
        for z in (9.0, 15.0, 19.0):
            cylindre(bm, 0.8, 0.08, (0, 0, z))
        cylindre(bm, 0.55, 0.5, (1.9, -1.9, 8.3))                   # trou d'homme
        cylindre(bm, 0.65, 0.06, (1.9, -1.9, 8.55))
        boite(bm, (0.4, 0.06, 1.0), (0, -4.03, 4.5))                # voyant de niveau
    conduite(bm, [(1.5, -3.3, 0.6), (1.5, -5.4, 0.6), (1.5, -5.4, 0.2)], 0.12)   # vidange
    vanne(bm, (1.5, -4.5, 0.6), 0.12, axe="Y")
    conduite(bm, [(3.5, -1.5, 6.6), (5.2, -1.5, 6.6), (5.2, -1.5, 0.4)], 0.1)    # arrivée du moût
    plateforme(bm, -3.5, -5.6, 3.5, -4.1, 6.4, cotes="SE")
    echelle(bm, -3.65, -4.85, 0.0, 6.4, face="O")


def groupe_froid(bm):
    with piece(SOMBRE):
        for y in (-1.1, 1.1):                                       # longerons
            boite(bm, (6.2, 0.2, 0.2), (0, y, 0.1))
    with piece(CORPS):
        boite(bm, (6.0, 2.5, 2.2), (0, 0, 1.3))
    with piece(SOMBRE):
        for z in (0.6, 0.85, 1.1, 1.35, 1.6, 1.85):                 # persiennes des batteries
            for y in (-1.27, 1.27):
                boite(bm, (5.6, 0.04, 0.12), (0, y, z), (math.radians(30), 0, 0))
        for x in (-2.0, 0.0, 2.0):
            cylindre(bm, 0.9, 0.25, (x, 0, 2.52))                   # viroles des ventilateurs
    with piece(METAL):
        for x in (-2.0, 0.0, 2.0):
            cylindre(bm, 0.12, 0.12, (x, 0, 2.7))                   # moyeux
            for k in range(5):
                t = 2 * math.pi * k / 5
                boite(bm, (0.7, 0.2, 0.03), (x + 0.42 * math.cos(t), 0.42 * math.sin(t), 2.7),
                      (0.25, 0, t))                                 # pales
        for x in (-2.0, 0.0, 2.0):                                  # grilles de protection
            for k in range(4):
                cylindre(bm, 0.25 + 0.22 * k, 0.03, (x, 0, 2.78), segments=24)
    coffret(bm, (0.8, 0.4, 1.4), (-3.4, 0, 1.0))
    conduite(bm, [(3.0, 0.6, 1.5), (3.6, 0.6, 1.5), (3.6, 0.6, 0.3)], 0.1)
    conduite(bm, [(3.0, -0.6, 1.0), (3.6, -0.6, 1.0), (3.6, -0.6, 0.3)], 0.08)


def pompe(bm):
    """Pompe centrifuge monobloc à aspiration axiale (moteur, lanterne, volute)."""
    with piece(SOMBRE):
        boite(bm, (2.4, 0.9, 0.2), (0, 0, 0.1))                     # châssis
    moteur(bm, (-0.45, 0, 0.7), 0.42, 1.4, pieces=CORPS)
    with piece(SECURITE):
        boite(bm, (0.35, 0.55, 0.55), (0.42, 0, 0.7))               # protège-accouplement
    with piece(CORPS):
        cylindre(bm, 0.5, 0.35, (0.8, 0, 0.7), ROT_X)               # volute
        sphere(bm, 0.5, (0.8, 0, 0.7), (0.5, 1, 1))
        boite(bm, (0.25, 0.4, 0.3), (0.8, 0, 0.3))                  # pied de volute
    conduite(bm, [(1.0, 0, 0.7), (1.9, 0, 0.7)], 0.14)              # aspiration
    vanne(bm, (1.55, 0, 0.7), 0.14)
    conduite(bm, [(0.8, 0, 1.2), (0.8, 0, 2.0)], 0.11)              # refoulement
    with piece(METAL):
        cylindre(bm, 0.1, 0.03, (0.8, -0.2, 1.75), ROT_Y, segments=16)   # manomètre
        troncon(bm, (0.8, 0, 1.75), (0.8, -0.18, 1.75), 0.02, 6)


def chaudiere_vapeur(bm):
    with piece(CORPS):
        cylindre(bm, 1.8, 9.0, (0, 0, 2.4), ROT_X)                  # corps à tubes de fumée
    cerclages(bm, 1.8, -4.0, 4.0, pas=1.0, axe="X", centre=(0, 0, 2.4))
    with piece(SOMBRE):
        for x in (-3.0, 3.0):
            boite(bm, (0.6, 3.0, 0.8), (x, 0, 0.4))                 # berceaux
        cylindre(bm, 1.75, 0.12, (-4.55, 0, 2.4), ROT_X)            # porte arrière
        cylindre(bm, 1.75, 0.12, (4.55, 0, 2.4), ROT_X)             # façade avant
    with piece(CORPS):
        boite(bm, (1.2, 1.4, 1.4), (5.25, 0, 2.2))                  # brûleur
        cylindre(bm, 0.45, 0.7, (6.1, 0, 2.2), ROT_X, rayon_haut=0.3)
        cylindre(bm, 0.45, 7.8, (-3.6, 0, 8.1))                     # carneau vers la cheminée
    with piece(METAL):
        boite(bm, (0.25, 0.25, 1.2), (-3.6, 0, 4.6))                # pied du carneau
    conduite(bm, [(1.0, 0, 4.2), (1.0, 0, 5.0), (1.0, 2.8, 5.0)], 0.16)   # départ vapeur
    vanne(bm, (1.0, 1.6, 5.0), 0.16, axe="Y")
    with piece(METAL):
        for x in (-0.6, -1.4):                                      # soupapes de sûreté
            cylindre(bm, 0.12, 0.6, (x, 0, 4.5), segments=12)
            cylindre(bm, 0.18, 0.25, (x, 0, 4.9), segments=12)
        for z in (2.4, 3.8):                                        # bouteille de niveau
            troncon(bm, (3.8, -1.7, z), (3.8, -2.2, z), 0.04, 8)
        troncon(bm, (3.8, -2.2, 2.2), (3.8, -2.2, 4.0), 0.09, 12)
    coffret(bm, (1.0, 0.5, 1.8), (5.4, -1.8, 1.1))                  # tableau de chaufferie
    plateforme(bm, -3.0, -1.9, 3.0, 1.2, 4.25, cotes="NEO")
    echelle(bm, -2.6, -2.05, 0.0, 4.25, face="S")


def armoire(bm):
    with piece(SOMBRE):
        boite(bm, (0.8, 0.6, 0.1), (0, 0, 0.05))                    # socle
    with piece(CORPS):
        boite(bm, (0.8, 0.6, 2.1), (0, 0, 1.15))
        for x in (-0.2, 0.2):                                       # deux portes
            boite(bm, (0.38, 0.02, 1.96), (x, -0.31, 1.15))
    with piece(SOMBRE):
        for z in (0.35, 0.45, 0.55, 1.85, 1.95):                    # grilles d'aération
            boite(bm, (0.3, 0.025, 0.04), (-0.2, -0.33, z))
        boite(bm, (0.2, 0.02, 0.14), (0.2, -0.33, 1.6))             # afficheur
        for k in range(3):                                          # voyants
            cylindre(bm, 0.022, 0.03, (0.12 + 0.08 * k, -0.335, 1.42), ROT_Y, segments=10)
    with piece(METAL):
        for x in (-0.03, 0.03):
            boite(bm, (0.02, 0.04, 0.25), (x, -0.34, 1.15))          # poignées
        boite(bm, (0.8, 0.3, 0.08), (0, 0.1, 2.5))                   # chemin de câbles
        for x in (-0.35, 0.35):
            boite(bm, (0.04, 0.04, 0.3), (x, 0.1, 2.35))


def etiqueteuse(bm):
    with piece(CORPS):
        boite(bm, (4.0, 3.0, 1.1), (0, 0, 0.65))                    # bâti
        cylindre(bm, 1.3, 0.25, (0, 0, 1.32))                       # plateau du carrousel
        cylindre(bm, 0.5, 0.9, (0, 0, 1.9))                         # tourelle centrale
        cylindre(bm, 1.2, 0.08, (0, 0, 2.4))                        # cloche de maintien
        for x in (-1.6, 1.6):
            boite(bm, (0.6, 0.6, 1.2), (x, 1.2, 1.6))               # groupes d'étiquetage
    with piece(SOMBRE):
        for x in (-1.6, 1.6):
            cylindre(bm, 0.35, 0.08, (x, 1.2, 2.25))                # bobines d'étiquettes
        for x in (-2.0, 2.0):
            cylindre(bm, 0.4, 0.06, (x * 0.75, -1.0, 1.25))         # étoiles d'entrée, de sortie
        for x, y in ((-1.8, -1.3), (1.8, -1.3), (-1.8, 1.3), (1.8, 1.3)):
            cylindre(bm, 0.07, 0.1, (x, y, 0.05), segments=10)      # vérins de pied
    with piece(METAL):
        for x in (-2.0, 2.0):                                       # cadre des protections
            for y in (-1.5, 1.5):
                troncon(bm, (x, y, 1.2), (x, y, 2.8), 0.03, 8)
        for (ax, ay), (bx, by) in (((-2, -1.5), (2, -1.5)), ((-2, 1.5), (2, 1.5)),
                                   ((-2, -1.5), (-2, 1.5)), ((2, -1.5), (2, 1.5))):
            troncon(bm, (ax, ay, 2.8), (bx, by, 2.8), 0.03, 8)
        troncon(bm, (2.0, -1.5, 2.6), (2.6, -2.0, 2.6), 0.03, 8)    # bras du pupitre
    coffret(bm, (0.5, 0.15, 0.4), (2.7, -2.1, 2.5))                 # pupitre opérateur


def pasteurisateur(bm):
    with piece(CORPS):
        boite(bm, (22.0, 4.5, 2.8), (0, 0, 1.9))
        boite(bm, (3.0, 1.5, 1.2), (6.0, 0, 3.9))                   # hotte des buées
        cylindre(bm, 0.35, 2.5, (6.0, 0, 5.7))                      # extraction
    with piece(SOMBRE):
        for x in (-10, -5, 0, 5, 10):
            for y in (-2.0, 2.0):
                boite(bm, (0.2, 0.2, 0.5), (x, y, 0.25))
    with piece(METAL):
        for x in range(-9, 10, 3):
            boite(bm, (0.15, 4.7, 0.15), (x, 0, 3.35))              # nervures du capot
        for x in range(-9, 10, 3):                                  # portes de visite
            boite(bm, (2.2, 0.04, 1.6), (x, -2.27, 1.9))
    conduite(bm, [(-9.0, 2.35, 1.2), (-9.0, 2.9, 1.2), (9.0, 2.9, 1.2), (9.0, 2.35, 1.2)], 0.09)
    conduite(bm, [(-6.0, 2.35, 2.6), (-6.0, 3.1, 2.6), (6.0, 3.1, 2.6), (6.0, 2.35, 2.6)], 0.07)
    for x in (-3.0, 3.0):
        vanne(bm, (x, 2.9, 1.2), 0.09)
    coffret(bm, (1.2, 0.5, 2.0), (12.0, -2.8, 1.0))


def convoyeur(bm):
    with piece(CORPS):
        boite(bm, (24.0, 0.8, 0.12), (0, 0, 0.98))                  # longerons
        for x in (-12.0, 12.0):
            cylindre(bm, 0.2, 0.84, (x, 0, 0.95), ROT_Y)            # têtes de renvoi
    with piece(SOMBRE):
        for k in range(80):                                         # tuiles de la chaîne
            boite(bm, (0.26, 0.7, 0.03), (-11.85 + 0.3 * k, 0, 1.055))
    with piece(METAL):
        for y in (-0.42, 0.42):
            boite(bm, (24.0, 0.04, 0.08), (0, y, 1.16))             # guides des bouteilles
        for k in range(13):
            x = -12 + 2 * k
            boite(bm, (0.08, 0.6, 0.93), (x, 0, 0.46))              # pieds
            for y in (-0.42, 0.42):
                boite(bm, (0.04, 0.04, 0.2), (x, y, 1.06))          # supports de guides
            boite(bm, (0.16, 0.16, 0.04), (x, 0, 0.02))             # patins
        for k in range(12):                                         # entretoises
            troncon(bm, (-12 + 2 * k, 0.28, 0.15), (-10 + 2 * k, 0.28, 0.85), 0.02, 6)
    moteur(bm, (12.3, 0, 0.55), 0.22, 0.7, axe="Y")
    with piece(SOMBRE):
        boite(bm, (0.4, 0.4, 0.4), (12.3, 0.35, 0.85))              # réducteur


def cuve_nettoyage(bm):
    with piece(METAL):
        pieds(bm, 1.0, 0.6, nombre=3, section=0.15)
    with piece(CORPS):
        cylindre(bm, 1.5, 4.5, (0, 0, 2.85))
        sphere(bm, 1.5, (0, 0, 5.1), (1, 1, 0.35))
    cerclages(bm, 1.5, 1.2, 4.8, pas=1.2)
    with piece(METAL):
        cylindre(bm, 0.3, 0.3, (0.6, 0.4, 5.55))                    # trou d'homme
        cylindre(bm, 0.36, 0.05, (0.6, 0.4, 5.7))
        cylindre(bm, 0.08, 0.4, (-0.5, -0.4, 5.6), segments=12)     # évent
    conduite(bm, [(0, 0, 5.4), (0, 0, 6.2), (-1.9, 0, 6.2), (-1.9, 0, 0.5)], 0.08)  # retour NEP
    conduite(bm, [(0, 0, 0.6), (0, 0, 0.35), (0, -2.2, 0.35), (0, -2.2, 0.15)], 0.1)  # départ
    vanne(bm, (0, -1.5, 0.35), 0.1, axe="Y")
    echelle(bm, 0.9, -1.55, 0.6, 5.3, face="S", crinoline=False)


def resistance(bm):
    """Réchauffeur électrique en ligne : fourreau, tête à brides, boîte à bornes."""
    with piece(SOMBRE):
        for x in (-0.8, 0.6):
            boite(bm, (0.25, 0.8, 0.6), (x, 0, 0.3))                # berceaux
    with piece(CORPS):
        cylindre(bm, 0.4, 2.2, (-0.1, 0, 0.95), ROT_X)              # fourreau
        boite(bm, (0.7, 1.0, 1.0), (1.45, 0, 0.95))                 # boîte à bornes
    with piece(METAL):
        cylindre(bm, 0.62, 0.12, (1.05, 0, 0.95), ROT_X)            # tête de résistance
        for k in range(10):
            t = 2 * math.pi * k / 10
            cylindre(bm, 0.03, 0.2, (1.05, 0.52 * math.cos(t), 0.95 + 0.52 * math.sin(t)),
                     ROT_X, segments=6)
        for x in (1.3, 1.6):                                        # presse-étoupes
            cylindre(bm, 0.05, 0.15, (x, 0, 0.38), segments=10)
    conduite(bm, [(-0.9, 0, 1.35), (-0.9, 0, 1.9)], 0.1)            # entrée
    conduite(bm, [(0.6, 0, 1.35), (0.6, 0, 1.9)], 0.1)              # sortie
    with piece(METAL):
        cylindre(bm, 0.08, 0.06, (0.6, -0.2, 1.7), ROT_Y, segments=14)    # thermomètre
        troncon(bm, (0.6, 0, 1.7), (0.6, -0.17, 1.7), 0.02, 6)


def compresseur(bm):
    """Compresseur à vis de CO2 sur châssis : moteur, bloc, séparateur d'huile."""
    with piece(SOMBRE):
        boite(bm, (6.4, 2.2, 0.25), (0.6, 0, 0.125))                # châssis
    moteur(bm, (-1.2, 0, 0.95), 0.55, 1.8, sens=1, pieces=CORPS)
    with piece(SECURITE):
        boite(bm, (0.5, 0.7, 0.7), (0.0, 0, 0.95))                  # protège-accouplement
    with piece(CORPS):
        boite(bm, (1.4, 1.0, 1.1), (0.95, 0, 0.95))                 # bloc à vis
        for x in (0.45, 0.75, 1.05, 1.35):
            boite(bm, (0.06, 1.1, 1.0), (x, 0, 0.95))               # nervures
        cylindre(bm, 0.7, 2.6, (3.0, 0, 1.55))                      # séparateur d'huile
        sphere(bm, 0.7, (3.0, 0, 2.85), (1, 1, 0.5))
    cerclages(bm, 0.7, 0.6, 2.6, pas=1.0, centre=(3.0, 0, 0))
    conduite(bm, [(0.95, 0, 1.5), (0.95, 0, 2.2), (3.0, 0, 2.2), (3.0, 0, 2.6)], 0.1)
    conduite(bm, [(3.0, 0.7, 2.6), (3.0, 1.4, 2.6), (3.0, 1.4, 3.3)], 0.08)
    vanne(bm, (3.0, 1.05, 2.6), 0.08, axe="Y")
    with piece(SOMBRE):
        boite(bm, (0.4, 1.8, 1.6), (-2.6, 0, 1.1))                  # refroidisseur d'huile
    with piece(METAL):
        for z in (0.5, 0.75, 1.0, 1.25, 1.5, 1.75):
            boite(bm, (0.05, 1.7, 0.06), (-2.82, 0, z))             # grille
    coffret(bm, (0.9, 0.4, 1.6), (1.8, -1.4, 1.05))


DESSIN = {
    "ELV": elevateur, "VIS": vis_a_grain, "MOU": moulin, "CHE": chaudiere_ebullition,
    "GFG": groupe_froid, "PTR": pompe, "PCI": pompe, "CHV": chaudiere_vapeur,
    "ARM": armoire, "ETQ": etiqueteuse, "PAS": pasteurisateur, "CNV": convoyeur,
    "CUV": cuve_nettoyage, "RES": resistance, "CMP": compresseur,
}

# ------------------------------------------- équipements non surveillés (décor)


def silo(bm):
    pieds(bm, 2.6, 4.0, section=0.5)
    cylindre(bm, 0.4, 3.0, (0, 0, 5.5), rayon_haut=3.5)
    cylindre(bm, 3.5, 18.0, (0, 0, 16.0))
    cylindre(bm, 3.6, 1.5, (0, 0, 25.75), rayon_haut=0.5)


def cuve(rayon, hauteur, fond_conique=False, hauteur_pieds=0.8):
    def dessin(bm):
        pieds(bm, rayon * 0.75, hauteur_pieds + (1.2 if fond_conique else 0), section=0.2)
        base = hauteur_pieds
        if fond_conique:
            cylindre(bm, 0.25, rayon, (0, 0, base + rayon / 2), rayon_haut=rayon)
            base += rayon
        cylindre(bm, rayon, hauteur, (0, 0, base + hauteur / 2))
        sphere(bm, rayon, (0, 0, base + hauteur), (1, 1, 0.3))
    return dessin


def fermenteur(bm):
    pieds(bm, 1.7, 4.0, section=0.35)
    cylindre(bm, 0.3, 3.0, (0, 0, 4.5), rayon_haut=2.3)
    cylindre(bm, 2.3, 16.0, (0, 0, 14.0))
    sphere(bm, 2.3, (0, 0, 22.0), (1, 1, 0.3))


def machine(longueur, largeur, hauteur):
    def dessin(bm):
        boite(bm, (longueur, largeur, hauteur), (0, 0, hauteur / 2))
        boite(bm, (0.6, 0.4, 1.6), (longueur / 2 - 0.4, -largeur / 2 - 0.3, 0.8))   # pupitre
    return dessin


def carrousel(rayon):
    def dessin(bm):
        boite(bm, (2 * rayon + 1.2, 2 * rayon + 1.2, 1.0), (0, 0, 0.5))
        cylindre(bm, rayon, 1.4, (0, 0, 1.7))
        cylindre(bm, rayon * 0.4, 1.4, (0, 0, 3.1))
    return dessin


def echangeur_plaques(bm):
    for x in (-1.1, 1.1):
        boite(bm, (0.3, 1.4, 2.4), (x, 0, 1.2))
    boite(bm, (1.8, 1.1, 1.8), (0, 0, 1.2))
    boite(bm, (2.5, 0.12, 0.12), (0, 0, 2.3))


def bruleurs(bm):
    boite(bm, (2.0, 1.5, 1.5), (0, 0, 0.75))
    troncon(bm, (0, 0, 1.5), (0, 0, 3.0), 0.12)
    troncon(bm, (0, 0, 3.0), (0, 4.0, 3.0), 0.12)


def transformateur(bm):
    boite(bm, (3.0, 2.0, 2.5), (0, 0, 1.25))
    for x in (-1.0, -0.5, 0.0, 0.5, 1.0):
        boite(bm, (0.08, 2.6, 1.8), (x, 0, 1.2))           # ailettes
    for x in (-0.8, 0.0, 0.8):
        cylindre(bm, 0.12, 0.9, (x, 0.5, 2.95), segments=12)  # traversées


def depoussiereur(bm):
    pieds(bm, 1.0, 2.0, section=0.15)
    cylindre(bm, 0.3, 2.5, (0, 0, 3.25), rayon_haut=1.0)    # cyclone
    cylindre(bm, 1.0, 3.0, (0, 0, 6.0))
    boite(bm, (3.0, 3.0, 5.0), (3.5, 0, 2.5))               # filtre à manches
    troncon(bm, (0, 0, 7.5), (3.5, 0, 7.5), 0.35)


def reservoir_co2(bm):
    boite(bm, (3.6, 3.6, 0.4), (0, 0, 0.2))
    cylindre(bm, 1.6, 13.0, (0, 0, 7.4))
    sphere(bm, 1.6, (0, 0, 13.9), (1, 1, 0.5))


def vaporisateur(bm):
    boite(bm, (3.0, 1.6, 0.3), (0, 0, 0.15))
    for x in (-1.2, -0.6, 0.0, 0.6, 1.2):
        for y in (-0.4, 0.4):
            boite(bm, (0.25, 0.25, 4.5), (x, y, 2.55))      # tubes à ailettes


def tableau_gaz(bm):
    boite(bm, (2.4, 0.3, 1.8), (0, 0, 1.6))
    boite(bm, (0.15, 0.15, 0.7), (-1.0, 0, 0.35))
    boite(bm, (0.15, 0.15, 0.7), (1.0, 0, 0.35))


def condenseur_evaporatif(bm):
    boite(bm, (5.0, 3.0, 4.0), (0, 0, 2.0))
    for x in (-1.3, 1.3):
        cylindre(bm, 1.1, 0.4, (x, 0, 4.2))


def cheminee(bm):
    cylindre(bm, 1.3, 35.0, (0, 0, 17.5), rayon_haut=0.9)


def camion(bm):
    boite(bm, (2.6, 2.5, 3.0), (6.7, 0, 1.9))               # cabine
    boite(bm, (12.5, 2.5, 3.6), (-1.0, 0, 2.6))             # remorque
    for x in (-5.5, -4.2, 5.5):
        for y in (-1.15, 1.15):
            cylindre(bm, 0.5, 0.4, (x, y, 0.5), (D90, 0, 0), segments=16)


def clarificateur(bm):
    cylindre(bm, 6.0, 3.0, (0, 0, 1.5), segments=48)
    boite(bm, (12.0, 0.8, 0.4), (0, 0, 3.4))                # pont racleur


def rayonnages(bm):
    for y in range(0, 36, 6):
        boite(bm, (44.0, 1.4, 8.0), (0, y - 15, 4.0))


def poteau_incendie(bm):
    cylindre(bm, 0.25, 1.0, (0, 0, 0.5), segments=16)
    sphere(bm, 0.27, (0, 0, 1.0))
    cylindre(bm, 0.1, 0.5, (0, 0, 0.7), (D90, 0, 0), segments=12)


def passerelle(longueur):
    def dessin(bm):
        boite(bm, (longueur, 1.5, 0.15), (0, 0, 0))
        for y in (-0.72, 0.72):
            boite(bm, (longueur, 0.05, 1.1), (0, y, 0.55))
    return dessin


def tapis_decor(longueur):
    def dessin(bm):
        boite(bm, (0.8, longueur, 0.15), (0, 0, 1.0))
        for k in range(int(longueur // 3) + 1):
            boite(bm, (0.6, 0.08, 0.93), (0, -longueur / 2 + 3 * k, 0.46))
    return dessin


def disque_eau(bm):
    cylindre(bm, 5.6, 0.1, (0, 0, 0), segments=48)


# ---------------------------------------------------------------- capteurs


def detecteur_gaz(hauteur):
    """Détecteur fixe 4–20 mA sur potelet, à la hauteur utile du gaz visé."""
    def dessin(bm):
        s = ECHELLE_CAPTEURS
        troncon(bm, (0, 0, 0), (0, 0, hauteur), 0.04 * s)
        boite(bm, (0.15 * s, 0.10 * s, 0.22 * s), (0, -0.08 * s, hauteur))
        cylindre(bm, 0.035 * s, 0.08 * s, (0, -0.08 * s, hauteur - 0.15 * s), segments=12)
    return dessin


def sonde_niveau(bm):
    s = ECHELLE_CAPTEURS
    boite(bm, (0.12 * s, 0.12 * s, 0.10 * s), (0, 0, 0))
    troncon(bm, (0, 0, 0), (0, 0, -0.6 * s), 0.012 * s)


def boitier_sasi(bm):
    boite(bm, (0.6, 0.3, 0.8), (0, 0, 1.6))                 # boîtier industriel
    boite(bm, (0.5, 0.4, 0.6), (0.8, 0, 0.3))               # onduleur, 2 h d'autonomie
    troncon(bm, (-0.2, 0, 2.0), (-0.2, 0, 2.6), 0.02)       # antenne du modem 4G


def sirene(hauteur):
    def dessin(bm):
        troncon(bm, (0, 0, 0), (0, 0, hauteur), 0.06)
        cylindre(bm, 0.30, 0.35, (0, -0.2, hauteur), (D90, 0, 0), segments=16)
        sphere(bm, 0.18, (0, -0.2, hauteur + 0.35))         # feu à éclats
    return dessin


# ---------------------------------------------------------------- scène

MAT = None
COLLECTIONS = {}


def vider_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for c in list(bpy.data.collections):
        bpy.data.collections.remove(c)


def collection(nom, parent=None):
    if nom not in COLLECTIONS:
        c = bpy.data.collections.new(nom)
        (parent or bpy.context.scene.collection).children.link(c)
        COLLECTIONS[nom] = c
    return COLLECTIONS[nom]


def materiau_couleur_objet():
    """Un seul matériau : sa couleur vient de obj.color (nœud Object Info)."""
    mat = bpy.data.materials.new("SASI-Couleur-Objet")
    if bpy.app.version < (5, 0, 0):
        mat.use_nodes = True                 # implicite à partir de Blender 5.0
    arbre = mat.node_tree
    bsdf = next((n for n in arbre.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        bsdf = arbre.nodes.new("ShaderNodeBsdfPrincipled")
        sortie = next((n for n in arbre.nodes if n.type == "OUTPUT_MATERIAL"), None) \
            or arbre.nodes.new("ShaderNodeOutputMaterial")
        arbre.links.new(bsdf.outputs["BSDF"], sortie.inputs["Surface"])
    info = arbre.nodes.new("ShaderNodeObjectInfo")
    arbre.links.new(info.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Metallic"].default_value = 0.3
    bsdf.inputs["Roughness"].default_value = 0.5
    return mat


def plan(x, y, z=0.0):
    return Vector((x, y, z)) + DECALAGE


def objet(nom, dessin, x, y, couleur, coll, z=0.0, orientation=0.0):
    bm = bmesh.new()
    dessin(bm)
    maille = bpy.data.meshes.new(nom)
    pieces = 1 + max((f.material_index for f in bm.faces), default=0)
    bm.to_mesh(maille)
    bm.free()
    for _ in range(pieces):                  # même matériau pour chaque pièce
        maille.materials.append(MAT)
    ob = bpy.data.objects.new(nom, maille)
    ob.location = plan(x, y, z)
    ob.rotation_euler = (0, 0, math.radians(orientation))
    ob.color = (*couleur, 1.0)
    coll.objects.link(ob)
    return ob


def bloc(nom, x0, y0, x1, y1, z0, z1, couleur, coll):
    def dessin(bm):
        boite(bm, (x1 - x0, y1 - y0, z1 - z0), (0, 0, 0))
    return objet(nom, dessin, (x0 + x1) / 2, (y0 + y1) / 2, couleur, coll, z=(z0 + z1) / 2)


def texte(nom, corps, taille, position, coll, couleur=C_TEXTE, debout=True, parent=None,
          aligner="CENTER"):
    courbe = bpy.data.curves.new(nom, "FONT")
    courbe.body = corps
    courbe.size = taille
    courbe.align_x = aligner
    courbe.align_y = "BOTTOM" if debout else "TOP_BASELINE"
    courbe.extrude = 0.02 * taille
    courbe.materials.append(MAT)
    ob = bpy.data.objects.new(nom, courbe)
    ob.location = position
    # Debout, l'étiquette fait face au sud (−Y) quelle que soit l'orientation du parent.
    rz = parent.rotation_euler.z if parent is not None else 0.0
    ob.rotation_euler = (D90, 0, -rz) if debout else (0, 0, 0)
    ob.color = (*couleur, 1.0)
    if parent is not None:
        ob.parent = parent
    coll.objects.link(ob)
    return ob


def hauteur(ob):
    return max(v.co.z for v in ob.data.vertices)


def etiqueter(ob, corps, taille, coll, couleur=C_TEXTE, marge=0.8):
    texte(f"ETIQ-{ob.name}", corps, taille, Vector((0, 0, hauteur(ob) + marge)), coll,
          couleur=couleur, parent=ob)


def centre_monde(ob):
    coins = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    return sum(coins, Vector()) / 8


def batiment(nom, libelle, x0, y0, x1, y1, h, coll_bat, coll_toit, coll_etiq):
    """Vue en coupe : murs nord et ouest pleins, murs sud et est arasés à 1,2 m,
    poteaux sur les côtés ouverts, toiture dans une collection masquée."""
    e = 0.3
    bloc(f"{nom}-DALLE", x0, y0, x1, y1, 0.0, 0.2, C_DALLE, coll_bat)
    bloc(f"{nom}-MUR-N", x0, y1 - e, x1, y1, 0.2, h, C_MUR, coll_bat)
    bloc(f"{nom}-MUR-O", x0, y0, x0 + e, y1, 0.2, h, C_MUR, coll_bat)
    bloc(f"{nom}-MUR-S", x0, y0, x1, y0 + e, 0.2, 1.2, C_MUR, coll_bat)
    bloc(f"{nom}-MUR-E", x1 - e, y0, x1, y1, 0.2, 1.2, C_MUR, coll_bat)
    pas = 8.0

    def poteaux(bm):
        n = max(1, round((x1 - x0) / pas))
        for k in range(n + 1):
            x = -(x1 - x0) / 2 + k * (x1 - x0) / n
            boite(bm, (0.4, 0.4, h), (x, -(y1 - y0) / 2 + 0.2, h / 2))
        n = max(1, round((y1 - y0) / pas))
        for k in range(n + 1):
            y = -(y1 - y0) / 2 + k * (y1 - y0) / n
            boite(bm, (0.4, 0.4, h), ((x1 - x0) / 2 - 0.2, y, h / 2))
    objet(f"{nom}-POTEAUX", poteaux, (x0 + x1) / 2, (y0 + y1) / 2, C_MUR, coll_bat)
    toit = bloc(f"{nom}-TOITURE", x0, y0, x1, y1, h, h + 0.4, (0.55, 0.58, 0.62), coll_toit)
    toit.hide_render = True
    texte(f"NOM-{nom}", libelle, 1.6, plan(x0 + 1.2, y1 - 3.0, 0.3), coll_etiq,
          couleur=C_TEXTE_DECOR, debout=False, aligner="LEFT")


def construire():
    global MAT
    referentiel = json.loads(REFERENTIEL.read_text(encoding="utf-8"))
    vider_scene()
    scene = bpy.context.scene
    scene["sasi_site"] = referentiel["site"]
    scene["sasi_referentiel_version"] = referentiel["version"]
    MAT = materiau_couleur_objet()

    c_site = collection("Site")
    c_bat = collection("Batiments")
    c_toit = collection("Toitures (masquees)")
    c_zones = collection("Zones SASI")
    c_equip = collection("Equipements surveilles")
    c_decor = collection("Equipements non surveilles")
    c_capteurs = collection("Capteurs")
    c_cam = collection("Cameras thermiques", c_capteurs)
    c_champs = collection("Champs de vision", c_capteurs)
    c_autres = collection("Detecteurs et sondes", c_capteurs)
    c_sasi = collection("Materiel SASI")
    c_vues = collection("Points de vue")
    c_etiq = collection("Etiquettes")

    # ------------------------------------------------ terrain, voirie, clôture
    bloc("TERRAIN", -6, -6, LONGUEUR + 6, LARGEUR + 6, -0.4, -0.05, C_SOL, c_site)
    routes = [("ROUTE-SUD", 0, 2, LONGUEUR, 10), ("ROUTE-CENTRALE", 0, 64, LONGUEUR, 72),
              ("ALLEE-1", 112, 10, 117, 146), ("ALLEE-2", 172.5, 10, 177.5, 146),
              ("ALLEE-3", 62, 10, 66, 64)]
    for nom, x0, y0, x1, y1 in routes:
        bloc(nom, x0, y0, x1, y1, -0.05, 0.0, C_ROUTE, c_site)
    for nom, x0, y0, x1, y1 in [("CLOTURE-N", 0, LARGEUR - 0.1, LONGUEUR, LARGEUR),
                                ("CLOTURE-O", 0, 0, 0.1, LARGEUR)]:
        bloc(nom, x0, y0, x1, y1, 0, 2.2, (0.6, 0.62, 0.6), c_site)

    # ------------------------------------------------ zones SASI (sol teinté)
    for n, (x0, y0, x1, y1) in ZONES.items():
        sol = bloc(f"SOL-Z{n}", x0, y0, x1, y1, 0.2, 0.24, TEINTE_ZONE[n], c_zones)   # au-dessus des dalles
        sol["sasi_zone"] = n
        texte(f"NOM-Z{n}", f"Z{n} · {referentiel['zones'][str(n)]}", 2.4,
              plan(x0 + 1.0, y0 + 0.6, 0.3), c_etiq, debout=False, aligner="LEFT")

    # ------------------------------------------------ bâtiments
    batiment("BAT-RECEPTION", "Réception et mouture", 38, 80, 62, 112, 14, c_bat, c_toit, c_etiq)
    batiment("BAT-BRASSAGE", "Salle de brassage", 66, 80, 112, 126, 20, c_bat, c_toit, c_etiq)
    batiment("BAT-CAVE", "Cave de garde", 118, 78, 172, 100, 12, c_bat, c_toit, c_etiq)
    batiment("BAT-CONDITIONNEMENT", "Hall de conditionnement", 178, 76, 238, 146, 12,
             c_bat, c_toit, c_etiq)
    batiment("BAT-UTILITES", "Chaufferie et local électrique", 66, 14, 112, 62, 12,
             c_bat, c_toit, c_etiq)
    bloc("CLOISON-LOCAL-ELECTRIQUE", 92, 14, 92.3, 34, 0.2, 6.0, C_MUR, c_bat)
    bloc("CLOISON-LOCAL-ELECTRIQUE-2", 92, 34, 112, 34.3, 0.2, 6.0, C_MUR, c_bat)
    batiment("BAT-NEP", "Station de nettoyage en place", 118, 14, 150, 62, 9, c_bat, c_toit, c_etiq)
    batiment("BAT-MAGASIN", "Magasin produits finis", 182, 14, 238, 62, 10, c_bat, c_toit, c_etiq)
    batiment("BAT-BUREAUX", "Bureaux, laboratoire, salle de contrôle", 6, 14, 40, 48, 8,
             c_bat, c_toit, c_etiq)
    bloc("POSTE-DE-GARDE", 112.5, 11, 116.5, 14, 0, 3.0, C_MUR, c_bat)
    for nom, x0, y0, x1, y1 in [("GRILLAGE-CO2-N", 154, 61.9, 174, 62),
                                ("GRILLAGE-CO2-O", 154, 14, 154.1, 62)]:
        bloc(nom, x0, y0, x1, y1, 0, 2.0, (0.6, 0.62, 0.6), c_bat)

    # ------------------------------------------------ équipements surveillés
    for fiche in referentiel["equipements"]:
        ident = fiche["id"]
        code = ident.split("-")[1]
        x, y, orientation = POSITIONS[ident]
        ob = objet(ident, DESSIN[code], x, y, TEINTE_FAMILLE[fiche["famille"]], c_equip,
                   z=0.2, orientation=orientation)
        ob["sasi_id"] = ident
        ob["sasi_nom"] = fiche["nom"]
        ob["sasi_zone"] = fiche["zone"]
        ob["sasi_famille"] = fiche["famille"]
        ob["sasi_camera"] = fiche["camera"]
        ob["sasi_criticite"] = fiche["criticite"]
        ob["sasi_t_normale_min"], ob["sasi_t_normale_max"] = fiche["t_normale_indicative"]
        ob["sasi_seuil_inspection"] = fiche["seuil_inspection"]
        ob["sasi_seuil_urgence"] = fiche["seuil_urgence"]
        ob["sasi_position_plan_m"] = [x, y]
        ob["sasi_couleur_neutre"] = list(TEINTE_FAMILLE[fiche["famille"]])
        nom = fiche["nom"]
        for article in ("L'", "La ", "Le "):
            if nom.startswith(article):
                nom = nom[len(article):]
        nom = nom[0].upper() + nom[1:]
        if code == "ARM":
            etiqueter(ob, ident[-1], 0.5, c_etiq, marge=0.2)
        else:
            etiqueter(ob, f"{ident}\n{nom}", 1.1, c_etiq)
    texte("ETIQ-Z4-ARM-01", "Z4-ARM-01-A/B/C\nArmoire électrique (3 phases)", 0.6,
          plan(100.0, 24.5, 3.4), c_etiq)

    # ------------------------------------------------ équipements non surveillés
    def decor(nom, dessin, x, y, libelle=None, couleur=C_DECOR, z=0.2, orientation=0, taille=0.9):
        ob = objet(nom, dessin, x, y, couleur, c_decor, z=z, orientation=orientation)
        ob["sasi_surveille"] = False
        if libelle:
            etiqueter(ob, libelle, taille, c_etiq, couleur=C_TEXTE_DECOR)
        return ob

    # Z1 — silos, galeries, fosse de réception, dépoussiéreur
    for i, (x, y) in enumerate([(12, 112), (21, 112), (30, 112), (12, 128), (21, 128), (30, 128)], 1):
        decor(f"SILO-MALT-{i}", silo, x, y, "Silos à malt (×6)" if i == 2 else None, C_INOX, z=0.0)
    decor("GALERIE-SILOS", passerelle(28), 22, 120, None, z=27.0)
    decor("GALERIE-ELEVATEUR", passerelle(14), 44, 113.5, None, z=31.0, orientation=90)
    decor("GALERIE-LIAISON", passerelle(9), 39.5, 120, None, z=29.0)
    decor("FOSSE-RECEPTION", machine(6, 4, 0.3), 32, 92, "Fosse de réception", C_ROUTE, z=0.0)
    decor("CAMION-MALT", camion, 18, 92, None, (0.55, 0.20, 0.18), z=0.0)
    decor("DEPOUSSIEREUR", depoussiereur, 54, 106, "Dépoussiéreur")

    # Z2 — salle de brassage
    decor("CUVE-EMPATAGE", cuve(3.5, 5.0), 74, 112, "Cuve d'empâtage", C_INOX)
    decor("CUVE-FILTRATION", cuve(4.5, 3.5), 85, 112, "Cuve de filtration", C_INOX)
    decor("WHIRLPOOL", cuve(3.5, 4.5), 107, 112, "Whirlpool", C_INOX)
    decor("BRULEURS-GAZ", bruleurs, 97, 103, "Brûleurs gaz")
    decor("ECHANGEUR-MOUT", echangeur_plaques, 104, 95, "Échangeur à plaques")
    decor("PASSERELLE-BRASSAGE", passerelle(40), 89, 104.0, None, z=6.0)

    # Z3 — cuverie extérieure, cave de garde
    for r, y in enumerate((109, 118, 127, 136)):
        for k in range(7):
            n = r * 7 + k + 1
            decor(f"FERMENTEUR-{n:02d}", fermenteur, 123 + 7.5 * k, y,
                  "Fermenteurs cylindro-coniques (×28)" if n == 4 else None, C_INOX, z=0.0)
    decor("PASSERELLE-CUVERIE", passerelle(52), 145, 122.5, None, z=22.5)
    for k in range(7):
        decor(f"TANK-GARDE-{k + 1}", cuve(1.6, 6.0), 123 + 5.5 * k, 94,
              "Tanks de garde (×7)" if k == 3 else None, C_INOX)
    decor("CARBONATATION", machine(4, 2, 2.2), 142, 85, "Carbonatation (CO2)")
    decor("FILTRE-BIERE", machine(4, 2.5, 2.5), 150, 85, "Filtration bière")

    # Z5 — ligne 1 (bouteilles), ligne 2 (canettes), fin de ligne
    decor("DEPALETTISEUR-1", machine(6, 5, 3.5), 192, 139, "Dépalettiseur")
    decor("RINCEUSE-1", carrousel(1.8), 192, 129, "Rinceuse")
    decor("TIREUSE-1", carrousel(2.2), 192, 120.5, "Tireuse-boucheuse")
    decor("TAPIS-L1-AMONT", tapis_decor(4), 192, 134, None)
    decor("TAPIS-L1-PAS", tapis_decor(3), 192, 115.5, None)
    decor("TAPIS-L1-AVAL", tapis_decor(3), 192, 90.5, None)
    decor("ENCARTONNEUSE", machine(5, 3, 2.5), 222, 86, "Encartonneuse")
    decor("PALETTISEUR", machine(6, 6, 4.0), 226, 98, "Palettiseur")
    decor("FILMEUSE", cuve(2.0, 2.4, hauteur_pieds=0.1), 226, 110, "Filmeuse")
    decor("DEPALETTISEUR-2", machine(6, 5, 3.5), 212, 139, "Ligne 2 (canettes)")
    decor("REMPLISSEUSE-2", carrousel(2.0), 212, 126, None)
    decor("PASTEURISATEUR-2", machine(16, 4, 2.6), 212, 110, None, orientation=90)
    decor("TAPIS-L2", tapis_decor(16), 212, 94, None)

    # Z4 — chaufferie, utilités, local électrique
    decor("CHAUDIERE-VAPEUR-2", chaudiere_vapeur, 77, 36, "Chaudière vapeur n°2 (secours)")
    decor("CHEMINEE", cheminee, 69, 58, None, (0.6, 0.6, 0.6))
    decor("COMPRESSEUR-AIR-1", compresseur, 86, 22, "Compresseurs d'air (×2)")
    decor("COMPRESSEUR-AIR-2", compresseur, 86, 28, None)
    decor("GROUPE-FROID-CENTRAL", machine(7, 3, 3), 102, 50, "Groupe froid central (NH3)")
    decor("CONDENSEUR-EVAPORATIF", condenseur_evaporatif, 102, 42, "Condenseur évaporatif")
    for k in range(5):
        decor(f"TGBT-{k + 1}", armoire, 104.5 + 0.85 * k, 24.5, "TGBT" if k == 2 else None)
    decor("TRANSFORMATEUR", transformateur, 114.5, 40, "Transformateur", (0.45, 0.55, 0.45),
          z=0.0, orientation=90)

    # Z6 — station de nettoyage en place
    for k, nom in enumerate(["acide", "eau chaude", "eau récupérée"]):
        decor(f"CUVE-NEP-{k + 2}", cuve_nettoyage, 129 + 6 * k, 50, f"Cuve NEP ({nom})", C_INOX)
    decor("ECHANGEUR-CHAUFFE", echangeur_plaques, 140, 35, "Échangeur de chauffe")

    # Z7 — CO2 et gaz techniques
    decor("RESERVOIR-CO2-1", reservoir_co2, 160, 50, "Réservoirs CO2 cryogéniques (×2)", C_INOX, z=0.0)
    decor("RESERVOIR-CO2-2", reservoir_co2, 168, 50, None, C_INOX, z=0.0)
    decor("VAPORISATEUR", vaporisateur, 164, 38, "Vaporisateur", z=0.0)
    decor("TABLEAU-GAZ", tableau_gaz, 170, 25, "Tableau de distribution gaz", z=0.0)
    decor("ABRI-COMPRESSEUR", machine(0.2, 6, 3.5), 157, 25, None, C_MUR, z=0.0)

    # Hors zones SASI — magasin, épuration, incendie, expédition
    decor("RAYONNAGES", rayonnages, 210, 40, "Rayonnages à palettes", (0.75, 0.55, 0.30))
    for k, x in enumerate((196, 214, 230)):
        decor(f"CAMION-EXPEDITION-{k + 1}", camion, x, 6, None, (0.20, 0.35, 0.60), z=0.0)
    for k, y in enumerate((24, 48)):
        decor(f"CLARIFICATEUR-{k + 1}", clarificateur, 51, y, "Station d'épuration" if k else None,
              (0.65, 0.65, 0.62), z=0.0)
        decor(f"EAU-CLARIFICATEUR-{k + 1}", disque_eau, 51, y, None, C_EAU, z=2.95)
    for k, (x, y) in enumerate([(64, 73), (114.5, 73), (175, 73), (240, 73), (64, 11),
                                (175, 11), (40, 73), (240, 11)]):
        decor(f"POTEAU-INCENDIE-{k + 1}", poteau_incendie, x, y, None, C_ROUGE, z=0.0)
    decor("BACHE-INCENDIE", cuve(5.0, 7.0, hauteur_pieds=0.2), 24, 60, "Réserve d'eau incendie",
          (0.70, 0.30, 0.28), z=0.0)

    # ------------------------------------------------ capteurs non thermiques
    # Identifiants PROPOSÉS : à valider avant ajout au référentiel.
    capteurs = [
        ("Z1-LEL-01", "Détecteur LEL catalytique (CH4, CO, H2)", 37.0, 118.0, 8.0, "Silos à malt"),
        ("Z1-POU-01", "Capteur optique de poussière", 57.5, 103.0, 4.0, "Dépoussiéreur"),
        ("Z2-LEL-01", "Détecteur LEL méthane/propane", 99.5, 101.0, 0.5, "Brûleurs gaz"),
        ("Z3-NH3-01", "Détecteur NH3 (ATEX)", 166.5, 90.0, 3.5, "Z3-GFG-01"),
        ("Z3-CO2-01", "Capteur CO2 NDIR", 136.0, 90.0, 0.5, "Cave de garde"),
        ("Z4-LEL-01", "Détecteur LEL méthane", 77.0, 51.5, 6.0, "Z4-CHV-01"),
        ("Z7-CO2-01", "Capteur CO2 NDIR", 164.0, 45.0, 0.5, "Réservoirs CO2"),
    ]
    for ident, libelle, x, y, h, cible in capteurs:
        ob = objet(ident, detecteur_gaz(h), x, y, C_GAZ, c_autres, z=0.2)
        ob["sasi_id_propose"] = ident
        ob["sasi_type"] = libelle
        ob["sasi_surveille"] = cible
        ob["sasi_sortie"] = "4–20 mA"
        ob["sasi_statut"] = "proposé, hors référentiel"
        etiqueter(ob, f"{ident}\n{libelle}", 0.55, c_etiq, couleur=(0.55, 0.05, 0.45), marge=0.4)
    for suffixe, libelle, dx in (("NIV", "Capteur de niveau", -0.6), ("TMP", "Sonde de température", 0.6)):
        ident = f"Z6-PCI-01-{suffixe}"
        ob = objet(ident, sonde_niveau, 132.0 + dx, 33.5, C_NIVEAU, c_autres, z=2.2)
        ob["sasi_id_propose"] = ident
        ob["sasi_type"] = libelle
        ob["sasi_surveille"] = "Z6-PCI-01 / Z6-RES-01 (marche à sec)"
        ob["sasi_statut"] = "proposé, hors référentiel"
        texte(f"ETIQ-{ident}", f"{ident}\n{libelle}", 0.4, plan(132.0 + 2.6 * dx, 33.5, 3.2),
              c_etiq, couleur=(0.0, 0.40, 0.45))

    # ------------------------------------------------ matériel SASI
    ob = objet("SASI-BOITIER", boitier_sasi, 110.5, 30.0, C_SASI, c_sasi, z=0.2, orientation=180)
    ob["sasi_type"] = "Boîtier industriel + onduleur (2 h) + modem 4G MTN/Orange"
    etiqueter(ob, "SASI-BOITIER\nBoîtier, onduleur, modem 4G", 0.5, c_etiq, couleur=(0.6, 0.2, 0.0))
    for k, (x, y, h) in enumerate([(66.8, 100.0, 7.0), (178.8, 110.0, 6.0), (66.8, 40.0, 6.0),
                                   (118.8, 92.0, 5.0)], 1):
        ob = objet(f"SASI-SIRENE-{k:02d}", sirene(h), x, y, C_SASI, c_sasi, z=0.2, orientation=90)
        ob["sasi_type"] = "Sirène, feu à éclats et haut-parleur (alarme vocale A-09)"
    texte("ETIQ-SIRENES", "SASI-SIRENE-01…04\nSirène + alarme vocale", 0.5,
          plan(66.8, 100.0, 9.2), c_etiq, couleur=(0.6, 0.2, 0.0))

    # ------------------------------------------------ caméras thermiques FLIR A70
    rapport = []
    bpy.context.view_layer.update()
    for n, (cx, cy, cz) in POSES_CAMERAS.items():
        cibles = [o for o in c_equip.objects if o.get("sasi_zone") == n]
        rapport.append(poser_camera(n, plan(cx, cy, cz), cibles, c_cam, c_champs, c_etiq))

    # ------------------------------------------------ légende
    legende = [
        (TEINTE_FAMILLE["CHD"], "Équipement surveillé (couleur = famille, puis niveau IA)"),
        (C_DECOR, "Équipement non surveillé (inventaire)"),
        (C_CAMERA, "Caméra thermique FLIR A70 et son champ de vision"),
        (C_GAZ, "Détecteur de gaz (4–20 mA)"),
        (C_NIVEAU, "Sonde de niveau ou de température"),
        (C_SASI, "Matériel SASI : boîtier, sirènes"),
        (C_ROUGE, "Poteau incendie"),
    ]
    for k, (couleur, libelle) in enumerate(legende):
        y = 60.0 - 1.9 * k
        bloc(f"LEGENDE-{k + 1}", 2.0 + 34, y, 3.4 + 34, y + 1.4, 0.05, 0.4, couleur, c_etiq)
        texte(f"LEGENDE-TEXTE-{k + 1}", libelle, 1.0, plan(4.0 + 34, y + 0.3, 0.42), c_etiq,
              debout=False, aligner="LEFT")

    # ------------------------------------------------ points de vue, lumière, affichage
    vue = camera_vue("VUE-GENERALE", plan(110, -105, 185), plan(122, 72, 0), 32, c_vues)
    scene.camera = vue
    for n, (x0, y0, x1, y1) in ZONES.items():
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        d = max(x1 - x0, y1 - y0)
        camera_vue(f"VUE-Z{n}", plan(cx - 0.35 * d, y0 - 0.95 * d, 0.85 * d), plan(cx, cy, 2), 30, c_vues)

    soleil = bpy.data.objects.new("SOLEIL", bpy.data.lights.new("SOLEIL", "SUN"))
    soleil.data.energy = 3.0
    soleil.rotation_euler = (math.radians(40), math.radians(15), math.radians(-30))
    scene.collection.objects.link(soleil)
    monde = scene.world or bpy.data.worlds.new("Monde")
    scene.world = monde
    monde.color = (0.86, 0.89, 0.93)

    ombrage = scene.display.shading
    ombrage.light = "STUDIO"
    ombrage.color_type = "OBJECT"
    ombrage.show_shadows = True
    ombrage.show_cavity = True
    ombrage.show_object_outline = True
    for ecran in bpy.data.screens:
        for zone in ecran.areas:
            if zone.type != "VIEW_3D":
                continue
            for espace in zone.spaces:
                if espace.type == "VIEW_3D":
                    espace.shading.type = "SOLID"
                    espace.shading.color_type = "OBJECT"
                    espace.shading.show_cavity = True
                    espace.clip_end = 2000
                    espace.region_3d.view_distance = 260
    c_toit.hide_viewport = True
    return scene, rapport


def camera_vue(nom, position, cible, focale, coll):
    donnees = bpy.data.cameras.new(nom)
    donnees.lens = focale
    donnees.clip_end = 2000
    ob = bpy.data.objects.new(nom, donnees)
    ob.location = position
    ob.rotation_euler = (cible - position).to_track_quat("-Z", "Y").to_euler()
    coll.objects.link(ob)
    return ob


def _angles(origine, point):
    d = point - origine
    return math.atan2(d.y, d.x), math.atan2(d.z, math.hypot(d.x, d.y)), d.length


def poser_camera(n, position, cibles, c_cam, c_champs, c_etiq):
    """Vise le milieu des équipements de la zone et choisit le plus étroit des
    objectifs FLIR A70 qui les couvre tous (meilleure résolution au sol)."""
    points = [centre_monde(o) for o in cibles]
    mesures = [_angles(position, p) for p in points]
    ref = mesures[0][0]
    azimuts = [((a - ref + math.pi) % (2 * math.pi)) - math.pi + ref for a, _, _ in mesures]
    elevations = [e for _, e, _ in mesures]
    az = (min(azimuts) + max(azimuts)) / 2
    el = (min(elevations) + max(elevations)) / 2
    demi_h = math.degrees(max(azimuts) - min(azimuts)) / 2 + MARGE_DEG
    demi_v = math.degrees(max(elevations) - min(elevations)) / 2 + MARGE_DEG
    choix = next(((h, v) for h, v in OBJECTIFS_A70 if demi_h <= h / 2 and demi_v <= v / 2), None)
    suffisant = choix is not None
    hfov, vfov = choix or OBJECTIFS_A70[-1]

    donnees = bpy.data.cameras.new(f"CAM-Z{n}")
    donnees.sensor_fit = "HORIZONTAL"
    donnees.angle = math.radians(hfov)
    donnees.clip_start = 1.0          # ne pas voir son propre boîtier
    donnees.clip_end = 2000
    cam = bpy.data.objects.new(f"CAM-Z{n}", donnees)
    cam.location = position
    direction = Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)))
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    distance_max = max(d for _, _, d in mesures)
    pixel_cm = distance_max * math.radians(hfov) / 640 * 100
    cam["sasi_camera"] = f"CAM-Z{n}"
    cam["sasi_zone"] = n
    cam["sasi_modele"] = "FLIR A70 (640 × 480)"
    cam["sasi_objectif"] = f"{hfov}° × {vfov}°"
    cam["sasi_couverture_suffisante"] = suffisant
    cam["sasi_equipements_vises"] = [o.name for o in cibles]
    cam["sasi_pixel_cm_au_plus_loin"] = round(pixel_cm, 1)
    c_cam.objects.link(cam)

    s = ECHELLE_CAPTEURS

    def corps(bm):
        boite(bm, (0.10 * s, 0.10 * s, 0.20 * s), (0, 0, 0.10 * s))
        cylindre(bm, 0.035 * s, 0.04 * s, (0, 0, -0.02 * s), segments=16)
    boitier = objet(f"CAM-Z{n}-BOITIER", corps, 0, 0, C_CAMERA, c_cam)
    boitier.parent = cam
    boitier.location, boitier.rotation_euler = (0, 0, 0), (0, 0, 0)

    portee = distance_max + 4.0
    tx = math.tan(math.radians(hfov / 2)) * portee
    ty = math.tan(math.radians(vfov / 2)) * portee
    coins = [Vector((sx * tx, sy * ty, -portee)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]

    def champ(bm):
        for c in coins:
            troncon(bm, (0, 0, 0), c, 0.05, segments=6)
        for a, b in zip(coins, coins[1:] + coins[:1]):
            troncon(bm, a, b, 0.05, segments=6)
    cone = objet(f"CAM-Z{n}-CHAMP", champ, 0, 0, C_CAMERA, c_champs)
    cone.parent = cam
    cone.location, cone.rotation_euler = (0, 0, 0), (0, 0, 0)

    texte(f"ETIQ-CAM-Z{n}", f"CAM-Z{n}\nFLIR A70 {hfov}°", 0.7, position + Vector((0, 0, 0.8)),
          c_etiq, couleur=(0.45, 0.35, 0.0))
    return n, hfov, vfov, suffisant, [o.name for o in cibles], distance_max, pixel_cm


def principal():
    scene, rapport = construire()
    print("\nCouverture des caméras thermiques (centres des équipements, sans tenir compte des murs) :")
    for n, h, v, ok, cibles, dist, px in rapport:
        etat = "suffisant" if ok else "INSUFFISANT même en 95°"
        print(f"  CAM-Z{n} : objectif {h}°×{v}° {etat} ; {len(cibles)} équipement(s) ; "
              f"au plus loin {dist:.0f} m, 1 pixel = {px:.1f} cm")
    if APERCUS:
        APERCUS.mkdir(parents=True, exist_ok=True)
        scene.render.engine = "BLENDER_WORKBENCH"
        champs = bpy.data.collections["Champs de vision"]
        for nom, (rx, ry) in [("VUE-GENERALE", (2560, 1440)), ("VUE-Z2", (1600, 900)),
                              ("VUE-Z5", (1600, 900)), ("VUE-Z4", (1600, 900)),
                              ("CAM-Z5", (1280, 960))]:
            scene.camera = bpy.data.objects[nom]
            champs.hide_render = nom.startswith("CAM-")    # vue de la caméra : sans son cône
            scene.render.resolution_x, scene.render.resolution_y = rx, ry
            scene.render.filepath = str((APERCUS / f"{nom}.png").resolve())
            bpy.ops.render.render(write_still=True)
        scene.camera = bpy.data.objects["VUE-GENERALE"]
        champs.hide_render = False
    scene.render.resolution_x, scene.render.resolution_y = 1920, 1080
    for moteur in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            scene.render.engine = moteur
            break
        except TypeError:
            continue
    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(SORTIE.resolve()))
    # Liste des objets animables, lue par scenarios.py pour contrôler les cibles
    # des animations sans avoir à ouvrir Blender.
    manifeste = SORTIE.with_suffix(".objets.json")
    noms = sorted(o.name for o in bpy.data.objects if o.type == "MESH")
    manifeste.write_text(json.dumps(noms, ensure_ascii=False, indent=1), encoding="utf-8")
    nb = len(bpy.data.collections["Equipements surveilles"].objects)
    print(f"Usine {scene['sasi_site']} : {nb} équipements surveillés, 7 caméras → {SORTIE}")


principal()
