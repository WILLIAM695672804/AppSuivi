"""Finition réaliste : la maquette en version « vitrine », pour les présentations.

    ~/Téléchargements/blender-5.3.0-linux-x64/blender -b jumeau_blender/usine_SIM01.blend \
        -P jumeau_blender/finition_realiste.py -- jumeau_blender/usine_SIM01_vitrine.blend \
        [dossier_images] [--rapide] [--vues VITRINE-BRASSAGE,VITRINE-AERIENNE]

La maquette de travail n'est pas modifiée : la vitrine est un fichier à part.

Ce qui change :
  - matériaux physiques, entièrement procéduraux (aucune texture à télécharger) :
    inox brossé, cuivre, béton, résine de sol, bardage nervuré, bac acier,
    asphalte, pelouse, acier galvanisé, peinture industrielle, eau ;
  - arêtes chanfreinées de 2 cm (modificateur Bevel) : un angle parfaitement vif
    trahit l'image de synthèse ;
  - ciel physique (diffusion multiple) et soleil de milieu de matinée ;
  - rendu couleur AgX ; Cycles sur le processeur, débruitage OpenImageDenoise ;
  - étiquettes, légende et cônes de vision masqués ;
  - points de vue de présentation VITRINE-*, à hauteur d'homme et en vue aérienne.

L'extension SASI fonctionne aussi sur la vitrine : la peinture d'un équipement
garde sa teinte d'origine et l'avis de SASI s'y ajoute en lueur colorée
(propriété `sasi_eclat`, posée par l'extension).

Durée indicative sur un processeur de 16 fils : 2 à 6 min par image 1920×1080 ;
« --rapide » (960×540, peu d'échantillons) pour un essai.
"""

import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
RAPIDE = "--rapide" in ARGS
VUES_CHOISIES = None
if "--vues" in ARGS:
    VUES_CHOISIES = ARGS[ARGS.index("--vues") + 1].split(",")
    ARGS = ARGS[:ARGS.index("--vues")] + ARGS[ARGS.index("--vues") + 2:]
POSITIONNELS = [a for a in ARGS if not a.startswith("--")]
SORTIE = Path(POSITIONNELS[0] if POSITIONNELS else "jumeau_blender/usine_SIM01_vitrine.blend")
IMAGES = Path(POSITIONNELS[1]) if len(POSITIONNELS) > 1 else None

DECALAGE = Vector((-122.0, -75.0, 0.0))          # même repère que construire_usine.py
SOLEIL_ELEVATION, SOLEIL_AZIMUT = 42.0, 115.0     # degrés ; azimut depuis le nord, sens horaire
C_INOX = (0.84, 0.85, 0.87)
C_ROUGE = (0.85, 0.12, 0.10)


def plan(x, y, z=0.0):
    return Vector((x, y, z)) + DECALAGE


