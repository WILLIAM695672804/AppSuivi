"""Console du super-administrateur : réglages de sécurité, revue, journaux, stockage.

Exigences tirées de l'étude des normes (01/12/2026) :
  - durées de session (NIST SP 800-63B-4, AAL2) : 1 h d'inactivité et 24 h au
    total au plus. Les bornes ci-dessous empêchent de régler au-delà ; pour les
    comptes privilégiés, elles sont volontairement plus strictes ;
  - revue périodique des droits d'accès (ISO 27001:2022 A.5.18, A.8.2) ;
  - prévenir avant que le stockage des journaux soit plein (IEC 62443-3-3 SR 2.9) ;
  - lecture des journaux des services sans en divulguer les secrets
    (ISO 27001 A.8.15) : mots de passe, jetons et adresses de base sont masqués.

Bibliothèque standard seulement.
"""

import calendar
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]

# (défaut, minimum, maximum, unité)
REGLAGES = {
    "inactivite_min": (60, 5, 60, "min"),
    "duree_h": (12, 1, 24, "h"),
    "inactivite_privilegie_min": (15, 5, 30, "min"),
    "duree_privilegie_h": (8, 1, 12, "h"),
    "confirmation_min": (5, 1, 15, "min"),
    "jours_compte_inactif": (90, 30, 365, "j"),
    "revue_jours": (90, 30, 365, "j"),
}
LIBELLES = {
    "inactivite_min": "Inactivité avant déconnexion (comptes ordinaires)",
    "duree_h": "Durée maximale d'une session (comptes ordinaires)",
    "inactivite_privilegie_min": "Inactivité avant déconnexion (comptes privilégiés)",
    "duree_privilegie_h": "Durée maximale d'une session (comptes privilégiés)",
    "confirmation_min": "Validité d'une confirmation d'identité",
    "jours_compte_inactif": "Compte signalé inactif après",
    "revue_jours": "Revue des comptes à refaire tous les",
}


def _defauts_environnement():
    """Les anciennes variables d'environnement restent prises en compte au départ."""
    defauts = {cle: valeur[0] for cle, valeur in REGLAGES.items()}
    for cle, variable in (("inactivite_min", "SASI_SESSION_INACTIVITE_MIN"),
                          ("duree_h", "SASI_SESSION_DUREE_H")):
        try:
            if os.environ.get(variable):
                _, bas, haut, _ = REGLAGES[cle]
                defauts[cle] = min(max(int(os.environ[variable]), bas), haut)
        except ValueError:
            pass
    return defauts


