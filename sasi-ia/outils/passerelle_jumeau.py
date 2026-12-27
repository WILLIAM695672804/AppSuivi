"""Passerelle du jumeau Blender : présenter SASI en ligne avec la maquette d'un poste.

    Blender ──MQTT local──► passerelle ──HTTPS──► SASI en ligne
    Blender ◄─MQTT local─── passerelle ◄─HTTPS─── alertes et niveaux de SASI

Sur le poste qui fait la présentation, Blender publie ses mesures sur un serveur
de messages local, comme d'habitude. La passerelle les écoute, les envoie au
serveur en ligne par lots, et republie localement l'avis de SASI : la maquette
change de couleur selon l'analyse faite en ligne.

C'est la passerelle qui ouvre les connexions, avec un jeton : le serveur
n'ouvre aucun port sur Internet. Le mode « Présentation avec Blender » doit être
choisi dans Administration › Essais et présentation.

Réglages (variables d'environnement, ou jumeau_blender/passerelle.env) :
    SASI_SERVEUR            https://smartpredict.the7ing.site
    SASI_PASSERELLE_JETON   identique à celui du serveur
    SASI_PASSERELLE_MQTT    serveur de messages local (localhost)
    SASI_PASSERELLE_PORT    son port (1883)

Lancement habituel : jumeau_blender/presenter.bash
"""

import json
import os
import queue
import sys
import threading
import time
import urllib.error
import urllib.request

SERVEUR = os.environ.get("SASI_SERVEUR", "http://127.0.0.1:8000").rstrip("/")
JETON = os.environ.get("SASI_PASSERELLE_JETON", "")
MQTT_HOTE = os.environ.get("SASI_PASSERELLE_MQTT", "localhost")
MQTT_PORT = int(os.environ.get("SASI_PASSERELLE_PORT", "1883"))
LOT = 500
PERIODE_S = 0.3
FILE_MAX = 30000                  # au-delà, les plus anciennes mesures sont abandonnées


def appeler(chemin, corps=None, delai=30):
    requete = urllib.request.Request(
        f"{SERVEUR}{chemin}", data=json.dumps(corps).encode("utf-8") if corps is not None
        else None, method="POST" if corps is not None else "GET",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {JETON}"})
    with urllib.request.urlopen(requete, timeout=delai) as reponse:
        return json.loads(reponse.read() or b"{}")


def detail(souci):
    if isinstance(souci, urllib.error.HTTPError):
        try:
            return f"{souci.code} : {json.loads(souci.read()).get('detail')}"
        except (ValueError, AttributeError):
            return str(souci.code)
    return str(souci)


class Passerelle:
    def __init__(self, site):
        self.site = site
        self.file = queue.Queue()
        self.envoyes = 0
        self.abandonnes = 0
        self.retours = 0
        self.arret = threading.Event()
        import paho.mqtt.client as mqtt
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                  client_id=f"sasi-passerelle-{os.getpid()}")

        def a_la_connexion(client, donnees, drapeaux, code, proprietes=None):
            for sujet in (f"sasi/{site}/+/mesures", f"sasi/{site}/contexte",
                          f"sasi/{site}/jumeau/pannes", f"sasi/{site}/jumeau/horloge"):
                client.subscribe(sujet, qos=1)
            print(f"Serveur de messages local {MQTT_HOTE}:{MQTT_PORT} : écoute du jumeau "
                  f"du site {site}", flush=True)

        def a_la_reception(client, donnees, message):
            try:
                charge = json.loads(message.payload)
            except ValueError:
                return
            if self.file.qsize() >= FILE_MAX:
                try:
                    self.file.get_nowait()
                    self.abandonnes += 1
                except queue.Empty:
                    pass
            self.file.put({"sujet": message.topic, "charge": charge})

        self.client.on_connect = a_la_connexion
        self.client.on_message = a_la_reception

    def envoyer(self):
        """Remonte les mesures par lots ; un refus du serveur est dit clairement."""
        attente, dernier_souci = 1, None
        while not self.arret.is_set():
            lot = []
            while len(lot) < LOT:
                try:
                    lot.append(self.file.get(timeout=PERIODE_S if not lot else 0))
                except queue.Empty:
                    break
            if not lot:
                continue
            while not self.arret.is_set():
                try:
                    reponse = appeler("/api/passerelle/messages", {"messages": lot})
                    self.envoyes += reponse.get("acceptes", 0)
                    attente, dernier_souci = 1, None
                    break
                except (urllib.error.URLError, OSError, ValueError) as souci:
                    texte = detail(souci)
                    if texte != dernier_souci:
                        print(f"Envoi refusé ou impossible ({texte}) : nouvel essai", flush=True)
                        dernier_souci = texte
                    time.sleep(attente)
                    attente = min(attente * 2, 15)

    def redescendre(self):
        """Republie localement les alertes et niveaux de SASI, pour la maquette."""
        numero = -1
        while not self.arret.is_set():
            try:
                reponse = appeler(f"/api/passerelle/retours?depuis={numero}", delai=40)
                for message in reponse.get("messages", []):
                    self.client.publish(message["sujet"], message["charge"], qos=1)
                    self.retours += 1
                numero = reponse.get("numero", numero)
            except (urllib.error.URLError, OSError, ValueError) as souci:
                print(f"Avis de SASI indisponible ({detail(souci)}) : nouvel essai", flush=True)
                time.sleep(3)

    def lancer(self):
        self.client.connect(MQTT_HOTE, MQTT_PORT, keepalive=30)
        self.client.loop_start()
        for cible in (self.envoyer, self.redescendre):
            threading.Thread(target=cible, daemon=True).start()
        try:
            while True:
                time.sleep(30)
                print(f"  {self.envoyes} messages envoyés, {self.retours} avis reçus, "
                      f"{self.file.qsize()} en attente"
                      + (f", {self.abandonnes} abandonnés" if self.abandonnes else ""),
                      flush=True)
        except KeyboardInterrupt:
            self.arret.set()
            self.client.loop_stop()


def principal():
    if not JETON:
        sys.exit("SASI_PASSERELLE_JETON manquant : il doit être identique à celui du serveur.")
    attente = 2
    while True:
        try:
            site = appeler("/api/passerelle/site")
            break
        except (urllib.error.URLError, OSError, ValueError) as souci:
            print(f"Serveur {SERVEUR} injoignable ({detail(souci)}) : nouvel essai dans "
                  f"{attente} s", flush=True)
            time.sleep(attente)
            attente = min(attente * 2, 60)
    print(f"Passerelle prête : {SERVEUR} ({site['nom']}, {site['identifiant']}).", flush=True)
    if site.get("mode") != "blender":
        print("  Attention : le mode actif du serveur n'est pas « Présentation avec Blender ». "
              "Choisissez-le dans Administration › Essais et présentation.", flush=True)
    Passerelle(site["identifiant"]).lancer()


if __name__ == "__main__":
    principal()