# ---------------------------------------------------------------- nœuds
class Graphe:
    """Petit assistant de construction de matériaux, indépendant de la langue
    de l'interface (les nœuds sont retrouvés par type, jamais par nom)."""

    def __init__(self, nom):
        self.mat = bpy.data.materials.get(nom) or bpy.data.materials.new(nom)
        if bpy.app.version < (5, 0, 0):
            self.mat.use_nodes = True
        self.noeuds, self.liens = self.mat.node_tree.nodes, self.mat.node_tree.links
        self.noeuds.clear()
        self.sortie = self.noeuds.new("ShaderNodeOutputMaterial")
        self.bsdf = self.noeuds.new("ShaderNodeBsdfPrincipled")
        self.lier(self.bsdf.outputs[0], self.sortie.inputs["Surface"])

    def n(self, type_, **reglages):
        noeud = self.noeuds.new(type_)
        for cle, valeur in reglages.items():
            if cle in noeud.inputs:
                noeud.inputs[cle].default_value = valeur
            else:
                setattr(noeud, cle, valeur)
        return noeud

    def lier(self, depuis, vers):
        self.liens.new(depuis, vers)

    def regler(self, **entrees):
        for cle, valeur in entrees.items():
            self.bsdf.inputs[cle.replace("_", " ")].default_value = valeur

    def bruit(self, echelle, detail=4.0, coordonnees="Object"):
        coord = self.n("ShaderNodeTexCoord")
        bruit = self.n("ShaderNodeTexNoise", Scale=echelle, Detail=detail)
        self.lier(coord.outputs[coordonnees], bruit.inputs["Vector"])
        return bruit

    def melange_couleurs(self, a, b, facteur):
        """Couleur a→b selon une sortie de facteur (rampe à deux arrêts)."""
        rampe = self.n("ShaderNodeValToRGB")
        rampe.color_ramp.elements[0].color = (*a, 1.0)
        rampe.color_ramp.elements[1].color = (*b, 1.0)
        self.lier(facteur, rampe.inputs["Fac"])
        return rampe.outputs["Color"]

    def relief(self, hauteur, force):
        bosse = self.n("ShaderNodeBump", Strength=force, Distance=0.02)
        self.lier(hauteur, bosse.inputs["Height"])
        self.lier(bosse.outputs["Normal"], self.bsdf.inputs["Normal"])

    def rugosite_variable(self, base, ecart, echelle=3.0):
        bruit = self.bruit(echelle)
        plage = self.n("ShaderNodeMapRange", **{"To Min": base - ecart, "To Max": base + ecart})
        self.lier(bruit.outputs["Fac"], plage.inputs["Value"])
        self.lier(plage.outputs["Result"], self.bsdf.inputs["Roughness"])

    def salissure(self, couleur_sortie, force=0.35):
        """Assombrit les creux (occlusion ambiante) : la poussière s'y dépose."""
        ao = self.n("ShaderNodeAmbientOcclusion", Distance=0.6)
        ao.samples = 8
        attenue = self.n("ShaderNodeMapRange", **{"To Min": 1.0 - force, "To Max": 1.0})
        self.lier(ao.outputs["AO"], attenue.inputs["Value"])
        produit = self.n("ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
        produit.inputs["Factor"].default_value = 1.0
        self.lier(couleur_sortie, produit.inputs[6])
        self.lier(attenue.outputs["Result"], produit.inputs[7])
        return produit.outputs[2]


# ---------------------------------------------------------------- matériaux
def peinture(nom, rugosite=0.45, couleur=None, attribut=None, eclat=False, attenuation=1.0):
    """Peinture industrielle. Couleur : fixe, ou celle de l'objet (Object Info),
    ou une propriété de l'objet (`attribut`). Avec `eclat`, l'avis de SASI —
    couleur de l'objet — s'ajoute en émission, dosé par ["sasi_eclat"]."""
    g = Graphe(nom)
    if couleur is not None:
        teinte = g.n("ShaderNodeRGB")
        teinte.outputs[0].default_value = (*couleur, 1.0)
        sortie_couleur = teinte.outputs[0]
    elif attribut:
        attr = g.n("ShaderNodeAttribute", attribute_type="OBJECT", attribute_name=attribut)
        sortie_couleur = attr.outputs["Color"]
    else:
        sortie_couleur = g.n("ShaderNodeObjectInfo").outputs["Color"]
    if attenuation != 1.0:
        sombre = g.n("ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY")
        sombre.inputs["Factor"].default_value = 1.0
        g.lier(sortie_couleur, sombre.inputs[6])
        sombre.inputs[7].default_value = (attenuation,) * 3 + (1.0,)
        sortie_couleur = sombre.outputs[2]
    g.lier(g.salissure(sortie_couleur), g.bsdf.inputs["Base Color"])
    g.rugosite_variable(rugosite, 0.08)
    g.relief(g.bruit(40.0).outputs["Fac"], 0.03)
    if eclat:
        info = g.n("ShaderNodeObjectInfo")
        dose = g.n("ShaderNodeAttribute", attribute_type="OBJECT", attribute_name="sasi_eclat")
        force = g.n("ShaderNodeMath", operation="MULTIPLY")
        force.inputs[1].default_value = 2.5
        g.lier(dose.outputs["Fac"], force.inputs[0])
        g.lier(info.outputs["Color"], g.bsdf.inputs["Emission Color"])
        g.lier(force.outputs[0], g.bsdf.inputs["Emission Strength"])
    return g.mat


def metal(nom, couleur, rugosite, anisotropie=0.0, eclat=False):
    g = Graphe(nom)
    g.regler(Base_Color=(*couleur, 1.0), Metallic=1.0)
    if "Anisotropic" in g.bsdf.inputs:
        g.bsdf.inputs["Anisotropic"].default_value = anisotropie
    # brossage : bruit étiré dans le sens vertical
    coord = g.n("ShaderNodeTexCoord")
    etire = g.n("ShaderNodeMapping")
    etire.inputs["Scale"].default_value = (60.0, 60.0, 1.5)
    bruit = g.n("ShaderNodeTexNoise", Scale=4.0, Detail=8.0)
    g.lier(coord.outputs["Object"], etire.inputs["Vector"])
    g.lier(etire.outputs["Vector"], bruit.inputs["Vector"])
    plage = g.n("ShaderNodeMapRange", **{"To Min": rugosite - 0.05, "To Max": rugosite + 0.07})
    g.lier(bruit.outputs["Fac"], plage.inputs["Value"])
    g.lier(plage.outputs["Result"], g.bsdf.inputs["Roughness"])
    if eclat:
        info = g.n("ShaderNodeObjectInfo")
        dose = g.n("ShaderNodeAttribute", attribute_type="OBJECT", attribute_name="sasi_eclat")
        force = g.n("ShaderNodeMath", operation="MULTIPLY")
        force.inputs[1].default_value = 2.5
        g.lier(dose.outputs["Fac"], force.inputs[0])
        g.lier(info.outputs["Color"], g.bsdf.inputs["Emission Color"])
        g.lier(force.outputs[0], g.bsdf.inputs["Emission Strength"])
    return g.mat


def mineral(nom, sombre, clair, echelle, rugosite, relief=0.15, teinte_objet=0.0):
    """Béton, asphalte, pelouse : deux tons mêlés par un bruit, grain en relief.
    `teinte_objet` mêle la couleur de l'objet (résine de sol teintée par zone)."""
    g = Graphe(nom)
    bruit = g.bruit(echelle, detail=6.0)
    couleur = g.melange_couleurs(sombre, clair, bruit.outputs["Fac"])
    if teinte_objet:
        melange = g.n("ShaderNodeMix", data_type="RGBA", blend_type="MIX")
        melange.inputs["Factor"].default_value = teinte_objet
        g.lier(couleur, melange.inputs[6])
        g.lier(g.n("ShaderNodeObjectInfo").outputs["Color"], melange.inputs[7])
        couleur = melange.outputs[2]
    g.lier(g.salissure(couleur, 0.25), g.bsdf.inputs["Base Color"])
    g.rugosite_variable(rugosite, 0.1, echelle * 2)
    g.relief(g.bruit(60.0, detail=8.0).outputs["Fac"], relief)
    return g.mat


def nervure(nom, couleur, rugosite, pas=0.25):
    """Bardage et bac acier : nervures verticales, quel que soit le sens du mur."""
    g = Graphe(nom)
    g.regler(Base_Color=(*couleur, 1.0), Metallic=0.3, Roughness=rugosite)
    coord = g.n("ShaderNodeTexCoord")
    xyz = g.n("ShaderNodeSeparateXYZ")
    somme = g.n("ShaderNodeMath", operation="ADD")
    g.lier(coord.outputs["Object"], xyz.inputs[0])
    g.lier(xyz.outputs[0], somme.inputs[0])
    g.lier(xyz.outputs[1], somme.inputs[1])
    vecteur = g.n("ShaderNodeCombineXYZ")
    g.lier(somme.outputs[0], vecteur.inputs[0])
    vague = g.n("ShaderNodeTexWave", wave_type="BANDS", bands_direction="X",
                wave_profile="SAW", Scale=1.0 / pas)
    g.lier(vecteur.outputs[0], vague.inputs["Vector"])
    g.relief(vague.outputs["Fac"], 0.25)
    g.lier(g.salissure(_constante(g, couleur), 0.3), g.bsdf.inputs["Base Color"])
    return g.mat


def _constante(g, couleur):
    teinte = g.n("ShaderNodeRGB")
    teinte.outputs[0].default_value = (*couleur, 1.0)
    return teinte.outputs[0]


def eau(nom):
    g = Graphe(nom)
    g.regler(Base_Color=(0.02, 0.05, 0.06, 1.0), Roughness=0.04)
    g.relief(g.bruit(1.5, detail=3.0).outputs["Fac"], 0.08)
    return g.mat


# ---------------------------------------------------------------- classement
def proche(couleur, reference):
    return all(abs(a - b) < 0.01 for a, b in zip(couleur, reference))


def classer(objet, M):
    """Matériau réaliste d'un objet, d'après son nom, son rôle SASI ou sa couleur."""
    nom, couleur = objet.name, tuple(objet.color)[:3]
    if objet.get("sasi_id"):
        if objet["sasi_id"] == "Z2-CHE-01":
            return M["cuivre_sasi"]                     # chaudière d'ébullition cuivrée
        if objet["sasi_id"] in ("Z6-CUV-01", "Z5-PAS-01"):
            return M["inox_sasi"]
        return M["peinture_sasi"]
    if nom.startswith("SOL-Z"):
        return M["resine"]
    if nom.endswith("-DALLE") or nom.startswith(("CLARIFICATEUR", "FOSSE")):
        return M["beton"]
    if nom == "TERRAIN":
        return M["pelouse"]
    if nom.startswith(("ROUTE", "ALLEE")):
        return M["asphalte"]
    if nom.endswith("-TOITURE"):
        return M["bac_acier"]
    if "-MUR-" in nom or nom.startswith(("CLOISON", "POSTE-DE-GARDE", "ABRI-")):
        return M["bardage"]
    if nom.endswith("-POTEAUX"):
        return M["charpente"]
    if nom.startswith(("CLOTURE", "GRILLAGE", "GALERIE", "PASSERELLE")):
        return M["galva"]
    if nom.startswith("EAU-"):
        return M["eau"]
    if proche(couleur, C_INOX):
        return M["inox"]
    if proche(couleur, C_ROUGE):
        return M["peinture_brillante"]
    return M["peinture"]


def creer_materiaux():
    return {
        "peinture": peinture("VITRINE-Peinture", 0.45, attenuation=0.7),
        "peinture_brillante": peinture("VITRINE-Peinture-brillante", 0.25),
        "peinture_sasi": peinture("VITRINE-Peinture-SASI", 0.4, attenuation=0.8,
                                  attribut='["sasi_couleur_neutre"]', eclat=True),
        "inox": metal("VITRINE-Inox-brosse", (0.80, 0.80, 0.82), 0.22, anisotropie=0.6),
        "inox_sasi": metal("VITRINE-Inox-SASI", (0.80, 0.80, 0.82), 0.22, 0.6, eclat=True),
        "cuivre_sasi": metal("VITRINE-Cuivre-SASI", (0.93, 0.62, 0.52), 0.28, 0.3, eclat=True),
        "galva": metal("VITRINE-Galvanise", (0.66, 0.68, 0.68), 0.45),
        "organe": peinture("VITRINE-Organe", 0.5, couleur=(0.09, 0.10, 0.11)),
        "securite": peinture("VITRINE-Jaune-securite", 0.35, couleur=(0.85, 0.62, 0.04)),
        "charpente": peinture("VITRINE-Charpente", 0.4, couleur=(0.12, 0.14, 0.17)),
        "beton": mineral("VITRINE-Beton", (0.38, 0.37, 0.35), (0.55, 0.54, 0.51), 0.8, 0.8),
        "resine": mineral("VITRINE-Resine-sol", (0.22, 0.24, 0.23), (0.30, 0.32, 0.30),
                          0.5, 0.5, relief=0.03, teinte_objet=0.15),
        "asphalte": mineral("VITRINE-Asphalte", (0.035, 0.035, 0.038), (0.075, 0.073, 0.07),
                            2.0, 0.85, relief=0.3),
        "pelouse": mineral("VITRINE-Pelouse", (0.05, 0.12, 0.02), (0.20, 0.20, 0.07),
                           0.08, 0.9, relief=0.4),
        "bardage": nervure("VITRINE-Bardage", (0.62, 0.62, 0.60), 0.5),
        "bac_acier": nervure("VITRINE-Bac-acier", (0.48, 0.50, 0.52), 0.35, pas=0.33),
        "eau": eau("VITRINE-Eau"),
    }


# ---------------------------------------------------------------- scène
def appliquer_materiaux(M):
    compte = {}
    for objet in bpy.data.objects:
        if objet.type != "MESH" or objet.name.endswith("-CHAMP"):
            continue
        materiau = classer(objet, M)
        # Pièces dessinées par construire_usine.py : corps, métal, organes sombres,
        # sécurité. On remplace emplacement par emplacement : vider la liste
        # remettrait toutes les faces sur la première pièce.
        materiaux = objet.data.materials
        habits = [materiau, M["inox"], M["organe"], M["securite"]][:max(1, len(materiaux))]
        for rang, habit in enumerate(habits):
            if rang < len(materiaux):
                materiaux[rang] = habit
            else:
                materiaux.append(habit)
        compte[materiau.name] = compte.get(materiau.name, 0) + 1
        if objet.get("sasi_id"):
            objet["sasi_eclat"] = 0.0
    return compte


def chanfreiner():
    plats = ("TERRAIN", "ROUTE", "ALLEE", "SOL-Z", "EAU-")
    for objet in bpy.data.objects:
        if objet.type != "MESH" or objet.name.startswith(plats) or objet.name.endswith("-CHAMP"):
            continue
        if any(m.type == "BEVEL" for m in objet.modifiers):
            continue
        maillage = objet.data
        maillage.polygons.foreach_set("use_smooth", [True] * len(maillage.polygons))
        chanfrein = objet.modifiers.new("Chanfrein", "BEVEL")
        chanfrein.width, chanfrein.segments = 0.02, 2
        chanfrein.limit_method, chanfrein.angle_limit = "ANGLE", math.radians(35)
        chanfrein.harden_normals = True


def ciel_et_soleil(scene):
    monde = scene.world or bpy.data.worlds.new("Monde")
    scene.world = monde
    if bpy.app.version < (5, 0, 0):
        monde.use_nodes = True
    noeuds, liens = monde.node_tree.nodes, monde.node_tree.links
    noeuds.clear()
    sortie = noeuds.new("ShaderNodeOutputWorld")
    fond = noeuds.new("ShaderNodeBackground")
    ciel = noeuds.new("ShaderNodeTexSky")
    for type_ciel in ("MULTIPLE_SCATTERING", "NISHITA", "HOSEK_WILKIE"):
        try:
            ciel.sky_type = type_ciel
            break
        except TypeError:
            continue
    if hasattr(ciel, "sun_disc"):
        ciel.sun_disc = False                       # le disque est porté par la lampe
    if hasattr(ciel, "sun_elevation"):
        ciel.sun_elevation = math.radians(SOLEIL_ELEVATION)
        ciel.sun_rotation = math.radians(SOLEIL_AZIMUT)
    if hasattr(ciel, "aerosol_density"):
        ciel.aerosol_density = 2.0                  # air humide de Douala : ciel laiteux
    fond.inputs["Strength"].default_value = 0.12
    liens.new(ciel.outputs["Color"], fond.inputs["Color"])
    liens.new(fond.outputs["Background"], sortie.inputs["Surface"])

    lampe = bpy.data.objects.get("SOLEIL")
    if lampe is None:
        lampe = bpy.data.objects.new("SOLEIL", bpy.data.lights.new("SOLEIL", "SUN"))
        scene.collection.objects.link(lampe)
    lampe.data.energy, lampe.data.angle = 3.2, math.radians(1.0)
    lampe.data.color = (1.0, 0.96, 0.90)
    e, a = math.radians(SOLEIL_ELEVATION), math.radians(SOLEIL_AZIMUT)
    vers_soleil = Vector((math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e)))
    lampe.rotation_euler = (-vers_soleil).to_track_quat("-Z", "Y").to_euler()


