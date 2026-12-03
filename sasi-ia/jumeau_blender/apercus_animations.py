"""Aperçus des animations : une image par effet de chaque scénario, plus la vue
thermique de la caméra de la zone au milieu de la panne principale.

    ~/Téléchargements/blender-5.3.0-linux-x64/blender -b jumeau_blender/usine_SIM01.blend \
        -P jumeau_blender/apercus_animations.py -- <dossier de sortie> [scénario…]

Sans écran, en EEVEE (quelques secondes par image). Sert aussi de contrôle :
une animation qui lève une erreur interrompt le programme.
"""

import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jumeau_blender import animations, scenarios                # noqa: E402
from jumeau_blender import extension_sasi as extension           # noqa: E402


def camera_essai():
    camera = bpy.data.objects.get("APERCU")
    if camera is None:
        camera = bpy.data.objects.new("APERCU", bpy.data.cameras.new("APERCU"))
        bpy.context.scene.collection.objects.link(camera)
        camera.data.lens, camera.data.clip_start = 35, 0.5
    return camera


def viser(nom):
    """Cadre l'objet depuis le sud-est, à une distance proportionnelle à sa taille."""
    bas, haut = animations.boite(bpy.data.objects[nom])
    centre, taille = (bas + haut) / 2, max(haut - bas)
    recul = max(12.0, taille * 1.4)
    camera = camera_essai()
    camera.location = centre + Vector((recul * 0.45, -recul, recul * 0.55))
    camera.rotation_euler = (centre - camera.location).to_track_quat("-Z", "Y").to_euler()
    return camera


def a_la_minute(fiche, minute):
    extension.effacer_maquette()
    session = extension.Session(fiche, None, None, 0, hors_ligne=True)
    extension.SESSION = session
    while session.deroulement.ecoule_s < minute * 60 and not session.deroulement.fini:
        session.dernier = session.deroulement.avancer()
    extension.appliquer(session)
    return session


def rendre(chemin):
    scene = bpy.context.scene
    scene.render.filepath = str(chemin)
    bpy.ops.render.render(write_still=True)
    print(f"  {chemin.name}", flush=True)


def principal():
    arguments = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    sortie = Path(arguments[0] if arguments else "apercus_animations").resolve()
    choisis = set(arguments[1:])
    sortie.mkdir(parents=True, exist_ok=True)
    extension.register()
    scene = bpy.context.scene
    scene.render.resolution_x, scene.render.resolution_y = 960, 600
    scene.eevee.taa_render_samples = 16
    champs = bpy.data.collections.get("Champs de vision")

    for chemin in scenarios.chemins():
        fiche = scenarios.charger(chemin)
        if choisis and fiche["id"] not in choisis:
            continue
        for rang, anim in enumerate(fiche["animations"], 1):
            fin = anim["fin_min"] if anim["type"] in animations.PERSISTANTS else \
                (anim["debut_min"] + anim["fin_min"]) / 2
            a_la_minute(fiche, fin)
            scene.camera = viser(anim["objet"])
            if champs is not None:
                champs.hide_render = False
            rendre(sortie / f"{fiche['id']}_{rang}_{anim['type']}.png")
        if fiche["pannes"] and fiche["zone"]:
            panne = fiche["pannes"][0]
            a_la_minute(fiche, panne["debut_min"] + panne["duree_min"] * 0.8)
            scene.sasi_vue_thermique = True
            extension.appliquer(extension.SESSION)
            scene.camera = bpy.data.objects[f"CAM-Z{fiche['zone']}"]
            rendre(sortie / f"{fiche['id']}_thermique_CAM-Z{fiche['zone']}.png")
            scene.sasi_vue_thermique = False
    extension.effacer_maquette()


principal()
