"""Contours des équipements sur l'image de chaque caméra (cahier technique, 5.3).

Un contour est un polygone dans le repère de l'image thermique (640 × 480
points). Il indique au connecteur quelle partie de l'image appartient à quel
équipement. Un équipement n'a qu'un contour par caméra.

Rangés dans retours/<site>_contours.json (volume conservé en production),
écriture atomique ; recopiés dans la table zone_image quand la base existe.
Bibliothèque standard seulement.
"""

import json
import os
import threading
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
LARGEUR, HAUTEUR = 640, 480
POINTS_MIN, POINTS_MAX = 3, 100


class RegistreContours:
    def __init__(self, site, dossier=None):
        self.site = site
        dossier = Path(dossier or os.environ.get("SASI_RETOURS", RACINE / "retours"))
        self.chemin = dossier / f"{site.identifiant.lower()}_contours.json"
        self._verrou = threading.Lock()

    def _lire(self):
        try:
            return json.loads(self.chemin.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def lire(self, camera):
        """{"contours": [{equipement, points}], "modifie_le", "modifie_par"} d'une caméra."""
        return self._lire().get(camera, {"contours": [], "modifie_le": None,
                                         "modifie_par": None})

    def valider(self, camera, contours):
        """Contours propres, ou ValueError avec la liste des problèmes."""
        attendus = {e for e in self.site.liste() if self.site.camera(e) == camera}
        if not attendus:
            raise KeyError(camera)
        problemes, propres, vus = [], [], set()
        for rang, contour in enumerate(contours or [], start=1):
            equipement = (contour or {}).get("equipement")
            points = (contour or {}).get("points") or []
            if equipement not in attendus:
                problemes.append(f"Contour {rang} : équipement absent de {camera} ({equipement}).")
                continue
            if equipement in vus:
                problemes.append(f"{equipement} a deux contours.")
                continue
            if not POINTS_MIN <= len(points) <= POINTS_MAX:
                problemes.append(f"{equipement} : {POINTS_MIN} à {POINTS_MAX} points.")
                continue
            try:
                propres_points = [[int(round(float(x))), int(round(float(y)))] for x, y in points]
            except (TypeError, ValueError):
                problemes.append(f"{equipement} : points illisibles.")
                continue
            if any(not (0 <= x <= LARGEUR and 0 <= y <= HAUTEUR) for x, y in propres_points):
                problemes.append(f"{equipement} : un point sort de l'image {LARGEUR} × {HAUTEUR}.")
                continue
            vus.add(equipement)
            propres.append({"equipement": equipement, "points": propres_points})
        if problemes:
            raise ValueError(" ".join(problemes))
        return propres

    def enregistrer(self, camera, contours, par):
        propres = self.valider(camera, contours)
        with self._verrou:
            tout = self._lire()
            tout[camera] = {"contours": propres,
                            "modifie_le": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                            "modifie_par": par}
            self.chemin.parent.mkdir(parents=True, exist_ok=True)
            provisoire = self.chemin.with_suffix(".tmp")
            provisoire.write_text(json.dumps(tout, ensure_ascii=False, indent=1), "utf-8")
            os.replace(provisoire, self.chemin)
        return self.lire(camera)

    def nombre(self, camera):
        return len(self.lire(camera)["contours"])
