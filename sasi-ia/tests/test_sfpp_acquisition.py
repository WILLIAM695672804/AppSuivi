"""Tests de l'acquisition SFPP (niveau 2) : Modbus, ADAM, OPC UA, vibration, horloge,
passerelle. Les échanges Modbus et OPC UA réels passent par des serveurs locaux
lancés pour l'occasion ; ils sont ignorés si la bibliothèque manque."""

import json
import socket
import struct
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from boitier.file_attente import FileAttente
from ia.site import Site
from sfpp import jumeau
from sfpp.acquisition import adresses, horloge, lecteurs, passerelle, vibration

SITE = Site.charger("sfpp_pilote")


def capteur(identifiant):
    for e in SITE.liste():
        for c in SITE.equipements[e]["capteurs"]:
            if c["id"] == identifiant:
                return c
    raise KeyError(identifiant)


class ClientFactice:
    connected = True

    def __init__(self, registres):
        self.registres = registres
        self.appels = []

    def read_holding_registers(self, adresse, count=1, device_id=None):
        self.appels.append(("hr", adresse, count, device_id))
        return SimpleNamespace(registers=self.registres[adresse:adresse + count],
                               isError=lambda: False)

    read_input_registers = read_holding_registers


def port_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_vibration_retrouve_les_bandes_du_jumeau():
    bandes = [0.8, 2.5, 0.4, 3.0]
    resultat = vibration.caracteristiques(jumeau.signal_vibratoire(bandes), 25600)
    for rang, attendu in enumerate(bandes, start=1):
        assert abs(resultat[f"vib_bande_{rang}"] - attendu) < 0.1 * attendu + 0.05, resultat
    assert abs(resultat["vibration_rms"] - np.sqrt(sum(b * b for b in bandes))) < 0.2


def test_chocs_de_roulement_elevent_le_kurtosis():
    sain = jumeau.signal_vibratoire([1, 1, 0.3, 0.1])
    chocs = sain.copy()
    chocs[::2560] += 40
    assert vibration.caracteristiques(chocs, 25600)["kurtosis"] > \
        2 * vibration.caracteristiques(sain, 25600)["kurtosis"]


def test_adresses_du_site_toutes_lisibles():
    for e in SITE.liste():
        for c in SITE.equipements[e]["capteurs"]:
            adresses.lire(c["protocole"], c.get("adresse"))
    a = adresses.lire("modbus_rtu", "/dev/ttyUSB0:9600/u3/ir1")
    assert (a.transport, a.hote, a.port, a.unite, a.table, a.registre) == \
        ("rtu", "/dev/ttyUSB0", 9600, 3, "ir", 1)
    try:
        adresses.lire("modbus_tcp", "192.168.1.1/hr4")
        raise AssertionError("adresse invalide acceptée")
    except ValueError:
        pass


def test_decodage_des_registres():
    assert lecteurs.decoder([0xFF9C], "int16", echelle=0.1) == -10.0
    mots = struct.unpack(">HH", struct.pack(">f", 315.25))
    assert lecteurs.decoder(mots, "float32") == 315.25
    assert lecteurs.decoder([mots[1], mots[0]], "float32", ordre="CDAB") == 315.25


def test_lecteurs_modbus_et_adam_avec_client_factice():
    pt100 = lecteurs.LecteurModbus(capteur("Z1-TGBT-01-PT100"), ClientFactice([432]))
    assert abs(pt100.lire() - 43.2) < 1e-9
    mots = list(struct.unpack(">HH", struct.pack(">f", 318.5)))
    courant = lecteurs.LecteurModbus(capteur("Z1-TGBT-01-I3"), ClientFactice([0] * 4 + mots))
    assert courant.lire() == 318.5
    co = lecteurs.LecteurAdam(capteur("Z3-SIL-01-CO"), ClientFactice([6553]))
    assert abs(co.lire() - 100.0) < 0.1, "10 % de l'étendue 0–1 000 ppm"


def test_modbus_tcp_reel():
    try:
        from pymodbus.server import StartTcpServer
        from pymodbus.datastore import ModbusServerContext
    except ImportError:
        print("  (pymodbus absent : échange réel ignoré)")
        return
    try:
        from pymodbus.datastore import ModbusDeviceContext as Contexte
    except ImportError:
        from pymodbus.datastore import ModbusSlaveContext as Contexte
    from pymodbus.datastore import ModbusSequentialDataBlock
    port = port_libre()
    mots = list(struct.unpack(">HH", struct.pack(">f", 271.5)))
    bloc = ModbusSequentialDataBlock(1, [0] * 4 + mots + [0] * 10)
    contexte = Contexte(hr=bloc, ir=ModbusSequentialDataBlock(1, [512] * 10))
    try:
        serveur = ModbusServerContext(devices={1: contexte}, single=False)
    except TypeError:
        serveur = ModbusServerContext(slaves={1: contexte}, single=False)
    threading.Thread(target=StartTcpServer, kwargs={"context": serveur,
                     "address": ("127.0.0.1", port)}, daemon=True).start()
    time.sleep(1.0)
    fiche = dict(capteur("Z1-TGBT-01-I3"), adresse=f"127.0.0.1:{port}/u1/hr4")
    assert abs(lecteurs.LecteurModbus(fiche).lire() - 271.5) < 1e-6
    pt100 = dict(capteur("Z1-TGBT-01-PT100"), adresse=f"127.0.0.1:{port}/u1/ir0")
    assert abs(lecteurs.LecteurModbus(pt100).lire() - 51.2) < 1e-6


