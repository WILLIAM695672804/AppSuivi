"""Lecteurs de capteurs industriels : Modbus TCP/RTU, modules ADAM, OPC UA (niveau 2).

Chaque lecteur rend une valeur physique (°C, A, V, ppm…) prête à transmettre.
Le décodage des registres est écrit ici plutôt que confié à la bibliothèque :
son interface a changé d'une version à l'autre, et l'ordre des mots d'un
flottant sur 32 bits varie selon le fabricant (« ABCD » ou « CDAB »).

Formats par défaut, selon le type de capteur (modifiables dans le fichier de
site par « format », « echelle », « decalage », « ordre », « plage ») :
  - sondes PT100, câbles thermométriques, hygromètres : entier signé ×0,1 ;
  - transformateurs de courant, analyseurs de réseau : flottant 32 bits ;
  - modules ADAM-6017 : entier non signé 0–65 535 ramené à la plage physique
    du transmetteur 4–20 mA.
"""

import struct
import threading

from sfpp.acquisition import adresses

FORMATS_PAR_TYPE = {
    "pt100": {"format": "int16", "echelle": 0.1},
    "cable_thermometrique": {"format": "int16", "echelle": 0.1},
    "hygrometre": {"format": "int16", "echelle": 0.1},
    "transformateur_courant": {"format": "float32"},
    "analyseur_reseau": {"format": "float32"},
}
PLAGES_ADAM = {"detecteur_gaz": (0.0, 1000.0), "transformateur_courant": (0.0, 100.0)}
NOMBRE_REGISTRES = {"int16": 1, "uint16": 1, "int32": 2, "uint32": 2, "float32": 2}


class ErreurLecture(OSError):
    pass


def decoder(registres, format_="int16", ordre="ABCD", echelle=1.0, decalage=0.0):
    """Registres Modbus (16 bits) → valeur physique."""
    mots = [int(r) & 0xFFFF for r in registres]
    if format_ in ("int16", "uint16"):
        brut = struct.unpack(">h" if format_ == "int16" else ">H", struct.pack(">H", mots[0]))[0]
    else:
        if len(mots) < 2:
            raise ErreurLecture("Deux registres attendus pour une valeur sur 32 bits.")
        if ordre == "CDAB":
            mots = [mots[1], mots[0]]
        octets = struct.pack(">HH", mots[0], mots[1])
        brut = struct.unpack({"int32": ">i", "uint32": ">I", "float32": ">f"}[format_], octets)[0]
    return brut * echelle + decalage


def reglages(capteur):
    base = dict(FORMATS_PAR_TYPE.get(capteur.get("type"), {"format": "int16"}))
    for cle in ("format", "echelle", "decalage", "ordre"):
        if cle in capteur:
            base[cle] = capteur[cle]
    return base


# ---------------------------------------------------------------- clients partagés
_CLIENTS = {}
_VERROU = threading.Lock()


def client_modbus(transport, hote, port):
    """Un client par liaison : plusieurs capteurs partagent le même module."""
    cle = (transport, hote, port)
    with _VERROU:
        if cle not in _CLIENTS:
            from pymodbus.client import ModbusSerialClient, ModbusTcpClient
            if transport == "tcp":
                _CLIENTS[cle] = ModbusTcpClient(hote, port=port, timeout=2)
            else:
                _CLIENTS[cle] = ModbusSerialClient(port=hote, baudrate=port, timeout=2)
        return _CLIENTS[cle]


def _lire_registres(client, table, registre, nombre, unite):
    if not getattr(client, "connected", True):
        client.connect()
    fonction = {"hr": client.read_holding_registers, "ir": client.read_input_registers}[table]
    # pymodbus ≥ 3.9 nomme l'esclave « device_id », les versions précédentes « slave »
    try:
        reponse = fonction(registre, count=nombre, device_id=unite)
    except TypeError:
        reponse = fonction(registre, count=nombre, slave=unite)
    if reponse is None or (hasattr(reponse, "isError") and reponse.isError()):
        raise ErreurLecture(f"Réponse Modbus en erreur : {reponse}")
    return reponse.registers


class LecteurModbus:
    def __init__(self, capteur, client=None):
        self.capteur = capteur
        self.adresse = adresses.lire(capteur["protocole"], capteur["adresse"])
        self.reglages = reglages(capteur)
        self._client = client

    def lire(self):
        a = self.adresse
        client = self._client or client_modbus(a.transport, a.hote, a.port)
        nombre = NOMBRE_REGISTRES[self.reglages.get("format", "int16")]
        try:
            registres = _lire_registres(client, a.table, a.registre, nombre, a.unite)
        except ErreurLecture:
            raise
        except Exception as souci:                  # liaison coupée, délai dépassé
            raise ErreurLecture(f"{self.capteur['id']} : {type(souci).__name__} {souci}") from souci
        return decoder(registres, **{("format_" if k == "format" else k): v
                                     for k, v in self.reglages.items()})


class LecteurAdam:
    """Advantech ADAM-6017 : huit voies analogiques en registres de maintien 0 à 7,
    valeur brute 0–65 535 sur l'étendue de la voie (4–20 mA par défaut)."""

    def __init__(self, capteur, client=None):
        self.capteur = capteur
        self.adresse = adresses.lire("adam", capteur["adresse"])
        self.plage = tuple(capteur.get("plage") or PLAGES_ADAM.get(capteur.get("type"), (0.0, 100.0)))
        self._client = client

    def lire(self):
        a = self.adresse
        client = self._client or client_modbus("tcp", a.hote, a.port)
        try:
            brut = _lire_registres(client, "hr", a.voie, 1, 1)[0]
        except ErreurLecture:
            raise
        except Exception as souci:
            raise ErreurLecture(f"{self.capteur['id']} : {type(souci).__name__} {souci}") from souci
        bas, haut = self.plage
        return bas + (int(brut) & 0xFFFF) / 65535.0 * (haut - bas)


class LecteurOPCUA:
    def __init__(self, capteur, client=None):
        self.capteur = capteur
        self.adresse = adresses.lire("opcua", capteur["adresse"])
        self._client = client

    def _connecter(self):
        if self._client is None:
            from asyncua.sync import Client
            self._client = Client(self.adresse.point_de_terminaison, timeout=2)
            self._client.connect()
        return self._client

    def lire(self):
        try:
            return float(self._connecter().get_node(self.adresse.noeud).read_value())
        except Exception as souci:
            self._client = None                      # reconnexion au prochain cycle
            raise ErreurLecture(f"{self.capteur['id']} : {type(souci).__name__} {souci}") from souci


def fabriquer(capteur, client=None):
    """Lecteur adapté au protocole du capteur ; None pour MQTT (valeurs poussées)."""
    protocole = capteur.get("protocole")
    if protocole in ("modbus_tcp", "modbus_rtu"):
        return LecteurModbus(capteur, client)
    if protocole == "adam":
        return LecteurAdam(capteur, client)
    if protocole == "opcua":
        return LecteurOPCUA(capteur, client)
    if protocole == "mqtt":
        return None
    raise ValueError(f"Protocole inconnu : {protocole}")
