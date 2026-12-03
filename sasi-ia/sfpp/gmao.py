"""Liaison avec une GMAO externe (niveau 6) : bons d'intervention et alertes.

Le document demande de « transmettre les événements à une GMAO » par API ou
base de données. SASI garde ses propres bons d'intervention ; ce module les
recopie dans la GMAO du client quand elle existe :

  - SASI_GMAO=journal   (défaut) : rien ne sort, l'envoi est écrit dans
    journaux/gmao.log — utile tant que la GMAO n'est pas choisie ;
  - SASI_GMAO=webhook   : POST JSON vers SASI_GMAO_URL, en-tête
    Authorization: Bearer SASI_GMAO_JETON — convient à toute GMAO qui reçoit
    des appels web (ou à un flux Node-RED) ;
  - SASI_GMAO=odoo      : demande de maintenance (maintenance.request) dans
    Odoo par XML-RPC (SASI_GMAO_URL, SASI_GMAO_BASE, SASI_GMAO_UTILISATEUR,
    SASI_GMAO_JETON).

Les envois sont idempotents : la référence SASI du bon sert de clé, un
renvoi met à jour au lieu de dupliquer.
"""

import json
import os
import time
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
PRIORITES_ODOO = {"immédiate": "3", "dans la journée": "2", "à planifier": "1"}


def fiche_bon(bon, site_nom=None):
    """Représentation neutre d'un bon d'intervention pour une GMAO."""
    diagnostic = bon.get("diagnostic") or {}
    return {"reference": bon["id"], "alerte": bon.get("alerte"), "equipement": bon["equipement"],
            "site": site_nom, "statut": bon["statut"], "priorite": bon.get("priorite"),
            "assigne_a": bon.get("assigne_a"), "consigne": bon.get("consigne"),
            "diagnostic": {"raison": diagnostic.get("raison"), "cause": diagnostic.get("cause"),
                           "action": diagnostic.get("action_cause") or diagnostic.get("action")},
            "travaux": bon.get("travaux"), "pieces": bon.get("pieces"),
            "duree_min": bon.get("duree_min"), "cree_le": bon.get("cree_le")}


class GMAOJournal:
    nom = "journal"

    def __init__(self, chemin=None):
        self.chemin = Path(chemin or os.environ.get("SASI_GMAO_JOURNAL")
                           or RACINE / "journaux" / "gmao.log")
        self.chemin.parent.mkdir(parents=True, exist_ok=True)

    def envoyer(self, fiche):
        with open(self.chemin, "a", encoding="utf-8") as f:
            f.write(json.dumps({"le": time.time(), **fiche}, ensure_ascii=False) + "\n")
        return {"envoye": True, "gmao": self.nom}


class GMAOWebhook:
    nom = "webhook"

    def __init__(self, url, jeton=None, ouvrir=urllib.request.urlopen):
        if not url.startswith("https://") and not url.startswith("http://127.0.0.1"):
            raise ValueError("La GMAO doit être jointe en HTTPS.")
        self.url, self.jeton, self.ouvrir = url, jeton, ouvrir

    def envoyer(self, fiche):
        requete = urllib.request.Request(
            self.url, data=json.dumps(fiche, ensure_ascii=False).encode("utf-8"), method="POST",
            headers={"Content-Type": "application/json", "Idempotency-Key": fiche["reference"],
                     **({"Authorization": f"Bearer {self.jeton}"} if self.jeton else {})})
        with self.ouvrir(requete, timeout=10) as reponse:
            return {"envoye": 200 <= reponse.status < 300, "gmao": self.nom,
                    "statut_http": reponse.status}


class GMAOOdoo:
    nom = "odoo"

    def __init__(self, url, base, utilisateur, jeton, serveur=None):
        import xmlrpc.client
        self.base, self.utilisateur, self.jeton = base, utilisateur, jeton
        fabrique = serveur or xmlrpc.client.ServerProxy
        self.commun = fabrique(f"{url}/xmlrpc/2/common")
        self.objets = fabrique(f"{url}/xmlrpc/2/object")
        self.uid = None

    def _appel(self, modele, methode, *arguments, **options):
        if self.uid is None:
            self.uid = self.commun.authenticate(self.base, self.utilisateur, self.jeton, {})
            if not self.uid:
                raise PermissionError("Authentification Odoo refusée.")
        return self.objets.execute_kw(self.base, self.uid, self.jeton, modele, methode,
                                      list(arguments), options)

    def envoyer(self, fiche):
        valeurs = {"name": f"[SASI {fiche['reference']}] {fiche['equipement']} — "
                           f"{fiche['diagnostic'].get('cause') or 'alerte'}",
                   "description": "\n".join(filter(None, [
                       fiche["diagnostic"].get("raison"), fiche["diagnostic"].get("action"),
                       fiche.get("consigne"), fiche.get("travaux")])),
                   "priority": PRIORITES_ODOO.get(fiche.get("priorite"), "1"),
                   "maintenance_type": "corrective"}
        existants = self._appel("maintenance.request", "search",
                                [["name", "like", f"[SASI {fiche['reference']}]"]], limit=1)
        if existants:
            self._appel("maintenance.request", "write", existants, valeurs)
            return {"envoye": True, "gmao": self.nom, "id": existants[0], "mis_a_jour": True}
        identifiant = self._appel("maintenance.request", "create", valeurs)
        return {"envoye": True, "gmao": self.nom, "id": identifiant, "mis_a_jour": False}


def depuis_environnement(env=os.environ):
    choix = env.get("SASI_GMAO", "journal")
    if choix == "webhook":
        return GMAOWebhook(env["SASI_GMAO_URL"], env.get("SASI_GMAO_JETON"))
    if choix == "odoo":
        return GMAOOdoo(env["SASI_GMAO_URL"], env["SASI_GMAO_BASE"],
                        env["SASI_GMAO_UTILISATEUR"], env["SASI_GMAO_JETON"])
    return GMAOJournal()


def transmettre(bon, site_nom=None, gmao=None, journal=print):
    """Envoie un bon ; une GMAO injoignable n'empêche jamais SASI de travailler."""
    gmao = gmao or depuis_environnement()
    try:
        return gmao.envoyer(fiche_bon(bon, site_nom))
    except Exception as souci:
        journal(f"GMAO {getattr(gmao, 'nom', '?')} : bon {bon.get('id')} non transmis "
                f"({type(souci).__name__}).")
        return {"envoye": False, "gmao": getattr(gmao, "nom", "?"), "erreur": type(souci).__name__}
