"""Remplace la géométrie procédurale des équipements et capteurs par les modèles 3D
du catalogue (modeles_3d/catalogue.json).

Seul le maillage change : nom de l'objet, propriétés SASI, collection, couleur
pilotée par l'extension (obj.color) et halo d'échauffement restent intacts. Le
maillage procédural est conservé dans le fichier (utilisateur factice) et son nom
noté dans la propriété « sasi_maillage_procedural ». La maquette d'origine n'est
jamais écrasée.

    blender -b jumeau_blender/usine_SIM01.blend -P jumeau_blender/importer_modeles.py -- \\
        jumeau_blender/usine_SIM01_modeles.blend [--materiaux-origine] [--seulement Z3-PTR-01,...]

--materiaux-origine garde les matériaux des modèles importés (pour la vitrine) ;
par défaut, tout prend le matériau SASI de l'objet, dont la couleur suit l'avis de
SASI. Modèles Sketchfab : télécharger d'abord avec modeles_3d/telecharger.py.
"""

import json
import math
import re
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

ICI = Path(__file__).resolve().parent
MODELES = ICI / "modeles_3d"
RAYON_POTELET = 0.035


# ---------------------------------------------------------------- arguments
def lire_arguments():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if not args or args[0].startswith("--"):
        raise SystemExit("Usage : ... -P importer_modeles.py -- sortie.blend [--materiaux-origine] [--seulement A,B]")
    reglages = {"sortie": Path(args[0]).resolve(), "origine": "--materiaux-origine" in args, "seulement": None}
    if "--seulement" in args:
        reglages["seulement"] = set(args[args.index("--seulement") + 1].split(","))
    return reglages


# ---------------------------------------------------------------- fichiers
def fichier_du_modele(modele):
    if modele["source"] == "sketchfab":
        dossier = MODELES / "fichiers" / modele["uid"]
        glb = dossier / "modele.glb"
        if glb.exists():                            # un GLB interrompu n'a pas la longueur annoncée
            with open(glb, "rb") as flux:
                entete = flux.read(12)
            complet = entete[:4] == b"glTF" and int.from_bytes(entete[8:12], "little") == glb.stat().st_size
            return glb if complet else None
        for motif in ("*.glb", "*.gltf"):
            trouves = sorted(dossier.rglob(motif)) if dossier.is_dir() else []
            if trouves:
                return trouves[0]
        return None
    if modele["source"] == "fichier":
        chemin = (MODELES / modele["chemin"]).resolve()
        return chemin if chemin.exists() else None
    return None


def importer(chemin, modele):
    """Importe le fichier ; renvoie les nouveaux objets."""
    avant = set(bpy.data.objects)
    suffixe = chemin.suffix.lower()
    if suffixe in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(chemin))
    elif suffixe == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(chemin))
    elif suffixe == ".obj":
        bpy.ops.wm.obj_import(filepath=str(chemin))
    elif suffixe in (".usd", ".usda", ".usdc", ".usdz"):
        bpy.ops.wm.usd_import(filepath=str(chemin))
    elif suffixe == ".stl":
        bpy.ops.wm.stl_import(filepath=str(chemin))
    elif suffixe == ".blend":
        motif = re.compile(modele.get("prendre", ".*"))
        with bpy.data.libraries.load(str(chemin), link=False) as (source, cible):
            cible.objects = [nom for nom in source.objects if motif.search(nom)]
        for objet in cible.objects:
            if objet is not None and not objet.users_collection:
                bpy.context.scene.collection.objects.link(objet)
    else:
        raise ValueError(f"format non pris en charge : {suffixe}")
    return [o for o in bpy.data.objects if o not in avant]


# ---------------------------------------------------------------- géométrie
def boite(maillage):
    n = len(maillage.vertices)
    co = np.empty(n * 3, dtype=np.float64)
    maillage.vertices.foreach_get("co", co)
    co = co.reshape(n, 3)
    return Vector(co.min(axis=0)), Vector(co.max(axis=0))


