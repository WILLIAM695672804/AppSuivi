"""Télécharge les modèles 3D Sketchfab retenus dans catalogue.json.

Sketchfab exige un compte (gratuit) pour télécharger, même sous licence libre.
Le jeton se trouve sur https://sketchfab.com/settings/password (« API Token ») ;
il est lu dans l'environnement et n'est jamais écrit sur le disque :

    SKETCHFAB_TOKEN=xxxxxxxx python3 jumeau_blender/modeles_3d/telecharger.py
    python3 jumeau_blender/modeles_3d/telecharger.py --liste      # sans jeton

Fichiers écrits dans jumeau_blender/modeles_3d/fichiers/<uid>/, et la liste des
attributions exigées par la licence CC BY dans ATTRIBUTIONS.md.
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ICI = Path(__file__).resolve().parent
FICHIERS = ICI / "fichiers"
API = "https://api.sketchfab.com/v3/models/{uid}/download"


def modeles_sketchfab(catalogue):
    """{uid: fiche du modèle} pour chaque modèle Sketchfab du catalogue, sans doublon."""
    vus = {}
    for element in catalogue["elements"]:
        modele = element.get("modele_3d") or {}
        if modele.get("source") == "sketchfab":
            fiche = vus.setdefault(modele["uid"], dict(modele, objets=[]))
            fiche["objets"] += element["objets"]
    return vus


def glb_complet(chemin):
    """Un GLB annonce sa longueur dans son en-tête : un fichier interrompu ne la
    respecte pas."""
    import struct
    with open(chemin, "rb") as flux:
        entete = flux.read(12)
    if len(entete) < 12 or entete[:4] != b"glTF":
        return False
    return struct.unpack("<I", entete[8:12])[0] == chemin.stat().st_size


def deja_present(uid):
    dossier = FICHIERS / uid
    if (dossier / "modele.glb").exists():
        return glb_complet(dossier / "modele.glb")
    return dossier.is_dir() and any(dossier.rglob("*.gltf"))


def telecharger(uid, jeton):
    requete = urllib.request.Request(API.format(uid=uid), headers={
        "Authorization": f"Token {jeton}", "User-Agent": "sasi-jumeau/1.0"})
    with urllib.request.urlopen(requete, timeout=60) as reponse:
        offres = json.load(reponse)
    format_ = "glb" if "glb" in offres else "gltf"
    url = offres[format_]["url"]
    dossier = FICHIERS / uid
    dossier.mkdir(parents=True, exist_ok=True)
    cible = dossier / ("modele.glb" if format_ == "glb" else "archive.zip")
    partiel = cible.with_suffix(cible.suffix + ".part")
    if cible.exists() and not partiel.exists():        # reste d'un téléchargement interrompu
        cible.rename(partiel)
    deja = partiel.stat().st_size if partiel.exists() else 0
    entetes = {"User-Agent": "sasi-jumeau/1.0"}
    if deja:
        entetes["Range"] = f"bytes={deja}-"              # reprise : seuls les octets manquants
    with urllib.request.urlopen(urllib.request.Request(url, headers=entetes), timeout=600) as flux:
        mode = "ab" if deja and flux.status == 206 else "wb"
        if deja:
            print(f"  reprise à {deja / 1e6:.1f} Mo" if mode == "ab" else "  reprise refusée : nouveau départ")
        with open(partiel, mode) as sortie:
            while bloc := flux.read(1 << 20):
                sortie.write(bloc)
    partiel.rename(cible)
    if format_ == "glb" and not glb_complet(cible):
        cible.rename(partiel)
        raise ValueError("fichier incomplet : relancer la commande pour reprendre")
    if format_ == "gltf":
        with zipfile.ZipFile(cible) as archive:
            for membre in archive.namelist():          # refuse les chemins qui sortent du dossier
                if membre.startswith("/") or ".." in Path(membre).parts:
                    raise ValueError(f"chemin suspect dans l'archive : {membre}")
            archive.extractall(dossier)
        cible.unlink()
    return format_, sum(f.stat().st_size for f in dossier.rglob("*") if f.is_file())


def ecrire_attributions(modeles):
    lignes = ["# Attributions des modèles 3D", "",
              "Modèles publiés sous licence Creative Commons Attribution (CC BY 4.0) :",
              "toute diffusion d'images ou de fichiers du jumeau doit citer leurs auteurs.", ""]
    for fiche in modeles.values():
        lignes.append(f"- « {fiche['titre']} » par {fiche['auteur']} ({fiche.get('profil', '')}), "
                      f"{fiche['licence']}, {fiche['url']} — utilisé pour {', '.join(fiche['objets'])}")
    lignes += ["", "Licence : https://creativecommons.org/licenses/by/4.0/deed.fr", ""]
    (ICI / "ATTRIBUTIONS.md").write_text("\n".join(lignes), encoding="utf-8")


def principal():
    parseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parseur.add_argument("--liste", action="store_true", help="afficher les modèles sans télécharger")
    parseur.add_argument("--forcer", action="store_true", help="retélécharger même si présent")
    arguments = parseur.parse_args()

    catalogue = json.loads((ICI / "catalogue.json").read_text(encoding="utf-8"))
    modeles = modeles_sketchfab(catalogue)
    ecrire_attributions(modeles)
    if arguments.liste:
        for uid, fiche in modeles.items():
            etat = "présent" if deja_present(uid) else "à télécharger"
            print(f"{etat:14s} {fiche['titre'][:45]:45s} {fiche['faces']:>9} faces  → {', '.join(fiche['objets'])}")
        return 0

    jeton = os.environ.get("SKETCHFAB_TOKEN", "").strip()
    if not jeton:
        print("Jeton absent : définir SKETCHFAB_TOKEN (voir l'en-tête de ce fichier).", file=sys.stderr)
        return 2
    echecs = 0
    for uid, fiche in modeles.items():
        if deja_present(uid) and not arguments.forcer:
            print(f"déjà présent   {fiche['titre']}")
            continue
        try:
            format_, taille = telecharger(uid, jeton)
            print(f"téléchargé     {fiche['titre']} ({format_}, {taille / 1e6:.1f} Mo)")
        except urllib.error.HTTPError as erreur:
            echecs += 1
            motif = "jeton refusé" if erreur.code in (401, 403) else f"HTTP {erreur.code}"
            print(f"ÉCHEC          {fiche['titre']} : {motif}", file=sys.stderr)
        except (OSError, ValueError, KeyError) as erreur:
            echecs += 1
            print(f"ÉCHEC          {fiche['titre']} : {erreur}", file=sys.stderr)
    print(f"\nAttributions : {ICI / 'ATTRIBUTIONS.md'}")
    return 1 if echecs else 0


if __name__ == "__main__":
    sys.exit(principal())