def environs(materiau):
    """Terrain de 3 km autour du site : sans lui, la vue aérienne bute sur le vide."""
    if bpy.data.objects.get("ENVIRONS") is not None:
        return
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=1500.0)
    maillage = bpy.data.meshes.new("ENVIRONS")
    bm.to_mesh(maillage)
    bm.free()
    maillage.materials.append(materiau)
    objet = bpy.data.objects.new("ENVIRONS", maillage)
    objet.location = (0.0, 0.0, -0.45)
    coll = bpy.data.collections.get("Site") or bpy.context.scene.collection
    coll.objects.link(objet)


# ---------------------------------------------------------------- tuyauteries
def collection_tuyauteries():
    coll = bpy.data.collections.get("Tuyauteries (vitrine)")
    if coll is None:
        coll = bpy.data.collections.new("Tuyauteries (vitrine)")
        bpy.context.scene.collection.children.link(coll)
    return coll


def tube(nom, points, rayon, materiau):
    """Tuyau suivant une ligne brisée : courbe à section ronde, bouts fermés."""
    courbe = bpy.data.curves.new(nom, "CURVE")
    courbe.dimensions = "3D"
    courbe.bevel_depth, courbe.bevel_resolution, courbe.use_fill_caps = rayon, 3, True
    trace = courbe.splines.new("POLY")
    trace.points.add(len(points) - 1)
    for point, (x, y, z) in zip(trace.points, points):
        point.co = (x, y, z, 1.0)
    courbe.materials.append(materiau)
    objet = bpy.data.objects.new(nom, courbe)
    collection_tuyauteries().objects.link(objet)
    return objet