def boite_monde(objets, depsgraph):
    points = []
    for objet in objets:
        evalue = objet.evaluated_get(depsgraph)
        points += [objet.matrix_world @ Vector(c) for c in evalue.bound_box]
    mn = Vector((min(p.x for p in points), min(p.y for p in points), min(p.z for p in points)))
    mx = Vector((max(p.x for p in points), max(p.y for p in points), max(p.z for p in points)))
    return mn, mx


def fusionner(objets, exclure, exclure_materiaux=None):
    """Un seul maillage, en coordonnées monde, à partir des objets importés.
    Écarte les silhouettes humaines, sols et décors nommés, et les plans de sol
    très plats et très étendus."""
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    mailles = [o for o in objets if o.type == "MESH" and not exclure.search(o.name.lower())]
    if not mailles:
        raise ValueError("aucun maillage utilisable dans le fichier importé")
    mn, mx = boite_monde(mailles, depsgraph)
    emprise = max((mx.x - mn.x) * (mx.y - mn.y), 1e-9)
    garde = []
    for objet in mailles:
        a, b = boite_monde([objet], depsgraph)
        plat = (b.z - a.z) < 0.01 * max(b.x - a.x, b.y - a.y, 1e-9)
        if plat and (b.x - a.x) * (b.y - a.y) > 0.5 * emprise:
            continue                                        # plan de sol
        garde.append(objet)
    ecartes = len(mailles) - len(garde)

    materiaux, bm = [], bmesh.new()
    for objet in garde:
        temporaire = bpy.data.meshes.new_from_object(objet.evaluated_get(depsgraph))
        temporaire.transform(objet.matrix_world)
        table = []
        for emplacement in objet.material_slots or [None]:
            materiau = emplacement.material if emplacement else None
            if materiau not in materiaux:
                materiaux.append(materiau)
            table.append(materiaux.index(materiau))
        n = len(temporaire.polygons)
        if n:
            index = np.empty(n, dtype=np.int32)
            temporaire.polygons.foreach_get("material_index", index)
            index = np.asarray(table, dtype=np.int32)[np.clip(index, 0, len(table) - 1)]
            temporaire.polygons.foreach_set("material_index", index)
        bm.from_mesh(temporaire)
        bpy.data.meshes.remove(temporaire)
    if exclure_materiaux:                       # personnages, décors : par matériau
        motif = re.compile(exclure_materiaux)
        rejetes = {i for i, m in enumerate(materiaux) if m is not None and motif.search(m.name)}
        if rejetes:
            bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index in rejetes], context="FACES")
            bmesh.ops.delete(bm, geom=[e for e in bm.edges if not e.link_faces], context="EDGES")
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_edges], context="VERTS")
            ecartes += len(rejetes)
    maillage = bpy.data.meshes.new("import")
    bm.to_mesh(maillage)
    bm.free()
    for materiau in materiaux:
        maillage.materials.append(materiau)
    return maillage, len(garde), ecartes


