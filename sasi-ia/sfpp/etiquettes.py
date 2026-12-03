"""Registre des étiquettes C0–C4 posées par les équipes (cycle d'apprentissage).

Le document SFPP impose une boucle contrôlée : acquisition, prédiction,
validation de l'événement par les opérateurs et les inspections, étiquetage,
puis mise à jour contrôlée du modèle. Ce registre tient l'étiquetage : chaque
étiquette couvre une période d'un équipement, avec sa classe, son auteur et
son origine. Seules ces périodes servent à l'apprentissage en ligne.

Fichier : retours/<site>_etiquettes.json (écriture atomique).
"""

import json
import os
import threading
import time
from pathlib import Path

from sfpp.grandeurs import CLASSES

RACINE = Path(__file__).resolve().parents[1]
ORIGINES = ("operateur", "inspection", "laboratoire", "jumeau")
DUREE_MAX_S = 30 * 86400


class RegistreEtiquettes:
    def __init__(self, site, dossier=None, horloge=time.time):
        self.site = site
        self.horloge = horloge
        dossier = Path(dossier or os.environ.get("SASI_RETOURS") or RACINE / "retours")
        dossier.mkdir(parents=True, exist_ok=True)
        self.chemin = dossier / f"{site.identifiant.lower()}_etiquettes.json"
        self._verrou = threading.Lock()

    def _lire(self):
        if not self.chemin.exists():
            return []
        return json.loads(self.chemin.read_text("utf-8"))

    def _ecrire(self, etiquettes):
        provisoire = self.chemin.with_suffix(".tmp")
        provisoire.write_text(json.dumps(etiquettes, ensure_ascii=False, indent=1), "utf-8")
        os.replace(provisoire, self.chemin)

    def ajouter(self, equipement, debut, fin, classe, par, origine="operateur",
                scenario=None, alerte=None, commentaire=""):
        if equipement not in self.site.equipements:
            raise ValueError(f"Équipement inconnu : {equipement}")
        if classe not in CLASSES:
            raise ValueError(f"Classe inconnue : {classe} (attendu : {', '.join(CLASSES)})")
        if origine not in ORIGINES:
            raise ValueError(f"Origine inconnue : {origine}")
        debut, fin = float(debut), float(fin)
        if fin < debut:
            raise ValueError("La fin précède le début.")
        if fin - debut > DUREE_MAX_S:
            raise ValueError("Une étiquette couvre au plus 30 jours.")
        if fin > self.horloge() + 60:
            raise ValueError("On n'étiquette pas l'avenir.")
        if classe == "C3" and origine == "operateur" and not (commentaire or "").strip():
            raise ValueError("Un événement confirmé (C3) doit être documenté.")
        with self._verrou:
            etiquettes = self._lire()
            fiche = {"id": f"E-{len(etiquettes) + 1:05d}", "equipement": equipement,
                     "debut": debut, "fin": fin, "classe": classe, "scenario": scenario,
                     "origine": origine, "alerte": alerte, "par": par,
                     "commentaire": (commentaire or "").strip(), "cree_le": self.horloge(),
                     "appris": False}
            etiquettes.append(fiche)
            self._ecrire(etiquettes)
        return fiche

    def toutes(self, equipement=None):
        return [e for e in self._lire() if equipement is None or e["equipement"] == equipement]

    def a_apprendre(self, equipement):
        return [e for e in self.toutes(equipement) if not e["appris"]]

    def marquer_apprises(self, identifiants):
        with self._verrou:
            etiquettes = self._lire()
            for e in etiquettes:
                if e["id"] in identifiants:
                    e["appris"] = True
            self._ecrire(etiquettes)

    @staticmethod
    def classe_a(etiquettes, instants):
        """Classe validée de chaque instant (None si aucune étiquette ne le couvre)."""
        classes = [None] * len(instants)
        for e in etiquettes:
            for i, t in enumerate(instants):
                if e["debut"] <= t <= e["fin"]:
                    classes[i] = e["classe"]
        return classes