def test_opcua_reel():
    try:
        from asyncua.sync import Server
    except ImportError:
        print("  (asyncua absent : échange réel ignoré)")
        return
    port = port_libre()
    serveur = Server()
    serveur.set_endpoint(f"opc.tcp://127.0.0.1:{port}/")
    espace = serveur.register_namespace("sfpp")
    noeud = serveur.nodes.objects.add_variable(f"ns={espace};s=M01.Vitesse", "Vitesse", 1478.0)
    serveur.start()
    try:
        fiche = dict(capteur("Z2-MOT-01-N"),
                     adresse=f"opc.tcp://127.0.0.1:{port}/ns={espace};s=M01.Vitesse")
        lecteur = lecteurs.LecteurOPCUA(fiche)
        assert lecteur.lire() == 1478.0
        noeud.write_value(1450.0)
        assert lecteur.lire() == 1450.0
        lecteur._client.disconnect()
    finally:
        serveur.stop()


class LecteurScripte:
    def __init__(self, valeurs):
        self.valeurs = list(valeurs)

    def lire(self):
        valeur = self.valeurs.pop(0) if self.valeurs else None
        if valeur is None:
            raise lecteurs.ErreurLecture("délai dépassé")
        return valeur


def test_passerelle_moyenne_emet_et_signale_un_capteur_muet():
    with tempfile.TemporaryDirectory() as dossier:
        file = FileAttente(Path(dossier) / "f.sqlite")
        lecteurs_ = {"Z1-TGBT-01-I1": LecteurScripte([300, 310, 320, 330, 340] + [350] * 60),
                     "Z1-TGBT-01-PT100": LecteurScripte([]),
                     "Z1-TGBT-01-CAM": None}
        porte = passerelle.Passerelle(SITE, file, lecteurs_, journal=lambda m: None)
        for instant in np.arange(0, 1.0, 0.2):        # 5 Hz pour le courant, 1 Hz la PT100
            porte.scruter(1000 + instant)
        porte.pousser("Z1-TGBT-01", "temperature_thermique", 44.0)
        envoyes = porte.emettre(1001)
        assert envoyes[0]["valeurs"]["courant_l1"] == 320.0
        assert envoyes[0]["lectures"]["courant_l1"] == 5
        assert envoyes[0]["valeurs"]["temperature_thermique"] == 44.0
        for k in range(10):
            porte.scruter(1002 + k)
        sujets = [l[1] for l in file.prochains(50)]
        assert sujets.count("sasi/SFPP01/interne/alertes_techniques") == 1, "une seule alerte"
        assert "sasi/SFPP01/Z1-TGBT-01/grandeurs" in sujets
        technique = [json.loads(l[2]) for l in file.prochains(50) if "interne" in l[1]][0]
        assert technique["type"] == "capteur_muet" and technique["capteur"] == "Z1-TGBT-01-PT100"


def test_passerelle_transmet_les_indicateurs_vibratoires_pas_le_signal():
    with tempfile.TemporaryDirectory() as dossier:
        file = FileAttente(Path(dossier) / "f.sqlite")
        porte = passerelle.Passerelle(SITE, file, {}, journal=lambda m: None)
        porte.recevoir_vibration("Z2-MOT-01", jumeau.signal_vibratoire([1, 1, 1, 1]), 25600)
        message = porte.emettre(10)[0]
        assert {"vibration_rms", "vib_bande_4", "kurtosis"} <= set(message["valeurs"])
        assert len(json.dumps(message)) < 1000
        assert passerelle.decoder_message(json.dumps(message))["equipement"] == "Z2-MOT-01"


def test_horloge_mesure_l_ecart_ntp():
    decalage = 3.0

    def serveur(demande):
        maintenant = 1_000_000.0 + decalage + horloge.EPOQUE_NTP
        secondes = int(maintenant)
        fraction = int((maintenant - secondes) * 2 ** 32)
        reponse = bytearray(48)
        reponse[32:40] = struct.pack("!II", secondes, fraction)
        reponse[40:48] = struct.pack("!II", secondes, fraction)
        return bytes(reponse)

    ecart = horloge.ecart(horloge=lambda: 1_000_000.0, envoyer=serveur)
    assert abs(ecart - decalage) < 1e-6
    resultat = horloge.verifier(horloge=lambda: 1_000_000.0, envoyer=serveur)
    assert not resultat["conforme"] and "décalée" in resultat["message"]


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    echecs = 0
    for t in tests:
        try:
            t()
            print(f"  OK   {t.__name__}")
        except Exception as e:
            echecs += 1
            print(f"  ECHEC {t.__name__} : {type(e).__name__} {e}")
    print(f"\n{len(tests) - echecs}/{len(tests)} tests réussis")
    sys.exit(1 if echecs else 0)