def _decimer(maillage, reglage):
    temporaire = bpy.data.objects.new("allegement", maillage)
    bpy.context.scene.collection.objects.link(temporaire)
    modificateur = temporaire.modifiers.new("Allegement", "DECIMATE")
    reglage(modificateur)
    bpy.context.view_layer.update()
    allege = bpy.data.meshes.new_from_object(temporaire.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(temporaire)
    bpy.data.meshes.remove(maillage)
    return allege


def triangles(maillage):
    maillage.calc_loop_triangles()
    return len(maillage.loop_triangles)


def alleger(maillage, budget):
    """Réduit le maillage sous « budget » triangles. D'abord la fusion des faces
    coplanaires (sans perte de forme, adaptée aux modèles de CAO), puis, s'il le
    faut encore, une réduction par effondrement d'arêtes, jamais sous 25 %."""
    if triangles(maillage) <= budget:
        return maillage

    def plan(m):
        m.decimate_type = "DISSOLVE"
        m.angle_limit = math.radians(4)
        m.delimit = {"MATERIAL", "SEAM", "SHARP"}
    maillage = _decimer(maillage, plan)
    restant = triangles(maillage)
    if restant > budget:
        def effondrement(m):
            m.decimate_type = "COLLAPSE"
            m.ratio = max(0.25, budget / restant)
            m.use_collapse_triangulate = True
        maillage = _decimer(maillage, effondrement)
    return maillage


def transformer(maillage, matrice):
    maillage.transform(matrice)
    maillage.update()


def aligner_axe_long(maillage, cible_dim):
    """Tourne d'un quart de tour si l'axe horizontal le plus long ne coïncide pas."""
    mn, mx = boite(maillage)
    dim = mx - mn
    if (cible_dim.x >= cible_dim.y) != (dim.x >= dim.y):
        transformer(maillage, Matrix.Rotation(math.radians(90), 4, "Z"))


def poser(maillage, point_bas):
    """Place le centre du dessous de la boîte englobante sur point_bas."""
    mn, mx = boite(maillage)
    depart = Vector(((mn.x + mx.x) / 2, (mn.y + mx.y) / 2, mn.z))
    transformer(maillage, Matrix.Translation(point_bas - depart))


def ajouter_potelet(maillage, x, y, z_bas, z_haut, index_materiau):
    if z_haut - z_bas < 0.05:
        return
    bm = bmesh.new()
    bm.from_mesh(maillage)
    resultat = bmesh.ops.create_cone(bm, cap_ends=True, segments=12, radius1=RAYON_POTELET,
                                     radius2=RAYON_POTELET, depth=z_haut - z_bas,
                                     matrix=Matrix.Translation((x, y, (z_bas + z_haut) / 2)))
    for face in {f for v in resultat["verts"] for f in v.link_faces}:
        face.material_index = index_materiau
    bm.to_mesh(maillage)
    bm.free()


def adapter(base, cible, element):
    """Copie du maillage importé, orientée, mise à l'échelle et posée dans le
    gabarit de l'objet cible (coordonnées locales de la cible)."""
    maillage = base.copy()
    tmn, tmx = boite(cible.data)
    tdim = tmx - tmn
    bas_centre = Vector(((tmn.x + tmx.x) / 2, (tmn.y + tmx.y) / 2, tmn.z))
    mode = element.get("ajustement", "gabarit")
    if element.get("rotation_z_deg"):
        transformer(maillage, Matrix.Rotation(math.radians(element["rotation_z_deg"]), 4, "Z"))
    if mode != "sommet":
        aligner_axe_long(maillage, tdim)
    mn, mx = boite(maillage)
    dim = mx - mn

    if mode == "gabarit":
        echelle = min(tdim.x / dim.x, tdim.y / dim.y, tdim.z / dim.z)
    elif mode == "hauteur":
        echelle = tdim.z / dim.z
    elif mode == "repetition":                      # modules alignés sur la longueur
        long_x = tdim.x >= tdim.y
        echelle = min((tdim.y if long_x else tdim.x) / (dim.y if long_x else dim.x), tdim.z / dim.z)
        transformer(maillage, Matrix.Scale(echelle, 4))
        mn, mx = boite(maillage)
        pas = (mx - mn).x if long_x else (mx - mn).y
        longueur = tdim.x if long_x else tdim.y
        nombre = max(1, int(longueur // pas))
        bm = bmesh.new()
        for k in range(nombre):
            decalage = (k - (nombre - 1) / 2) * pas
            module = maillage.copy()
            module.transform(Matrix.Translation((decalage, 0, 0) if long_x else (0, decalage, 0)))
            bm.from_mesh(module)
            bpy.data.meshes.remove(module)
        bm.to_mesh(maillage)
        bm.free()
        poser(maillage, bas_centre)
        return maillage, echelle, f"{nombre} modules"
    elif mode == "sommet":                          # appareil en tête d'un potelet
        if element.get("cotes_mm"):
            echelle = max(element["cotes_mm"]) / 1000 / max(dim)
        else:
            echelle = element["hauteur_appareil_m"] / dim.z
        transformer(maillage, Matrix.Scale(echelle, 4))
        mn, mx = boite(maillage)
        hauteur = (mx - mn).z
        poser(maillage, Vector((bas_centre.x, bas_centre.y, tmx.z - hauteur)))
        if not element.get("_origine"):
            index = 0
        else:
            index = len(maillage.materials)
            maillage.materials.append(materiau_potelet())
        ajouter_potelet(maillage, bas_centre.x, bas_centre.y, tmn.z, tmx.z - hauteur, index)
        return maillage, echelle, f"appareil {hauteur * 1000:.0f} mm de haut"
    else:
        raise ValueError(f"ajustement inconnu : {mode}")
    transformer(maillage, Matrix.Scale(echelle, 4))
    poser(maillage, bas_centre)
    return maillage, echelle, ""


def materiau_potelet():
    materiau = bpy.data.materials.get("SASI-Potelet")
    if materiau is None:
        materiau = bpy.data.materials.new("SASI-Potelet")
        materiau.diffuse_color = (0.45, 0.47, 0.5, 1.0)
        materiau.metallic = 0.8
        materiau.roughness = 0.45
    return materiau


# ---------------------------------------------------------------- FLIR A70
def maillage_flir_a70(cible, cotes_mm):
    """Corps de la FLIR A70 aux cotes constructeur (L × l × h), objectif vers
    l'axe de visée de la caméra parente (−Z local de l'objet caméra)."""
    longueur, largeur, hauteur = (c / 1000 for c in cotes_mm)
    bm = bmesh.new()
    corps = bmesh.ops.create_cube(bm, size=1.0)["verts"]
    bmesh.ops.scale(bm, vec=(largeur, hauteur, longueur), verts=corps)
    objectif = bmesh.ops.create_cone(bm, cap_ends=True, segments=24, radius1=0.019, radius2=0.017,
                                     depth=0.022, matrix=Matrix.Translation((0, 0, -longueur / 2 - 0.011)))
    pied = bmesh.ops.create_cube(bm, size=1.0)["verts"]          # étrier de fixation
    bmesh.ops.scale(bm, vec=(0.04, 0.10, 0.03), verts=pied)
    bmesh.ops.translate(bm, vec=(0, hauteur / 2 + 0.05, 0.02), verts=pied)
    del objectif
    camera = cible.parent
    if camera is not None:
        visee_monde = camera.matrix_world.to_3x3() @ Vector((0, 0, -1))
        haut_monde = camera.matrix_world.to_3x3() @ Vector((0, 1, 0))
    else:
        visee_monde, haut_monde = Vector((0, 0, -1)), Vector((0, 1, 0))
    inverse = cible.matrix_world.to_3x3().inverted()
    visee, haut = (inverse @ visee_monde).normalized(), (inverse @ haut_monde).normalized()
    cote = visee.cross(haut).normalized()
    haut = cote.cross(visee).normalized()
    rotation = Matrix((cote, haut, -visee)).transposed().to_4x4()
    tmn, tmx = boite(cible.data)
    bmesh.ops.transform(bm, matrix=Matrix.Translation((tmn + tmx) / 2) @ rotation, verts=bm.verts)
    maillage = bpy.data.meshes.new(f"{cible.name}-FLIR-A70")
    bm.to_mesh(maillage)
    bm.free()
    return maillage


# ---------------------------------------------------------------- remplacement
def epurer(maillage):
    """Maquette de travail : la couleur vient de SASI, pas des textures. On retire
    UV, couleurs de sommets et normales personnalisées (l'essentiel du poids) et
    l'on recalcule les arêtes vives par angle pour garder un ombrage net."""
    while maillage.uv_layers:
        maillage.uv_layers.remove(maillage.uv_layers[0])
    for attribut in [a.name for a in maillage.color_attributes]:
        maillage.color_attributes.remove(maillage.color_attributes[attribut])
    if "custom_normal" in maillage.attributes:
        maillage.attributes.remove(maillage.attributes["custom_normal"])
    maillage.set_sharp_from_angle(angle=math.radians(35))


def remplacer(cible, maillage, element, origine):
    ancien = cible.data
    ancien.use_fake_user = True
    if not origine or not maillage.materials:
        materiau = ancien.materials[0] if ancien.materials else None
        maillage.materials.clear()
        maillage.materials.append(materiau)
        n = len(maillage.polygons)
        maillage.polygons.foreach_set("material_index", np.zeros(n, dtype=np.int32))
        epurer(maillage)
    maillage.name = f"{cible.name}-modele"
    cible.data = maillage
    cible["sasi_maillage_procedural"] = ancien.name
    modele = element["modele_3d"]
    cible["sasi_modele_3d"] = (f"{modele.get('titre', modele.get('type'))} — {modele.get('auteur', 'SASI')} "
                               f"({modele.get('licence', 'géométrie SASI')})")
    reference = element.get("reference", {})
    if reference.get("modele", "—") != "—":
        cible["sasi_reference_constructeur"] = f"{reference['fabricant']} {reference['modele']}"


def principal():
    reglages = lire_arguments()
    catalogue = json.loads((MODELES / "catalogue.json").read_text(encoding="utf-8"))
    exclure = re.compile("|".join(re.escape(m) for m in catalogue["exclure_motifs"]))
    budget = catalogue.get("budget_faces", 60000)
    bilan = []

    for element in catalogue["elements"]:
        objets = [n for n in element["objets"] if not reglages["seulement"] or n in reglages["seulement"]]
        if not objets:
            continue
        modele = element.get("modele_3d")
        if modele is None:
            bilan += [(n, "conservé", element.get("motif", "")) for n in objets]
            continue
        cibles = [bpy.data.objects.get(n) for n in objets]
        absents = [n for n, c in zip(objets, cibles) if c is None or c.type != "MESH"]
        bilan += [(n, "ABSENT", "objet introuvable dans la maquette") for n in absents]
        cibles = [c for c in cibles if c is not None and c.type == "MESH"]

        if modele["source"] == "procedural" and modele.get("type") == "flir_a70":
            for cible in cibles:
                remplacer(cible, maillage_flir_a70(cible, element["cotes_mm"]), element, False)
                bilan.append((cible.name, "remplacé", "FLIR A70 aux cotes constructeur 107 × 67 × 57 mm"))
            continue

        chemin = fichier_du_modele(modele)
        if chemin is None:
            bilan += [(c.name, "en attente", "modèle non téléchargé (modeles_3d/telecharger.py)") for c in cibles]
            continue
        try:
            importes = importer(chemin, modele)
            base, gardes, ecartes = fusionner(importes, exclure, modele.get("exclure_materiaux"))
            faces_source = len(base.polygons)
            base = alleger(base, budget)
            bpy.data.batch_remove(importes)
        except (RuntimeError, ValueError) as erreur:
            bilan += [(c.name, "ÉCHEC", str(erreur)[:120]) for c in cibles]
            continue
        element["_origine"] = reglages["origine"]
        element["_budget"] = budget
        for cible in cibles:
            maillage, echelle, note = adapter(base, cible, element)
            remplacer(cible, maillage, element, reglages["origine"])
            bilan.append((cible.name, "remplacé",
                          f"{modele['titre'][:38]} — {faces_source} → {len(maillage.polygons)} faces, "
                          f"échelle {echelle:.3g}, {gardes} pièces ({ecartes} écartées : objets ou matériaux) {note}".rstrip()))
        bpy.data.meshes.remove(base)

    bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
    print("\n  Objet              État        Détail")
    for nom, etat, detail in bilan:
        print(f"  {nom:18s} {etat:11s} {detail}")
    bpy.ops.wm.save_as_mainfile(filepath=str(reglages["sortie"]), compress=True)
    print(f"\n  Maquette écrite : {reglages['sortie']}")


if __name__ == "__main__":
    principal()
