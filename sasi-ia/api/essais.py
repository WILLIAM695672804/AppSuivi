"""Essais et présentation : d'où viennent les mesures d'essai, et leur remise à zéro.

Trois modes, exclusifs, choisis dans l'espace administrateur :
  - « banc »    : le serveur joue lui-même un scénario (api/banc_essai.py) ;
  - « blender » : présentation en visioconférence. Le jumeau Blender tourne sur
                  un poste ; une passerelle (outils/passerelle_jumeau.py) remonte
                  ses mesures au serveur par HTTPS, et redescend l'avis de SASI
                  (alertes, niveaux) pour que la maquette change de couleur ;
  - « aucun »   : aucune mesure d'essai acceptée.

La passerelle ouvre elle-même la connexion, avec un jeton (SASI_PASSERELLE_JETON) :
aucun port du serveur n'est ouvert sur Internet, pas même celui des messages.

La remise à zéro efface les données produites par les essais, après en avoir
rangé une copie dans journaux/remises_a_zero/<date>/. Elle garde les comptes, les
réglages, le modèle, les scénarios, les zones des caméras, les discussions et le
journal d'audit, qui ne s'efface jamais.
"""

import json
import os
import re
import shutil
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]

MODES = {
    "banc": "Banc d'essai : le serveur joue lui-même les scénarios",
    "blender": "Présentation : mesures du jumeau Blender d'un poste, par la passerelle",
    "aucun": "Aucune mesure d'essai acceptée",
}
PASSERELLE_ACTIVE_S = 20          # sans message depuis plus longtemps : passerelle muette
LOT_MAX = 600                     # messages par envoi de la passerelle
CHARGE_MAX = 64 * 1024            # octets par message
# Tables effacées en base : mesures, jugements, alertes et ce qui en découle.
TABLES_D_ESSAI = ("mesure", "contexte", "ambiance", "prediction", "alerte_evenement",
                  "notification", "intervention", "alerte", "alerte_technique",
                  "etiquette", "prediction_risque", "mesure_grandeur")


def _journaux():
    return Path(os.environ.get("SASI_BANC", RACINE / "journaux" / "banc")).parent


def _fichier_mode():
    return Path(os.environ.get("SASI_BANC", RACINE / "journaux" / "banc")) / "mode.json"


def essais_autorises():
    return os.environ.get("SASI_BANC_ESSAI", "1").strip().lower() not in ("0", "non", "false")


# ---------------------------------------------------------------- mode
def lire_mode():
    if not essais_autorises():
        return {"mode": "aucun", "impose": True, "par": None, "le": None}
    try:
        fiche = json.loads(_fichier_mode().read_text(encoding="utf-8"))
        if fiche.get("mode") in MODES:
            return {**fiche, "impose": False}
    except (OSError, ValueError):
        pass
    return {"mode": "banc", "impose": False, "par": None, "le": None}


def changer_mode(mode, par, essai_en_cours=False, passerelle_active=False):
    if mode not in MODES:
        raise ValueError(f"mode inconnu : {mode}")
    if not essais_autorises():
        raise PermissionError("Essais désactivés sur ce serveur (SASI_BANC_ESSAI=0)")
    actuel = lire_mode()["mode"]
    if mode != actuel and essai_en_cours:
        raise RuntimeError("Un essai du banc est en cours : arrêtez-le avant de changer de mode")
    if mode != actuel and passerelle_active:
        raise RuntimeError("Le jumeau Blender envoie encore des mesures : arrêtez la "
                           "présentation avant de changer de mode")
    fiche = {"mode": mode, "par": par, "le": round(time.time())}
    _fichier_mode().parent.mkdir(parents=True, exist_ok=True)
    provisoire = _fichier_mode().with_suffix(".tmp")
    provisoire.write_text(json.dumps(fiche, ensure_ascii=False), encoding="utf-8")
    provisoire.replace(_fichier_mode())
    return {**fiche, "impose": False}