def centre(objet):
    coins = [objet.matrix_world @ Vector(c) for c in objet.bound_box]
    return Vector([sum(c[i] for c in coins) / 8 for i in range(3)])


def collecteur(nom, membres, hauteur, decalage, rayon, materiau, prolonger=2.5):
    """Collecteur longeant un groupe de cuves, avec un piquage vers chacune.
    Le piquage finit au centre de la cuve : son extrémité y est cachée."""
    objets = [bpy.data.objects[n] for n in membres if n in bpy.data.objects]
    if len(objets) < 2:
        return
    centres = [centre(o) for o in objets]
    xs, ys = [c.x for c in centres], [c.y for c in centres]
    long_x = (max(xs) - min(xs)) >= (max(ys) - min(ys))
    if long_x:
        y0 = sum(ys) / len(ys) + decalage
        tube(nom, [(min(xs) - prolonger, y0, hauteur), (max(xs) + prolonger, y0, hauteur)],
             rayon, materiau)
        piquages = [((c.x, y0, hauteur), (c.x, c.y, hauteur)) for c in centres]
    else:
        x0 = sum(xs) / len(xs) + decalage
        tube(nom, [(x0, min(ys) - prolonger, hauteur), (x0, max(ys) + prolonger, hauteur)],
             rayon, materiau)
        piquages = [((x0, c.y, hauteur), (c.x, c.y, hauteur)) for c in centres]
    for rang, (a, b) in enumerate(piquages):
        tube(f"{nom}-PIQUAGE-{rang + 1}", [a, b], rayon * 0.7, materiau)


