"""Service du boîtier local : surveiller et alerter même sans internet (A-08, A-09).

    python -m boitier.service

Le boîtier se tient au plus près des caméras, sur le réseau du site, avec son
propre serveur de messages. Il fait trois choses à chaque mesure :

  1. il l'écrit dans sa file persistante, d'où le relais la transmet au serveur
     central dès que la liaison le permet (dans l'ordre, sans perte ni doublon) ;
  2. il la juge lui-même : avec les modèles de l'IA s'ils sont installés sur le
     boîtier, sinon avec les seuils fixes du site — la protection minimale ;
  3. il déclenche l'alarme vocale et la sirène sur place si le niveau l'exige.

Le serveur central reste l'autorité pour les alertes, les SMS et l'historique ;
le boîtier garantit seulement que l'atelier est prévenu quand tout le reste
est coupé.

Réglages :
    SASI_SITE                 fichier de site (brasserie)
    SASI_MQTT_LOCAL           serveur de messages du site (localhost)
    SASI_CENTRAL_HOTE, SASI_CENTRAL_PORT, SASI_CENTRAL_UTILISATEUR,
    SASI_CENTRAL_MOT_DE_PASSE, SASI_CENTRAL_TLS   serveur central
    SASI_FILE_ATTENTE         chemin de la file (journaux/boitier.sqlite)
    SASI_ALARME_COMMANDE, SASI_SIRENE_COMMANDE    voir boitier/alarme.py
"""

import json
import os
import threading
import time
from pathlib import Path

from boitier.alarme import AlarmeVocale
from boitier.file_attente import FileAttente
from boitier.relais import Relais
from connecteur.main import Connecteur
from ia.site import Site

RACINE = Path(__file__).resolve().parents[1]
SUJETS_TRANSMIS = ("sasi/{site}/+/mesures", "sasi/{site}/contexte", "sasi/{site}/+/image")


class DetectionMinimale:
    """Seuils fixes du site : ce qui reste quand aucun modèle n'est disponible.

    Moins fine que l'IA, elle n'anticipe rien ; mais une urgence sur seuil fixe
    est précisément ce qui ne doit jamais rester sans alarme.
    """

    def __init__(self, site):
        self.site = site
        self.niveaux = {}

    def traiter(self, mesure):
        equipement = mesure["equipement"]
        inspection, urgence = self.site.seuils_fixes(equipement)
        t = mesure["t_max"]
        niveau = "normal"
        if inspection is not None and t >= inspection:
            niveau = "inspection"
        if urgence is not None and t >= urgence:
            niveau = "urgence"
        ancien = self.niveaux.get(equipement, "normal")
        self.niveaux[equipement] = niveau
        return {"niveau": niveau, "changement": niveau != ancien}


class BoitierLocal:
    """Assemblage testable : aucune connexion réseau ici."""

    def __init__(self, site, file, alarme, detection=None):
        self.site = site
        self.file = file
        self.alarme = alarme
        self.detection = detection
        self.minimale = DetectionMinimale(site)
        self.connecteur = Connecteur(site)

    def recevoir(self, sujet, charge_utile, maintenant=None):
        """Un message des caméras ou du contexte : file d'abord, jugement ensuite."""
        try:
            fiche = json.loads(charge_utile)
        except (ValueError, TypeError):
            return []
        # Le contexte (marche, charge) est rare et indispensable au modèle : il ne
        # doit jamais être abandonné quand la file déborde ; les mesures, si.
        self.file.ajouter(sujet, fiche, prioritaire=sujet.endswith("/contexte"))
        if sujet.endswith("/contexte"):
            if self.detection is not None:
                self.detection.majorer_contexte(fiche)
            return []
        if not sujet.endswith("/mesures"):
            return []
        changements = []
        for mesure in self.connecteur.traiter_message(sujet, json.dumps(fiche), maintenant):
            niveau = self._juger(mesure)
            if niveau is not None:
                equipement = mesure["equipement"]
                self.alarme.niveau(equipement, niveau, self.site.nom_equipement(equipement),
                                   self.site.zone(equipement))
                changements.append((equipement, niveau))
        return changements

    def _juger(self, mesure):
        """Niveau nouveau de l'équipement, ou None s'il n'a pas changé."""
        if self.detection is not None:
            etat = self.detection.traiter(mesure)
            if etat is not None:
                return etat["niveau"] if etat["changement"] else None
        etat = self.minimale.traiter(mesure)
        return etat["niveau"] if etat["changement"] else None


# ---------------------------------------------------------------- exécution
def _client_central():
    import paho.mqtt.client as mqtt
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="sasi-boitier",
                         clean_session=False)
    if os.environ.get("SASI_CENTRAL_UTILISATEUR"):
        client.username_pw_set(os.environ["SASI_CENTRAL_UTILISATEUR"],
                               os.environ.get("SASI_CENTRAL_MOT_DE_PASSE", ""))
    if os.environ.get("SASI_CENTRAL_TLS") == "1":
        client.tls_set()
    client.reconnect_delay_set(min_delay=2, max_delay=60)
    return client


def principal():
    import paho.mqtt.client as mqtt

    site = Site.charger(os.environ.get("SASI_SITE", "brasserie"))
    file = FileAttente(os.environ.get("SASI_FILE_ATTENTE",
                                      RACINE / "journaux" / "boitier.sqlite"))
    detection = None
    try:
        from ia.modeles_en_service import charger, charger_seuils
        from ia.service import ServiceIA
        modeles, calibrages = charger(site)
        ia = ServiceIA(site, modeles, calibrages, seuils=charger_seuils(site))

        class Adaptateur:
            def majorer_contexte(self, fiche):
                ia.majorer_contexte(fiche)

            def traiter(self, mesure):
                return ia.traiter(mesure)

        detection = Adaptateur()
        print(f"Boîtier : IA chargée ({len(modeles)} famille(s))", flush=True)
    except Exception as souci:
        print(f"Boîtier : IA indisponible ({souci}) — seuils fixes seulement", flush=True)

    boitier = BoitierLocal(site, file, AlarmeVocale(), detection)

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
    threading.Thread(target=relais.tourner, daemon=True, name="sasi-relais").start()

    local = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="sasi-boitier-local")

    def a_la_connexion(client, donnees, drapeaux, code, proprietes=None):
        for sujet in SUJETS_TRANSMIS:
            client.subscribe(sujet.format(site=site.identifiant), qos=1)
        print("Boîtier prêt : écoute des caméras du site", flush=True)

    local.on_connect = a_la_connexion
    local.on_message = lambda c, d, message: boitier.recevoir(message.topic, message.payload)
    local.connect(os.environ.get("SASI_MQTT_LOCAL", "localhost"), 1883)
    local.loop_start()
    try:
        while True:
            boitier.alarme.repeter()
            etat = file.etat()
            if etat["alerte"]:
                print(f"Boîtier : file d'attente remplie à {etat['remplissage']:.0%}", flush=True)
            time.sleep(10)
    finally:
        local.loop_stop()
        central.loop_stop()


if __name__ == "__main__":
    principal()