# ---------------------------------------------------------------- passerelle
class Passerelle:
    """Reçoit les messages du jumeau Blender et garde l'avis de SASI à redescendre."""

    def __init__(self, site):
        self.site = site
        self.sujets_admis = re.compile(
            rf"^sasi/{re.escape(site.identifiant)}/"
            r"([A-Za-z0-9_-]{1,40}/mesures|contexte|jumeau/pannes|jumeau/horloge)$")
        self.verrou = threading.Lock()
        self.vu_le = 0.0
        self.recus = 0
        self.refuses = 0
        self.scenario = None
        self.retours = deque(maxlen=3000)          # (numéro, sujet, charge)
        self.numero = 0

    def trier(self, messages):
        """Renvoie les (sujet, texte) à publier ; tout le reste est compté refusé."""
        admis = []
        for message in messages[:LOT_MAX]:
            sujet = message.get("sujet") if isinstance(message, dict) else None
            charge = message.get("charge") if isinstance(message, dict) else None
            if not isinstance(sujet, str) or not self.sujets_admis.match(sujet) \
                    or not isinstance(charge, dict):
                self.refuses += 1
                continue
            texte = json.dumps(charge, ensure_ascii=False)
            if len(texte.encode("utf-8")) > CHARGE_MAX:
                self.refuses += 1
                continue
            if sujet.endswith("/jumeau/horloge"):
                self.scenario = charge.get("scenario")
            admis.append((sujet, texte))
        self.refuses += max(len(messages) - LOT_MAX, 0)
        with self.verrou:
            self.recus += len(admis)
            self.vu_le = time.time()
        return admis

    def noter_retour(self, sujet, charge):
        with self.verrou:
            self.numero += 1
            texte = charge.decode("utf-8", errors="replace") if isinstance(charge, bytes) \
                else str(charge)
            self.retours.append((self.numero, sujet, texte))

    def retours_depuis(self, numero):
        with self.verrou:
            return self.numero, [{"numero": n, "sujet": s, "charge": c}
                                 for n, s, c in self.retours if n > numero]

    def active(self):
        return time.time() - self.vu_le < PASSERELLE_ACTIVE_S

    def etat(self):
        return {"active": self.active(), "vu_le": self.vu_le or None, "recus": self.recus,
                "refuses": self.refuses, "scenario": self.scenario if self.active() else None}


# ---------------------------------------------------------------- remise à zéro
def fichiers_d_essai(site):
    """Ce que la remise à zéro efface : (chemin, description)."""
    s = site.identifiant.lower()
    retours = Path(os.environ.get("SASI_RETOURS", RACINE / "retours"))
    preuves = Path(os.environ.get("SASI_PREUVES", RACINE / "preuves"))
    banc = Path(os.environ.get("SASI_BANC", RACINE / "journaux" / "banc"))
    return [
        (retours / f"{s}.json", "retours du terrain (alerte justifiée ou non)"),
        (retours / f"{s}_questions.json", "questions de l'IA et réponses"),
        (retours / f"{s}_interventions.json", "bons d'intervention"),
        (retours / f"{s}_etiquettes.json", "étiquettes C0 à C4"),
        (preuves / "traces", "boîte noire"),
        (preuves / "captures", "captures thermiques des alertes"),
        (preuves / "rapports", "rapports d'incident"),
        (banc / "resultats", "bilans du banc d'essai"),
        (RACINE / "donnees" / s / "journal_jumeau.csv", "pannes annoncées par le jumeau"),
    ]


def effacer_fichiers(site):
    """Copie puis efface. Renvoie (dossier de la copie, [descriptions effacées])."""
    horodatage = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    copie = _journaux() / "remises_a_zero" / horodatage
    effaces = []
    for chemin, description in fichiers_d_essai(site):
        if not chemin.exists() or (chemin.is_dir() and not any(chemin.iterdir())):
            continue
        cible = copie / chemin.relative_to(RACINE) if chemin.is_relative_to(RACINE) \
            else copie / chemin.name
        cible.parent.mkdir(parents=True, exist_ok=True)
        if chemin.is_dir():
            shutil.copytree(chemin, cible, dirs_exist_ok=True)
            for element in chemin.iterdir():
                if element.is_dir():
                    shutil.rmtree(element)
                else:
                    element.unlink()
        else:
            shutil.copy2(chemin, cible)
            chemin.unlink()
        effaces.append(description)
    return (str(copie) if effaces else None), effaces


def effacer_base(adresse):
    """Vide les tables d'essai. Renvoie None si tout va bien, sinon l'erreur."""
    if not adresse:
        return None
    try:
        import psycopg
        with psycopg.connect(adresse) as connexion:
            connexion.execute("TRUNCATE " + ", ".join(TABLES_D_ESSAI)
                              + " RESTART IDENTITY CASCADE")
        return None
    except Exception as souci:              # rapportée à l'administrateur, pas masquée
        return f"{type(souci).__name__} : {souci}"
