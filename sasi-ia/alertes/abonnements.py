"""Qui est prévenu, quand, par quel canal, dans quel ordre (A-04, A-10).

Un abonnement relie un compte à des alertes : zone (ou toutes), niveau
minimal, plage horaire d'astreinte, canaux (sms, whatsapp) et rang dans
l'ordre de relance. Le rang 1 reçoit l'alerte ; sans prise en charge en
10 minutes, le rang 2 est prévenu ; à 20 minutes, le rang 3.

Les numéros de téléphone ne sont pas recopiés ici : ils restent dans la fiche
du compte (comptes/utilisateurs.json), seul endroit à tenir à jour et à
protéger (loi n° 2024/017, minimisation).
"""

import json
import os
import threading
import time
from pathlib import Path

from api.comptes import Comptes, DOSSIER_COMPTES

NIVEAUX = ("information", "surveillance", "inspection", "urgence")
CANAUX = ("sms", "whatsapp")
# Destinataire logique (moteur d'alertes) -> rang d'escalade
RANGS = {"abonnes_zone": 1, "personne_suivante": 2, "responsable_securite": 3}


class RegistreAbonnements:
    def __init__(self, dossier=None, comptes=None):
        self.dossier = Path(dossier) if dossier else DOSSIER_COMPTES
        self.chemin = self.dossier / "abonnements.json"
        self.comptes = comptes
        self._verrou = threading.Lock()

    def tous(self):
        if not self.chemin.exists():
            return []
        try:
            return json.loads(self.chemin.read_text(encoding="utf-8")).get("abonnements", [])
        except (ValueError, OSError):
            return []

    def remplacer(self, abonnements, comptes_connus=None):
        """Remplace toute la liste après vérification. Renvoie la liste enregistrée."""
        propres = []
        for rang, fiche in enumerate(abonnements, 1):
            utilisateur = fiche.get("utilisateur")
            if comptes_connus is not None and utilisateur not in comptes_connus:
                raise ValueError(f"Compte inconnu : {utilisateur}")
            niveau = fiche.get("niveau_min", "surveillance")
            if niveau not in NIVEAUX:
                raise ValueError(f"Niveau inconnu : {niveau}")
            canaux = [c for c in fiche.get("canaux", ["sms"]) if c in CANAUX] or ["sms"]
            debut, fin = int(fiche.get("heure_debut", 0)), int(fiche.get("heure_fin", 24))
            if not (0 <= debut <= 24 and 0 <= fin <= 24):
                raise ValueError("Heures d'astreinte entre 0 et 24.")
            ordre = int(fiche.get("ordre", 1))
            if ordre not in (1, 2, 3):
                raise ValueError("L'ordre de relance vaut 1, 2 ou 3.")
            zone = fiche.get("zone")
            propres.append({"id": rang, "utilisateur": utilisateur,
                            "zone": None if zone in (None, "", 0) else int(zone),
                            "niveau_min": niveau, "heure_debut": debut, "heure_fin": fin,
                            "ordre": ordre, "canaux": canaux})
        with self._verrou:
            self.dossier.mkdir(parents=True, exist_ok=True)
            provisoire = self.chemin.with_suffix(".tmp")
            provisoire.write_text(json.dumps({"abonnements": propres}, ensure_ascii=False,
                                             indent=2), encoding="utf-8")
            try:
                os.chmod(provisoire, 0o600)
            except OSError:
                pass
            os.replace(provisoire, self.chemin)
        return propres


def en_astreinte(abonnement, heure):
    debut, fin = abonnement["heure_debut"], abonnement["heure_fin"]
    if debut == fin or (debut == 0 and fin == 24):
        return True
    if debut < fin:
        return debut <= heure < fin
    return heure >= debut or heure < fin            # astreinte de nuit : 22 h → 6 h


def destinataires(destinataire, niveau, zone, abonnements, comptes, instant=None):
    """Personnes à prévenir : [{identifiant, nom, telephone, canaux}].

    destinataire : « abonnes_zone », « personne_suivante » ou « responsable_securite »
    Un compte désactivé ou sans téléphone n'est jamais retenu.
    """
    rang = RANGS.get(destinataire, 1)
    heure = time.gmtime(instant if instant is not None else time.time()).tm_hour
    seuil = NIVEAUX.index(niveau) if niveau in NIVEAUX else 0
    retenus, vus = [], set()
    for abonnement in abonnements:
        if abonnement["ordre"] != rang:
            continue
        if abonnement["zone"] not in (None, zone):
            continue
        if seuil < NIVEAUX.index(abonnement["niveau_min"]):
            continue
        if not en_astreinte(abonnement, heure):
            continue
        fiche = comptes.lire(abonnement["utilisateur"])
        if not fiche or not fiche.get("actif", True) or not fiche.get("telephone"):
            continue
        if abonnement["utilisateur"] in vus:
            continue
        vus.add(abonnement["utilisateur"])
        retenus.append({"identifiant": abonnement["utilisateur"], "nom": fiche["nom"],
                        "telephone": fiche["telephone"], "canaux": abonnement["canaux"]})
    if not retenus and destinataire == "responsable_securite":
        # dernier recours : tout responsable sécurité actif, joignable
        for identifiant in sorted(comptes.comptes):
            fiche = comptes.lire(identifiant)
            if fiche["role"] == "securite" and fiche.get("actif", True) and fiche.get("telephone"):
                retenus.append({"identifiant": identifiant, "nom": fiche["nom"],
                                "telephone": fiche["telephone"], "canaux": ["sms"]})
    return retenus


def compte_par_telephone(comptes, telephone):
    """Retrouve le compte d'un numéro, pour un acquittement par réponse."""
    cible = "".join(c for c in (telephone or "") if c.isdigit())[-9:]
    if len(cible) < 8:
        return None
    for identifiant, fiche in comptes.comptes.items():
        numero = "".join(c for c in fiche.get("telephone", "") if c.isdigit())
        if numero.endswith(cible) and fiche.get("actif", True):
            return Comptes.public(comptes, identifiant)
    return None
