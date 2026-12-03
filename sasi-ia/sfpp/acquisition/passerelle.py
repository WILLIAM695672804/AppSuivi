"""Passerelle IoT du boîtier : scrute les capteurs, horodate, met en file (niveau 2).

Chaque capteur est lu à sa propre fréquence (celle du fichier de site, bornée
entre 0,2 s et 60 s). Les lectures d'une même seconde sont moyennées et partent
ensemble, en un message par équipement :

    sasi/<site>/<équipement>/grandeurs
    {"equipement": "Z1-TGBT-01", "horodatage": 1780300800.0, "source": "passerelle",
     "valeurs": {"courant_l1": 315.2, …}, "lectures": {"courant_l1": 5, …}}

Les messages passent par la file persistante du boîtier (écrire d'abord,
transmettre ensuite) : une coupure du réseau ne fait rien perdre.

Un capteur qui échoue plusieurs fois de suite déclenche une alerte technique
(« capteur muet ») : comme pour une caméra, une absence de mesure ne doit
jamais passer pour un fonctionnement normal.
"""

import json
import statistics
import time
from collections import defaultdict

from sfpp.acquisition import lecteurs as module_lecteurs
from sfpp.acquisition.vibration import caracteristiques

PERIODE_MIN_S, PERIODE_MAX_S = 0.2, 60.0
SEUIL_PANNES = 5


def sujet_grandeurs(site, equipement):
    return f"sasi/{site}/{equipement}/grandeurs"


def sujet_technique(site):
    return f"sasi/{site}/interne/alertes_techniques"


class Passerelle:
    def __init__(self, site, file_attente, lecteurs=None, horloge=time.time,
                 emission_s=1.0, seuil_pannes=SEUIL_PANNES, journal=print):
        self.site = site
        self.file = file_attente
        self.horloge = horloge
        self.emission_s = emission_s
        self.seuil_pannes = seuil_pannes
        self.journal = journal
        self.capteurs = {c["id"]: dict(c, equipement=e)
                         for e in site.liste() for c in site.equipements[e].get("capteurs", [])}
        if lecteurs is None:
            lecteurs = {i: module_lecteurs.fabriquer(c) for i, c in self.capteurs.items()}
        self.lecteurs = {i: l for i, l in lecteurs.items() if l is not None}
        self.prochaine = {i: 0.0 for i in self.lecteurs}
        self.pannes = defaultdict(int)
        self.muets = set()
        self.tampon = defaultdict(lambda: defaultdict(list))
        self.derniere_emission = None
        self.compteurs = {"lectures": 0, "erreurs": 0, "messages": 0}

    @staticmethod
    def periode(capteur):
        frequence = capteur.get("frequence_hz") or 1.0
        return min(max(1.0 / frequence, PERIODE_MIN_S), PERIODE_MAX_S)

    # ------------------------------------------------------------ lecture
    def scruter(self, instant=None):
        """Lit les capteurs dont la période est échue."""
        instant = self.horloge() if instant is None else instant
        for identifiant, lecteur in self.lecteurs.items():
            if instant + 1e-6 < self.prochaine[identifiant]:
                continue
            capteur = self.capteurs[identifiant]
            # échéancier à pas fixe : pas de dérive cumulée, pas de rattrapage en rafale
            suivante = self.prochaine[identifiant] + self.periode(capteur)
            self.prochaine[identifiant] = suivante if suivante > instant else \
                instant + self.periode(capteur)
            try:
                valeur = lecteur.lire()
            except module_lecteurs.ErreurLecture as souci:
                self._echec(capteur, instant, souci)
                continue
            self.compteurs["lectures"] += 1
            if identifiant in self.muets:
                self.muets.discard(identifiant)
                self.journal(f"Capteur {identifiant} rétabli.")
            self.pannes[identifiant] = 0
            self.tampon[capteur["equipement"]][capteur["grandeur"]].append(float(valeur))

    def _echec(self, capteur, instant, souci):
        self.compteurs["erreurs"] += 1
        self.pannes[capteur["id"]] += 1
        if self.pannes[capteur["id"]] == self.seuil_pannes and capteur["id"] not in self.muets:
            self.muets.add(capteur["id"])
            alerte = {"type": "capteur_muet", "equipement": capteur["equipement"],
                      "capteur": capteur["id"], "camera": None, "secondes": instant,
                      "message": f"{capteur['id']} ({capteur['grandeur']}) ne répond plus : "
                                 f"{souci}. Vérifier l'alimentation et la liaison "
                                 f"{capteur['protocole']}."}
            self.file.ajouter(sujet_technique(self.site.identifiant), alerte, prioritaire=True)
            self.journal(alerte["message"])

    def pousser(self, equipement, grandeur, valeur, instant=None):
        """Valeur reçue d'un capteur qui publie lui-même (caméra thermique MQTT)."""
        self.tampon[equipement][grandeur].append(float(valeur))

    def recevoir_vibration(self, equipement, signal, fs):
        """Fenêtre brute de l'accéléromètre : seuls les indicateurs sont transmis."""
        for grandeur, valeur in caracteristiques(signal, fs).items():
            self.tampon[equipement][grandeur].append(valeur)

    # ------------------------------------------------------------ émission
    def emettre(self, instant=None):
        """Un message par équipement : moyenne des lectures depuis l'émission précédente."""
        instant = self.horloge() if instant is None else instant
        envoyes = []
        for equipement, grandeurs in self.tampon.items():
            valeurs = {g: round(statistics.fmean(v), 4) for g, v in grandeurs.items() if v}
            if not valeurs:
                continue
            charge = {"equipement": equipement, "horodatage": round(instant, 3),
                      "source": "passerelle", "valeurs": valeurs,
                      "lectures": {g: len(v) for g, v in grandeurs.items() if v}}
            self.file.ajouter(sujet_grandeurs(self.site.identifiant, equipement), charge)
            envoyes.append(charge)
        self.tampon.clear()
        self.derniere_emission = instant
        self.compteurs["messages"] += len(envoyes)
        return envoyes

    def cycle(self, instant=None):
        instant = self.horloge() if instant is None else instant
        self.scruter(instant)
        if self.derniere_emission is None:
            self.derniere_emission = instant
        if instant - self.derniere_emission >= self.emission_s:
            return self.emettre(instant)
        return []

    def tourner(self, arret, pause_s=0.05):
        """Boucle du service ; « arret » est un threading.Event."""
        while not arret.is_set():
            self.cycle()
            time.sleep(pause_s)