class Reglages:
    """Réglages de sécurité et dernière revue des comptes, à côté des comptes."""

    def __init__(self, dossier):
        self.chemin = Path(dossier) / "securite.json"
        self._verrou = threading.Lock()

    def _lire(self):
        try:
            return json.loads(self.chemin.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _ecrire(self, contenu):
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        provisoire = self.chemin.with_suffix(".tmp")
        provisoire.write_text(json.dumps(contenu, ensure_ascii=False, indent=2),
                              encoding="utf-8")
        try:
            os.chmod(provisoire, 0o600)
        except OSError:
            pass
        os.replace(provisoire, self.chemin)

    def valeurs(self):
        enregistrees = self._lire().get("reglages", {})
        valeurs = _defauts_environnement()
        for cle, (_, bas, haut, _) in REGLAGES.items():
            if isinstance(enregistrees.get(cle), int) and bas <= enregistrees[cle] <= haut:
                valeurs[cle] = enregistrees[cle]
        return valeurs

    def description(self):
        valeurs = self.valeurs()
        return [{"cle": cle, "libelle": LIBELLES[cle], "valeur": valeurs[cle],
                 "minimum": bas, "maximum": haut, "unite": unite, "defaut": defaut}
                for cle, (defaut, bas, haut, unite) in REGLAGES.items()]

    def modifier(self, changements, par):
        """Applique des changements bornés. Renvoie {clé: (avant, après)}."""
        erreurs, appliques = [], {}
        avant = self.valeurs()
        for cle, valeur in (changements or {}).items():
            if cle not in REGLAGES:
                erreurs.append(f"Réglage inconnu : {cle}.")
                continue
            _, bas, haut, unite = REGLAGES[cle]
            if not isinstance(valeur, int) or isinstance(valeur, bool) or not bas <= valeur <= haut:
                erreurs.append(f"{LIBELLES[cle]} : entre {bas} et {haut} {unite}.")
                continue
            if valeur != avant[cle]:
                appliques[cle] = (avant[cle], valeur)
        if erreurs:
            raise ValueError(" ".join(erreurs))
        if appliques:
            with self._verrou:
                contenu = self._lire()
                contenu.setdefault("reglages", {}).update({c: v[1] for c, v in appliques.items()})
                contenu["modifie_le"] = _maintenant()
                contenu["modifie_par"] = par
                self._ecrire(contenu)
        return appliques

    def durees(self, privilegie):
        """(inactivité, durée absolue) en secondes pour une nouvelle session."""
        v = self.valeurs()
        if privilegie:
            return v["inactivite_privilegie_min"] * 60, v["duree_privilegie_h"] * 3600
        return v["inactivite_min"] * 60, v["duree_h"] * 3600

    # ---------- revue des comptes ----------
    def revue(self):
        return self._lire().get("revue")

    def noter_revue(self, par, remarque="", comptes=0):
        with self._verrou:
            contenu = self._lire()
            contenu["revue"] = {"le": _maintenant(), "par": par,
                                "remarque": (remarque or "")[:500], "comptes": comptes}
            self._ecrire(contenu)
        return contenu["revue"]

    def revue_en_retard(self, instant=None):
        revue = self.revue()
        if not revue:
            return True
        ecoule_j = ((instant or time.time()) - _en_secondes(revue["le"])) / 86400
        return ecoule_j > self.valeurs()["revue_jours"]


def _maintenant():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _en_secondes(horodatage):
    try:
        return float(calendar.timegm(time.strptime(horodatage, "%Y-%m-%dT%H:%M:%SZ")))
    except (TypeError, ValueError):
        return 0.0


def comptes_inactifs(comptes, jours, instant=None):
    """Comptes actifs sans connexion depuis « jours » (ou jamais connectés depuis)."""
    limite = (instant or time.time()) - jours * 86400
    resultat = []
    for fiche in comptes:
        if not fiche.get("actif", True) or fiche.get("urgence"):
            continue
        reference = fiche.get("derniere_connexion") or fiche.get("cree_le")
        if _en_secondes(reference) < limite:
            resultat.append({"identifiant": fiche["identifiant"], "nom": fiche["nom"],
                             "role": fiche["role"],
                             "derniere_connexion": fiche.get("derniere_connexion")})
    return resultat


# ---------------------------------------------------------------- journaux des services
MOTIFS_SECRETS = [
    # le jeton d'abord : la règle générale masquerait le mot « Bearer » et le laisserait
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]+", re.I), r"\1•••"),
    (re.compile(r"(postgres(?:ql)?://[^:/\s]+:)[^@\s]+(@)", re.I), r"\1•••\2"),
    (re.compile(r"((?:mot[_ ]de[_ ]passe|password|passwd|secret|jeton|token|phrase|"
                r"api[_-]?key|authorization)\W{0,3}[:=]\s*[\"']?)[^\s\"',;]+", re.I), r"\1•••"),
    (re.compile(r"(\+?237\s?)?\b6\d{2}[\s.]?\d{2}[\s.]?\d{2}[\s.]?\d{2}\b"), "6•• •• •• ••"),
]


def masquer(ligne):
    """Retire d'une ligne de journal ce qui ne doit pas s'afficher."""
    for motif, remplacement in MOTIFS_SECRETS:
        ligne = motif.sub(remplacement, ligne)
    return ligne


def dossier_journaux():
    return Path(os.environ.get("SASI_JOURNAUX_SERVICES", RACINE / "journaux"))


def journaux_disponibles():
    dossier = dossier_journaux()
    if not dossier.is_dir():
        return []
    return sorted(f.stem for f in dossier.glob("*.log") if f.is_file())


def lire_journal(service, lignes=200, filtre=""):
    """Dernières lignes d'un journal de service, masquées. Lecture seule."""
    if service not in journaux_disponibles():
        raise KeyError(service)
    chemin = dossier_journaux() / f"{service}.log"
    lignes = min(max(int(lignes), 10), 2000)
    # lecture de la fin seulement : un journal peut peser des centaines de mégaoctets
    taille = chemin.stat().st_size
    with chemin.open("rb") as fichier:
        fichier.seek(max(taille - 2_000_000, 0))
        texte = fichier.read().decode("utf-8", errors="replace")
    contenu = texte.splitlines()
    if taille > 2_000_000:
        contenu = contenu[1:]                      # première ligne probablement coupée
    if filtre:
        filtre = filtre.lower()
        contenu = [l for l in contenu if filtre in l.lower()]
    return {"service": service, "taille_octets": taille,
            "modifie_le": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                        time.gmtime(chemin.stat().st_mtime)),
            "lignes": [masquer(l) for l in contenu[-lignes:]]}


# ---------------------------------------------------------------- stockage
SEUIL_STOCKAGE = 0.80


def etat_stockage(chemins):
    """Place occupée sur le disque des journaux et taille des fichiers sensibles."""
    dossier = dossier_journaux()
    dossier_existant = dossier if dossier.exists() else RACINE
    usage = shutil.disk_usage(dossier_existant)
    part = usage.used / usage.total if usage.total else 0.0
    fichiers = {nom: (Path(c).stat().st_size if Path(c).exists() else 0)
                for nom, c in chemins.items()}
    return {"part_occupee": round(part, 3), "libre_octets": usage.free,
            "total_octets": usage.total, "alerte": part >= SEUIL_STOCKAGE,
            "seuil": SEUIL_STOCKAGE, "fichiers": fichiers}
