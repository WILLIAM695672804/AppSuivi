"""Bons d'intervention : de l'alerte à l'action, puis à la preuve (A-05).

Selon une étude Deloitte citée par la presse spécialisée, la plupart des
industriels qui surveillent leurs machines n'automatisent pas le passage de
l'alerte à l'intervention : l'information se perd entre l'écran et l'atelier.
Ici, un bon se crée depuis l'alerte en un geste, avec le diagnostic du moment
figé dedans (températures, cause probable, critère NETA, action conseillée,
image), puis se suit jusqu'à sa fin.

Statuts : ouvert → en_cours → termine, ou annule. Chaque changement est
journalisé dans le bon lui-même (qui, quand, quoi). Les bons sont conservés
dans retours/<site>_interventions.json, à côté des retours du terrain.
"""

import json
import os
import threading
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
DOSSIER = Path(os.environ.get("SASI_RETOURS", RACINE / "retours"))
STATUTS = ("ouvert", "en_cours", "termine", "annule")
OUVERTS = ("ouvert", "en_cours")
PRIORITES = {"urgence": "immédiate", "inspection": "dans la journée",
             "surveillance": "à planifier", "information": "à planifier"}
CHAMPS_DIAGNOSTIC = ("niveau", "raison", "action", "cause", "cause_probabilite",
                     "action_cause", "t_mesuree", "t_attendue", "score", "neta",
                     "mesure_fiable", "fiabilite", "risque", "risque_minutes_avant_seuil")


class RegistreInterventions:
    def __init__(self, site, dossier=None, horloge=time.time):
        identifiant = site if isinstance(site, str) else site.identifiant
        self.dossier = Path(dossier) if dossier else DOSSIER
        self.chemin = self.dossier / f"{identifiant.lower()}_interventions.json"
        self.horloge = horloge
        self._verrou = threading.Lock()

    def _lire(self):
        if not self.chemin.exists():
            return []
        try:
            return json.loads(self.chemin.read_text(encoding="utf-8")).get("bons", [])
        except (ValueError, OSError):
            return []

    def _ecrire(self, bons):
        self.dossier.mkdir(parents=True, exist_ok=True)
        provisoire = self.chemin.with_suffix(".tmp")
        provisoire.write_text(json.dumps({"bons": bons}, ensure_ascii=False, indent=2),
                              encoding="utf-8")
        os.replace(provisoire, self.chemin)

    # ---------- lecture ----------
    def tous(self, statut=None, alerte=None):
        bons = self._lire()
        if statut:
            bons = [b for b in bons if b["statut"] == statut]
        if alerte:
            bons = [b for b in bons if b["alerte"] == alerte]
        return sorted(bons, key=lambda b: -b["cree_le"])

    def lire(self, identifiant):
        return next((b for b in self._lire() if b["id"] == identifiant), None)

    def ouverts_pour(self, alerte):
        return [b for b in self._lire() if b["alerte"] == alerte and b["statut"] in OUVERTS]

    # ---------- écriture ----------
    def creer(self, alerte, par, assigne_a=None, consigne=""):
        """Crée un bon depuis le résumé d'une alerte ; le diagnostic y est figé."""
        if not alerte or not alerte.get("id"):
            raise ValueError("Un bon d'intervention part toujours d'une alerte.")
        if alerte.get("etat") == "cloturee":
            raise ValueError("L'alerte est déjà clôturée.")
        with self._verrou:
            bons = self._lire()
            if any(b["alerte"] == alerte["id"] and b["statut"] in OUVERTS for b in bons):
                raise ValueError("Un bon est déjà ouvert pour cette alerte.")
            maintenant = self.horloge()
            bon = {
                "id": f"BI-{len(bons) + 1:04d}",
                "alerte": alerte["id"], "equipement": alerte["equipement"],
                "priorite": PRIORITES.get(alerte.get("niveau"), "à planifier"),
                "statut": "ouvert", "cree_par": par, "cree_le": maintenant,
                "assigne_a": assigne_a, "consigne": consigne,
                "diagnostic": {c: alerte.get(c) for c in CHAMPS_DIAGNOSTIC},
                "travaux": "", "pieces": "", "duree_min": None, "termine_le": None,
                "journal": [{"le": maintenant, "par": par, "quoi": "creation"}],
            }
            bons.append(bon)
            self._ecrire(bons)
            return bon

    def modifier(self, identifiant, par, statut=None, assigne_a=None, travaux=None,
                 pieces=None, duree_min=None):
        with self._verrou:
            bons = self._lire()
            bon = next((b for b in bons if b["id"] == identifiant), None)
            if bon is None:
                raise KeyError(identifiant)
            if bon["statut"] not in OUVERTS:
                raise ValueError("Ce bon est clos : il ne se modifie plus.")
            changements = {}
            if statut is not None:
                if statut not in STATUTS:
                    raise ValueError(f"Statut inconnu : {statut}")
                if statut == "termine" and not (travaux or bon["travaux"]).strip():
                    raise ValueError("Un bon terminé doit décrire les travaux réalisés.")
                changements["statut"] = statut
            for champ, valeur in (("assigne_a", assigne_a), ("travaux", travaux),
                                  ("pieces", pieces), ("duree_min", duree_min)):
                if valeur is not None:
                    changements[champ] = valeur
            if not changements:
                return bon
            bon.update(changements)
            if changements.get("statut") in ("termine", "annule"):
                bon["termine_le"] = self.horloge()
            bon["journal"].append({"le": self.horloge(), "par": par,
                                   "quoi": ", ".join(sorted(changements))})
            self._ecrire(bons)
            return bon