def decoder_message(charge):
    """Message de grandeurs reçu au central : validé et typé."""
    donnees = json.loads(charge) if isinstance(charge, (str, bytes)) else charge
    valeurs = donnees.get("valeurs")
    if not donnees.get("equipement") or not isinstance(valeurs, dict) or not valeurs:
        raise ValueError("Message de grandeurs incomplet.")
    return {"equipement": str(donnees["equipement"]), "horodatage": float(donnees["horodatage"]),
            "valeurs": {str(g): float(v) for g, v in valeurs.items()},
            "source": donnees.get("source", "inconnue"), "id_message": donnees.get("id_message")}


# ---------------------------------------------------------------- exécution
def principal():
    """Passerelle du boîtier SFPP : capteurs → file persistante → serveur central.

        SASI_SITE=sfpp_pilote SASI_CENTRAL_HOTE=… ./venv/bin/python -m sfpp.acquisition.passerelle

    Contrôle l'horloge au démarrage puis toutes les heures (SASI_NTP, défaut
    pool.ntp.org) : un écart hors tolérance part en alerte technique.
    """
    import os
    import threading
    from pathlib import Path

    from boitier.file_attente import FileAttente
    from boitier.relais import Relais
    from boitier.service import _client_central
    from ia.site import Site
    from sfpp.acquisition import horloge

    racine = Path(__file__).resolve().parents[2]
    site = Site.charger(os.environ.get("SASI_SITE", "sfpp_pilote"))
    file = FileAttente(os.environ.get("SASI_FILE_ATTENTE", racine / "journaux" / "passerelle.sqlite"))
    porte = Passerelle(site, file)
    central = _client_central()
    etat_central = {"connecte": False}
    central.on_connect = lambda c, d, f, code, p=None: etat_central.update(connecte=code == 0)
    central.on_disconnect = lambda c, d, f, code, p=None: etat_central.update(connecte=False)
    central.connect_async(os.environ.get("SASI_CENTRAL_HOTE", "localhost"),
                          int(os.environ.get("SASI_CENTRAL_PORT", "1883")))
    central.loop_start()

    def publier_central(sujet, charge):
        info = central.publish(sujet, charge, qos=1)
        info.wait_for_publish(timeout=10)
        return info.is_published()

    relais = Relais(file, publier_central, connecte=lambda: etat_central["connecte"])
    threading.Thread(target=relais.tourner, daemon=True, name="sfpp-relais").start()
    arret = threading.Event()
    threading.Thread(target=porte.tourner, args=(arret,), daemon=True, name="sfpp-scrutation").start()
    print(f"Passerelle SFPP prête : {len(porte.lecteurs)} capteur(s) scrutés", flush=True)
    serveur_ntp = os.environ.get("SASI_NTP", "pool.ntp.org")
    try:
        while True:
            controle = horloge.verifier(serveur_ntp)
            if not controle["conforme"]:
                file.ajouter(sujet_technique(site.identifiant),
                             {"type": "horloge", "equipement": None, "camera": None,
                              "secondes": time.time(), "message": controle["message"]},
                             prioritaire=True)
                print(controle["message"], flush=True)
            for _ in range(360):
                time.sleep(10)
                etat = file.etat()
                if etat["alerte"]:
                    print(f"Passerelle : file remplie à {etat['remplissage']:.0%}", flush=True)
    finally:
        arret.set()
        central.loop_stop()


if __name__ == "__main__":
    principal()
