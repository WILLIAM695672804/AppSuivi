"""Animations de la maquette : effets des scénarios, échauffement, vue thermique.

Appelé à chaque tic par l'extension (extension_sasi.py). Tout est piloté par le
temps simulé du scénario : rien n'est posé sur la ligne de temps de Blender, de
sorte qu'un scénario accéléré ou ralenti reste synchrone avec ses mesures.

Effets déclarés dans les fichiers de scénario (voir scenarios.ANIMATIONS) :
    vibration   l'équipement tremble (amplitude grossie pour être visible)
    vapeur      panache blanc qui monte et se dissipe
    fumee       panache sombre
    nappe_gaz   nappe qui s'étend en hauteur (NH3, CH4) ou au sol (CO2,
                propane) autour du détecteur, qui clignote
    niveau      jauge de niveau à côté de la cuve ; reste à sa valeur finale
    bourrage    bouteilles qui s'entassent sur le convoyeur
    etincelles  éclats lumineux au sommet de l'équipement
    flamme      flammes agrandies sous la chaudière

Effet automatique : un halo orangé puis rouge enveloppe tout équipement plus
chaud que le haut de sa plage normale, d'autant plus opaque qu'il approche du
seuil d'urgence.

Vue thermique : chaque objet prend la couleur de sa température dans la
palette « fer chaud » des caméras FLIR — noir, violet, rouge, orange, jaune,
blanc. Les équipements surveillés suivent la mesure simulée, le reste
l'ambiance de la zone.
"""

import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector

COLLECTION = "Effets des scenarios"
AMPLIFICATION_VIBRATION = 40          # 4 mm réels → 16 cm, visibles à l'échelle du site
ECHELLE_BOUTEILLES = 1.5
COULEURS_GAZ = {"NH3": (0.75, 0.90, 0.35), "CH4": (1.00, 0.65, 0.35),
                "CO2": (0.80, 0.88, 1.00), "C3H8": (1.00, 0.75, 0.45)}
HAUTEUR_PANACHE = 8.0
# Palette « fer chaud » (ironbow) : (position 0–1, couleur)
FER_CHAUD = [(0.00, (0.00, 0.00, 0.05)), (0.20, (0.25, 0.00, 0.45)),
             (0.45, (0.80, 0.05, 0.35)), (0.65, (1.00, 0.45, 0.00)),
             (0.85, (1.00, 0.85, 0.15)), (1.00, (1.00, 1.00, 0.95))]

_actifs = set()                        # effets montrés pendant ce tic
_vibrants = set()                      # objets déplacés par une vibration
_thermique = {}                        # sauvegarde avant la vue thermique


# ---------------------------------------------------------------- outils
def boite(objet):
    """(min, max) de l'encombrement de l'objet, en coordonnées du monde."""
    coins = [objet.matrix_world @ Vector(c) for c in objet.bound_box]
    return (Vector([min(c[i] for c in coins) for i in range(3)]),
            Vector([max(c[i] for c in coins) for i in range(3)]))


def collection():
    coll = bpy.data.collections.get(COLLECTION)
    if coll is None:
        coll = bpy.data.collections.new(COLLECTION)
        bpy.context.scene.collection.children.link(coll)
    return coll


