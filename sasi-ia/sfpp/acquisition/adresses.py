"""Lecture des adresses de capteurs déclarées dans le fichier de site.

    192.168.10.22:502/u1/hr4            Modbus TCP, unité 1, registre de maintien 4
    /dev/ttyUSB0:9600/u3/ir1            Modbus RTU, 9 600 bauds, unité 3, registre d'entrée 1
    192.168.10.40:502/adam6017/ai0      module Advantech ADAM-6017, voie analogique 0
    opc.tcp://192.168.10.30:4840/ns=2;s=M01.Vitesse    nœud OPC UA
"""

import re
from dataclasses import dataclass

TABLES = {"hr": "maintien", "ir": "entree", "co": "bobine", "di": "entree_tor"}


@dataclass(frozen=True)
class AdresseModbus:
    transport: str          # tcp ou rtu
    hote: str               # adresse IP ou port série
    port: int               # port TCP ou débit en bauds
    unite: int
    table: str              # hr, ir, co, di
    registre: int


@dataclass(frozen=True)
class AdresseAdam:
    hote: str
    port: int
    modele: str
    voie: int


@dataclass(frozen=True)
class AdresseOPCUA:
    point_de_terminaison: str
    noeud: str


_MODBUS = re.compile(r"^(?P<hote>[^:]+):(?P<port>\d+)/u(?P<unite>\d+)/(?P<table>hr|ir|co|di)(?P<reg>\d+)$")
_ADAM = re.compile(r"^(?P<hote>[^:/]+):(?P<port>\d+)/(?P<modele>adam\d+)/ai(?P<voie>\d+)$")
_OPCUA = re.compile(r"^(?P<terminaison>opc\.tcp://[^/]+)/(?P<noeud>ns=\d+;[isgb]=.+)$")


def lire(protocole, adresse):
    """Transforme l'adresse texte d'un capteur en adresse typée."""
    if protocole in ("modbus_tcp", "modbus_rtu"):
        m = _MODBUS.match(adresse or "")
        if not m:
            raise ValueError(f"Adresse Modbus illisible : {adresse!r}")
        return AdresseModbus("tcp" if protocole == "modbus_tcp" else "rtu", m["hote"],
                             int(m["port"]), int(m["unite"]), m["table"], int(m["reg"]))
    if protocole == "adam":
        m = _ADAM.match(adresse or "")
        if not m:
            raise ValueError(f"Adresse ADAM illisible : {adresse!r}")
        return AdresseAdam(m["hote"], int(m["port"]), m["modele"], int(m["voie"]))
    if protocole == "opcua":
        m = _OPCUA.match(adresse or "")
        if not m:
            raise ValueError(f"Adresse OPC UA illisible : {adresse!r}")
        return AdresseOPCUA(m["terminaison"], m["noeud"])
    if protocole == "mqtt":
        return None
    raise ValueError(f"Protocole inconnu : {protocole}")