def rack(nom, trace_plan, hauteur, conduites, materiau_poteau, pas=8.0):
    """Rack aérien : conduites parallèles sur poteaux, le long d'un tracé en plan."""
    points = [plan(x, y, hauteur) for x, y in trace_plan]
    for rang, (decalage_z, rayon, materiau) in enumerate(conduites):
        tube(f"{nom}-{rang + 1}", [(p.x, p.y, p.z + decalage_z) for p in points], rayon, materiau)
    numero = 0
    for a, b in zip(points, points[1:]):
        longueur = (b - a).length
        for k in range(int(longueur // pas) + 1):
            p = a + (b - a) * (k * pas / longueur if longueur else 0)
            numero += 1
            tube(f"{nom}-POTEAU-{numero}", [(p.x, p.y, 0.2), (p.x, p.y, hauteur - 0.2)],
                 0.12, materiau_poteau)


def tuyauteries(M):
    if bpy.data.collections.get("Tuyauteries (vitrine)") is not None:
        return
    inox, calorifuge, charpente = M["inox"], M["galva"], M["charpente"]
    brassage = ["CUVE-EMPATAGE", "CUVE-FILTRATION", "Z2-CHE-01", "WHIRLPOOL"]
    collecteur("TUY-BRASSAGE-MOUT", brassage, 2.4, -5.0, 0.09, inox)
    collecteur("TUY-BRASSAGE-EAU", brassage, 3.2, -5.6, 0.07, inox)
    fermenteurs = [o.name for o in bpy.data.objects if o.name.startswith("FERMENTEUR-")]
    rangs = {}
    for nom in fermenteurs:
        rangs.setdefault(round(centre(bpy.data.objects[nom]).y), []).append(nom)
    for rang, (y, membres) in enumerate(sorted(rangs.items())):
        collecteur(f"TUY-CUVERIE-{rang + 1}", membres, 2.0, -2.8, 0.08, inox)
    tanks = [o.name for o in bpy.data.objects if o.name.startswith("TANK-GARDE-")]
    collecteur("TUY-GARDE", tanks, 1.6, -2.2, 0.07, inox)
    nep = [o.name for o in bpy.data.objects if o.name.startswith("CUVE-NEP-")] + ["Z6-CUV-01"]
    collecteur("TUY-NEP-ALLER", nep, 1.4, -3.2, 0.07, inox)
    collecteur("TUY-NEP-RETOUR", nep, 1.9, -3.6, 0.06, inox)
    collecteur("TUY-CO2", ["RESERVOIR-CO2-1", "RESERVOIR-CO2-2"], 1.0, -6.0, 0.06, inox)
    # vapeur et condensats : de la chaufferie à la salle de brassage, au-dessus de l'allée
    rack("RACK-VAPEUR", [(77, 48), (64, 48), (64, 100), (74, 100)], 7.0,
         [(0.0, 0.16, calorifuge), (0.45, 0.07, inox)], charpente)


def masquer_annotations():
    for nom in ("Etiquettes", "Champs de vision", "Mesures en direct", "Effets des scenarios"):
        coll = bpy.data.collections.get(nom)
        if coll is not None:
            coll.hide_render = True
    for objet in bpy.data.objects:
        if objet.type == "FONT" or objet.name.startswith("LEGENDE"):
            objet.hide_render = True


# Points de vue de présentation : (position plan x, y, z), (cible), focale, ouverture
VUES = {
    "VITRINE-AERIENNE": ((250, -95, 120), (125, 82, 0), 30, None),
    "VITRINE-BRASSAGE": ((70.0, 80.0, 1.7), (97.0, 112.0, 7.0), 22, 5.6),
    "VITRINE-CUVERIE": ((122.0, 79.0, 1.7), (146.0, 112.0, 8.0), 24, 5.6),
    "VITRINE-CONDITIONNEMENT": ((182.0, 79.0, 5.0), (205.0, 112.0, 0.5), 20, 4.0),
    "VITRINE-UTILITES": ((70.0, 17.0, 1.7), (78.0, 47.0, 3.0), 22, 5.6),
}


def cameras(scene):
    coll = bpy.data.collections.get("Points de vue") or scene.collection
    for nom, (position, cible, focale, ouverture) in VUES.items():
        camera = bpy.data.objects.get(nom)
        if camera is None:
            camera = bpy.data.objects.new(nom, bpy.data.cameras.new(nom))
            coll.objects.link(camera)
        camera.location = plan(*position)
        visee = plan(*cible) - camera.location
        camera.rotation_euler = visee.to_track_quat("-Z", "Y").to_euler()
        camera.data.lens, camera.data.clip_start, camera.data.clip_end = focale, 0.3, 3000
        camera.data.dof.use_dof = ouverture is not None
        if ouverture:
            camera.data.dof.aperture_fstop = ouverture
            camera.data.dof.focus_distance = visee.length


def reglages_rendu(scene):
    scene.render.engine = "CYCLES"
    cycles = scene.cycles
    cycles.device = "CPU"
    cycles.samples = 32 if RAPIDE else 128
    cycles.use_adaptive_sampling = True
    cycles.adaptive_threshold = 0.03 if RAPIDE else 0.015
    cycles.use_denoising = True
    try:
        cycles.denoiser = "OPENIMAGEDENOISE"
    except TypeError:
        pass
    cycles.max_bounces, cycles.diffuse_bounces, cycles.glossy_bounces = 6, 3, 3
    cycles.transmission_bounces, cycles.transparent_max_bounces = 4, 8
    scene.render.resolution_x, scene.render.resolution_y = (960, 540) if RAPIDE else (1920, 1080)
    scene.render.resolution_percentage = 100
    for transformation in ("AgX", "Filmic"):
        try:
            scene.view_settings.view_transform = transformation
            break
        except TypeError:
            continue
    for apparence in ("AgX - Medium High Contrast", "Medium High Contrast", "None"):
        try:
            scene.view_settings.look = apparence
            break
        except TypeError:
            continue
    scene.view_settings.exposure = -0.4


def principal():
    scene = bpy.context.scene
    M = creer_materiaux()
    compte = appliquer_materiaux(M)
    chanfreiner()
    environs(M["pelouse"])
    tuyauteries(M)
    ciel_et_soleil(scene)
    masquer_annotations()
    cameras(scene)
    reglages_rendu(scene)
    scene.camera = bpy.data.objects["VITRINE-AERIENNE"]
    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(SORTIE.resolve()))
    print("Matériaux appliqués : " + ", ".join(f"{n} ×{c}" for n, c in sorted(compte.items())))
    print(f"Vitrine enregistrée : {SORTIE}", flush=True)

    if IMAGES:
        import time
        IMAGES.mkdir(parents=True, exist_ok=True)
        for nom in VUES_CHOISIES or list(VUES):
            scene.camera = bpy.data.objects[nom]
            debut = time.time()
            scene.render.filepath = str((IMAGES / f"{nom}.png").resolve())
            bpy.ops.render.render(write_still=True)
            print(f"  {nom}.png en {time.time() - debut:.0f} s", flush=True)


principal()