def materiau(nom, lumineux):
    """Couleur et transparence prises sur l'objet (Object Info), pour que chaque
    effet se règle par `objet.color` sans dupliquer de matériau."""
    mat = bpy.data.materials.get(nom)
    if mat is not None:
        return mat
    mat = bpy.data.materials.new(nom)
    if bpy.app.version < (5, 0, 0):
        mat.use_nodes = True
    noeuds, liens = mat.node_tree.nodes, mat.node_tree.links
    # Recherche par type : Blender traduit le nom des nœuds neufs si l'interface
    # est en français (« BSDF guidé »…).
    bsdf = next((n for n in noeuds if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        bsdf = noeuds.new("ShaderNodeBsdfPrincipled")
        sortie = next((n for n in noeuds if n.type == "OUTPUT_MATERIAL"), None) \
            or noeuds.new("ShaderNodeOutputMaterial")
        liens.new(bsdf.outputs[0], sortie.inputs["Surface"])
    info = noeuds.new("ShaderNodeObjectInfo")
    liens.new(info.outputs["Color"], bsdf.inputs["Base Color"])
    liens.new(info.outputs["Alpha"], bsdf.inputs["Alpha"])
    bsdf.inputs["Roughness"].default_value = 0.9
    if lumineux:
        liens.new(info.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = 8.0
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED"
    elif hasattr(mat, "blend_method"):
        mat.blend_method = "BLEND"
    return mat


def forme(nom, lumineux=False):
    """Maillage unitaire partagé : sphere, cone, cylindre, cube."""
    cle = f"FX-{nom}-{'lumineux' if lumineux else 'voile'}"
    maillage = bpy.data.meshes.get(cle)
    if maillage is not None:
        return maillage
    bm = bmesh.new()
    if nom == "sphere":
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
    elif nom == "cone":
        bmesh.ops.create_cone(bm, segments=12, radius1=1.0, radius2=0.0, depth=1.0,
                              cap_ends=True, matrix=Matrix.Translation((0, 0, 0.5)))
    elif nom == "cylindre":
        bmesh.ops.create_cone(bm, segments=16, radius1=1.0, radius2=1.0, depth=1.0,
                              cap_ends=True, matrix=Matrix.Translation((0, 0, 0.5)))
    else:
        bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((0, 0, 0.5)))
    for face in bm.faces:
        face.smooth = nom in ("sphere", "cylindre", "cone")
    maillage = bpy.data.meshes.new(cle)
    bm.to_mesh(maillage)
    bm.free()
    maillage.materials.append(materiau("SASI-Effet-Lumineux" if lumineux else "SASI-Effet",
                                       lumineux))
    return maillage


def effet(nom, nom_forme, position, echelle, couleur, alpha=1.0, lumineux=False,
          rotation=(0.0, 0.0, 0.0)):
    objet = bpy.data.objects.get(nom)
    if objet is None:
        objet = bpy.data.objects.new(nom, forme(nom_forme, lumineux))
        collection().objects.link(objet)
    objet.location = position
    objet.scale = echelle if hasattr(echelle, "__len__") else (echelle,) * 3
    objet.rotation_euler = rotation
    objet.color = (*couleur, alpha)
    objet.hide_viewport = objet.hide_render = False
    _actifs.add(nom)
    return objet


def texte(nom, corps, position, taille=0.6, couleur=(0.05, 0.20, 0.55)):
    objet = bpy.data.objects.get(nom)
    if objet is None:
        courbe = bpy.data.curves.new(nom, "FONT")
        courbe.align_x = "CENTER"
        mat = bpy.data.materials.get("SASI-Couleur-Objet")
        if mat is not None:
            courbe.materials.append(mat)
        objet = bpy.data.objects.new(nom, courbe)
        objet.rotation_euler = (math.pi / 2, 0.0, 0.0)
        collection().objects.link(objet)
    objet.data.body = corps
    objet.data.size = taille
    objet.location = position
    objet.color = (*couleur, 1.0)
    objet.hide_viewport = objet.hide_render = False
    _actifs.add(nom)
    return objet


def _repos(objet, cle, valeur):
    """Mémorise l'état d'origine d'un objet avant de le modifier."""
    if cle not in objet:
        objet[cle] = list(valeur)
    return Vector(objet[cle]) if cle == "sasi_position_repos" else tuple(objet[cle])


# ---------------------------------------------------------------- effets
def vibration(anim, cible, t, progres):
    base = _repos(cible, "sasi_position_repos", cible.location)
    amplitude = anim.get("amplitude_mm", 3) / 1000.0 * AMPLIFICATION_VIBRATION
    cible.location = base + Vector((amplitude * math.sin(2 * math.pi * 7.0 * t),
                                    amplitude * math.cos(2 * math.pi * 5.3 * t), 0.0))
    _vibrants.add(cible.name)


def panache(anim, cible, t, progres, sombre):
    bas, haut = boite(cible)
    source = Vector(((bas.x + haut.x) / 2, (bas.y + haut.y) / 2, haut.z))
    debit = anim.get("debit", 0.5)
    couleur = (0.18, 0.17, 0.16) if sombre else (0.70, 0.80, 0.92)   # vapeur bleutée : lisible sur fond clair
    for k in range(10):
        phase = (t * 0.35 + k / 10.0) % 1.0
        rayon = (0.3 + 1.6 * phase) * (0.5 + debit)
        position = source + Vector((1.5 * phase * math.sin(k), 1.0 * phase,
                                    HAUTEUR_PANACHE * phase))
        effet(f"FX-{anim['type']}-{cible.name}-{k}", "sphere", position, rayon, couleur,
              alpha=(1.0 - phase) * (0.75 if sombre else 0.65))


def nappe_gaz(anim, cible, t, progres):
    bas, haut = boite(cible)
    monte = anim["gaz"] in ("NH3", "CH4")
    etendue = anim.get("rayon_m", 5) * min(1.0, 0.15 + 4.0 * progres)
    souffle = 1.0 + 0.05 * math.sin(t * 1.3)
    hauteur = haut.z + 1.2 if monte else 0.45
    centre = Vector(((bas.x + haut.x) / 2, (bas.y + haut.y) / 2, hauteur))
    effet(f"FX-nappe-{cible.name}", "sphere", centre,
          (etendue * souffle, etendue * 0.8 * souffle, 0.7 if monte else 0.35),
          COULEURS_GAZ[anim["gaz"]], alpha=0.35)
    texte(f"FX-nappe-texte-{cible.name}", f"Fuite {anim['gaz']}",
          centre + Vector((0, -etendue * 0.8, 0.8)), taille=0.7, couleur=(0.45, 0.35, 0.0))
    # le détecteur se déclenche dès que la nappe l'atteint
    origine = _repos(cible, "sasi_couleur_repos", cible.color)
    alarme = progres > 0.02 and int(t * 3) % 2 == 0
    cible.color = (1.0, 0.0, 0.0, 1.0) if alarme else origine


def niveau(anim, cible, t, progres):
    bas, haut = boite(cible)
    taux = anim["de_pct"] + (anim["a_pct"] - anim["de_pct"]) * min(progres, 1.0)
    hauteur = haut.z - bas.z
    pied = Vector((haut.x + 0.5, (bas.y + haut.y) / 2, bas.z))
    effet(f"FX-niveau-tube-{cible.name}", "cylindre", pied, (0.18, 0.18, hauteur),
          (0.85, 0.92, 1.0), alpha=0.3)
    effet(f"FX-niveau-liquide-{cible.name}", "cylindre", pied,
          (0.14, 0.14, max(hauteur * taux / 100.0, 0.02)), (0.10, 0.35, 0.85))
    couleur = (0.9, 0.05, 0.05) if taux < 15 else (0.05, 0.20, 0.55)
    texte(f"FX-niveau-texte-{cible.name}", f"Niveau {taux:.0f} %",
          pied + Vector((0.9, 0, hauteur + 0.3)), taille=0.5, couleur=couleur)


def bourrage(anim, cible, t, progres):
    bas, haut = boite(cible)
    long_x = (haut.x - bas.x) >= (haut.y - bas.y)
    nombre = int(4 + 26 * min(1.0, progres * 2.0))
    alea = random.Random(cible.name)
    for k in range(30):
        nom = f"FX-bouteille-{cible.name}-{k}"
        if k >= nombre:
            continue
        le_long, en_travers = alea.uniform(0.0, 1.8), alea.uniform(-0.35, 0.35)
        couche = alea.choice((0, 0, 0, 1))
        renversee = alea.random() < 0.45
        if long_x:
            x, y = bas.x + 0.70 * (haut.x - bas.x) + le_long, (bas.y + haut.y) / 2 + en_travers
        else:
            x, y = (bas.x + haut.x) / 2 + en_travers, bas.y + 0.70 * (haut.y - bas.y) + le_long
        rotation = (math.pi / 2 if renversee else alea.uniform(-0.2, 0.2), 0.0,
                    alea.uniform(0, math.pi))
        effet(nom, "cylindre", Vector((x, y, haut.z + couche * 0.12 * ECHELLE_BOUTEILLES)),
              (0.035 * ECHELLE_BOUTEILLES, 0.035 * ECHELLE_BOUTEILLES,
               0.28 * ECHELLE_BOUTEILLES), (0.35, 0.18, 0.05), alpha=0.95,
              rotation=rotation)


def etincelles(anim, cible, t, progres):
    bas, haut = boite(cible)
    alea = random.Random(int(t * 12))
    for k in range(14):
        if alea.random() < 0.45:
            alea.random(), alea.random(), alea.random()
            continue
        position = Vector((alea.uniform(bas.x - 0.3, haut.x + 0.3),
                           bas.y - alea.uniform(0.0, 0.5),
                           alea.uniform(haut.z - 0.8, haut.z + 0.3)))
        effet(f"FX-etincelle-{cible.name}-{k}", "sphere", position,
              alea.uniform(0.03, 0.07), (1.0, 0.85, 0.35), lumineux=True)


def flamme(anim, cible, t, progres):
    bas, haut = boite(cible)
    facteur = anim.get("facteur", 1.5)
    for k in range(4):
        x = bas.x + (k + 0.5) / 4 * (haut.x - bas.x)
        vacillement = 1.0 + 0.18 * math.sin(t * 11 + k * 1.7)
        effet(f"FX-flamme-{cible.name}-{k}", "cone",
              Vector((x, (bas.y + haut.y) / 2, haut.z)),
              (0.30 * facteur, 0.30 * facteur, 1.1 * facteur * vacillement),
              (1.0, 0.42, 0.05), alpha=0.85, lumineux=True)


EFFETS = {"vibration": vibration, "vapeur": lambda a, c, t, p: panache(a, c, t, p, False),
          "fumee": lambda a, c, t, p: panache(a, c, t, p, True), "nappe_gaz": nappe_gaz,
          "niveau": niveau, "bourrage": bourrage, "etincelles": etincelles, "flamme": flamme}
PERSISTANTS = {"niveau"}              # gardent leur état final après leur fenêtre


def halo(objet, temperature, fiche_site, seuil_urgence):
    """Enveloppe d'échauffement, proportionnelle au dépassement de la plage normale."""
    haut_plage = fiche_site["plage_haute"]
    part = (temperature - haut_plage) / max(seuil_urgence - haut_plage, 1.0)
    if part <= 0.03:
        return
    part = min(part, 1.0)
    nom = f"FX-halo-{objet.name}"
    enveloppe = bpy.data.objects.get(nom)
    if enveloppe is None:
        enveloppe = bpy.data.objects.new(nom, objet.data)        # même maillage
        for emplacement in enveloppe.material_slots:            # toutes les pièces
            emplacement.link = "OBJECT"
            emplacement.material = materiau("SASI-Effet-Lumineux", True)
        collection().objects.link(enveloppe)
    bas, haut = boite(objet)
    centre = (bas + haut) / 2
    enveloppe.matrix_world = (Matrix.Translation(centre) @ Matrix.Scale(1.08, 4)
                              @ Matrix.Translation(-centre) @ objet.matrix_world)
    enveloppe.color = (1.0, 0.55 * (1 - part), 0.0, 0.15 + 0.4 * part)
    enveloppe.hide_viewport = enveloppe.hide_render = False
    _actifs.add(nom)


# ---------------------------------------------------------------- tic
def appliquer(fiche, minute, temperatures, site, t=None):
    """Met les effets du scénario dans l'état de la minute donnée."""
    import time
    t = time.monotonic() if t is None else t
    _actifs.clear()
    vibrants_avant = set(_vibrants)
    _vibrants.clear()

    for anim in fiche["animations"]:
        if minute < anim["debut_min"]:
            continue
        if minute > anim["fin_min"] and anim["type"] not in PERSISTANTS:
            continue
        cible = bpy.data.objects.get(anim["objet"])
        if cible is None:
            continue
        progres = (minute - anim["debut_min"]) / max(anim["fin_min"] - anim["debut_min"], 1e-6)
        EFFETS[anim["type"]](anim, cible, t, min(progres, 1.0))

    if not _thermique:
        for identifiant, temperature in (temperatures or {}).items():
            objet = bpy.data.objects.get(identifiant)
            if objet is not None:
                halo(objet, temperature, site.equipements[identifiant],
                     site.seuils_fixes(identifiant)[1])

    # ce qui ne joue plus revient au repos
    for nom in vibrants_avant - _vibrants:
        objet = bpy.data.objects.get(nom)
        if objet is not None and "sasi_position_repos" in objet:
            objet.location = Vector(objet["sasi_position_repos"])
    coll = bpy.data.collections.get(COLLECTION)
    for objet in (coll.objects if coll else ()):
        if objet.name not in _actifs:
            objet.hide_viewport = objet.hide_render = True
    if coll is not None and _thermique:
        # une caméra thermique ne voit ni jauge, ni texte, ni nappe de gaz
        coll.hide_viewport = coll.hide_render = True
    for objet in bpy.data.objects:
        if "sasi_couleur_repos" in objet and not any(
                a["type"] == "nappe_gaz" and a["objet"] == objet.name
                and a["debut_min"] <= minute <= a["fin_min"] for a in fiche["animations"]):
            objet.color = (*objet["sasi_couleur_repos"][:3], 1.0)


def effacer():
    """Retire tous les effets et remet chaque objet à sa place et à sa couleur."""
    quitter_vue_thermique()
    for objet in bpy.data.objects:
        if "sasi_position_repos" in objet:
            objet.location = Vector(objet["sasi_position_repos"])
            del objet["sasi_position_repos"]
        if "sasi_couleur_repos" in objet:
            objet.color = (*objet["sasi_couleur_repos"][:3], 1.0)
            del objet["sasi_couleur_repos"]
    coll = bpy.data.collections.get(COLLECTION)
    if coll is not None:
        for objet in list(coll.objects):
            donnees = objet.data
            bpy.data.objects.remove(objet)
            if isinstance(donnees, bpy.types.Curve) and donnees.users == 0:
                bpy.data.curves.remove(donnees)
        bpy.data.collections.remove(coll)
    _vibrants.clear()
    _actifs.clear()


# ---------------------------------------------------------------- vue thermique
def fer_chaud(temperature, t_min, t_max):
    x = min(max((temperature - t_min) / max(t_max - t_min, 1e-6), 0.0), 1.0)
    for (x0, c0), (x1, c1) in zip(FER_CHAUD, FER_CHAUD[1:]):
        if x <= x1:
            f = (x - x0) / (x1 - x0)
            return tuple(a + (b - a) * f for a, b in zip(c0, c1))
    return FER_CHAUD[-1][1]


MASQUES_THERMIQUES = ("Etiquettes", "Champs de vision", "Mesures en direct", COLLECTION)


def entrer_vue_thermique():
    if _thermique:
        return
    _thermique["couleurs"] = {o.name: tuple(o.color) for o in bpy.data.objects
                              if o.type in ("MESH", "FONT")}
    _thermique["collections"] = {}
    for nom in MASQUES_THERMIQUES:
        coll = bpy.data.collections.get(nom)
        if coll is not None:
            _thermique["collections"][nom] = coll.hide_viewport, coll.hide_render
            coll.hide_viewport = coll.hide_render = True
    _thermique["vues"] = []
    for fenetre in bpy.context.window_manager.windows:
        for zone in fenetre.screen.areas:
            if zone.type != "VIEW_3D":
                continue
            ombrage = zone.spaces.active.shading
            _thermique["vues"].append((ombrage, ombrage.type, ombrage.light,
                                       ombrage.color_type, ombrage.background_type,
                                       tuple(ombrage.background_color)))
            ombrage.type, ombrage.light, ombrage.color_type = "SOLID", "FLAT", "OBJECT"
            ombrage.background_type, ombrage.background_color = "VIEWPORT", (0.0, 0.0, 0.02)
    rendu = bpy.context.scene.display.shading
    _thermique["rendu"] = (bpy.context.scene.render.engine, rendu.light, rendu.color_type)
    monde = bpy.context.scene.world
    if monde is not None:                  # ciel froid : noir sur l'écran thermique
        _thermique["ciel"] = tuple(monde.color)
        monde.color = (0.0, 0.0, 0.02)
    bpy.context.scene.render.engine = "BLENDER_WORKBENCH"
    rendu.light, rendu.color_type = "FLAT", "OBJECT"


def colorer_thermique(temperatures, ambiances, site, t_min, t_max):
    """Colore la maquette selon la température : mesure simulée pour les
    équipements surveillés, ambiance de la zone (ou moyenne) pour le reste."""
    if not _thermique:
        return
    moyenne = (sum(ambiances.values()) / len(ambiances)) if ambiances else 28.0
    sol = fer_chaud(moyenne - 3.0, t_min, t_max)
    decor = fer_chaud(moyenne, t_min, t_max)
    for objet in bpy.data.objects:
        if objet.type != "MESH" or objet.name.startswith("FX-"):
            continue
        identifiant = objet.get("sasi_id")
        if identifiant and identifiant in temperatures:
            objet.color = (*fer_chaud(temperatures[identifiant], t_min, t_max), 1.0)
        elif objet.name.startswith(("SOL", "TERRAIN", "ROUTE", "ALLEE")) \
                or objet.name.endswith("-DALLE"):
            objet.color = (*sol, 1.0)
        else:
            objet.color = (*decor, 1.0)


def quitter_vue_thermique():
    if not _thermique:
        return
    for nom, couleur in _thermique.get("couleurs", {}).items():
        objet = bpy.data.objects.get(nom)
        if objet is not None:
            objet.color = couleur
    for nom, (vue, rendu) in _thermique.get("collections", {}).items():
        coll = bpy.data.collections.get(nom)
        if coll is not None:
            coll.hide_viewport, coll.hide_render = vue, rendu
    effets = bpy.data.collections.get(COLLECTION)
    if effets is not None and COLLECTION not in _thermique.get("collections", {}):
        effets.hide_viewport = effets.hide_render = False      # créée pendant la vue
    for ombrage, type_, lumiere, couleur, fond, teinte in _thermique.get("vues", []):
        try:
            ombrage.type, ombrage.light, ombrage.color_type = type_, lumiere, couleur
            ombrage.background_type, ombrage.background_color = fond, teinte
        except ReferenceError:            # vue fermée entre-temps
            pass
    if "ciel" in _thermique and bpy.context.scene.world is not None:
        bpy.context.scene.world.color = _thermique["ciel"]
    moteur, lumiere, couleur = _thermique.get("rendu", (None, None, None))
    if moteur:
        bpy.context.scene.render.engine = moteur
        bpy.context.scene.display.shading.light = lumiere
        bpy.context.scene.display.shading.color_type = couleur
    _thermique.clear()


def vue_thermique_active():
    return bool(_thermique)
