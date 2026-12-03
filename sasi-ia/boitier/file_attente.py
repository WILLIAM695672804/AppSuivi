"""File d'attente persistante du boîtier : écrire d'abord, transmettre ensuite (A-08).

Pendant une coupure d'internet ou un délestage, les mesures ne doivent pas se
perdre. La règle des passerelles industrielles est simple : chaque message est
d'abord écrit sur disque, et c'est la file — non la connexion — qui fait foi.
Il n'en sort qu'une fois l'accusé de réception du serveur central obtenu.

  - identifiant unique attribué à la source, triable dans le temps : le
    serveur central reconnaît un message reçu deux fois (MQTT garantit « au
    moins une fois », pas « exactement une fois ») ;
  - renvoi dans l'ordre chronologique ;
  - file bornée : pleine, elle abandonne d'abord les mesures les plus
    anciennes, jamais les alertes ; sa profondeur est surveillée.

SQLite, de la bibliothèque standard, en mode WAL : une coupure de courant au
milieu d'une écriture ne corrompt pas la file.
"""

import json
import os
import sqlite3
import threading
import time
from pathlib import Path

CAPACITE_PAR_DEFAUT = 500_000          # environ 3 jours de mesures d'un site de 20 équipements
SEUIL_ALERTE = 0.8                     # 80 % de remplissage : alerte technique


_SEQUENCE = {"ms": -1, "rang": 0}
_VERROU_SEQUENCE = threading.Lock()


def identifiant_message(horloge=time.time):
    """Identifiant triable dans le temps (dans l'esprit des ULID).

    Millisecondes, puis un rang croissant : deux messages de la même
    milliseconde gardent leur ordre d'écriture, ce qu'un simple aléa ne
    garantirait pas. L'aléa final distingue deux boîtiers.
    """
    with _VERROU_SEQUENCE:
        ms = int(horloge() * 1000)
        if ms <= _SEQUENCE["ms"]:
            ms, _SEQUENCE["rang"] = _SEQUENCE["ms"], _SEQUENCE["rang"] + 1
        else:
            _SEQUENCE["rang"] = 0
        _SEQUENCE["ms"] = ms
        return f"{ms:013d}-{_SEQUENCE['rang']:06d}-{os.urandom(3).hex()}"


class FileAttente:
    def __init__(self, chemin, capacite=CAPACITE_PAR_DEFAUT):
        self.chemin = Path(chemin)
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        self.capacite = capacite
        self._verrou = threading.Lock()
        self.connexion = sqlite3.connect(str(self.chemin), check_same_thread=False,
                                         isolation_level=None)
        self.connexion.execute("PRAGMA journal_mode=WAL")
        self.connexion.execute("PRAGMA synchronous=NORMAL")
        self.connexion.execute(
            "CREATE TABLE IF NOT EXISTS message (id TEXT PRIMARY KEY, sujet TEXT NOT NULL, "
            "charge TEXT NOT NULL, prioritaire INTEGER NOT NULL DEFAULT 0, cree REAL NOT NULL)")
        self.abandonnes = 0

    def ajouter(self, sujet, charge, prioritaire=False, identifiant=None):
        """Écrit un message ; l'identifiant est ajouté à la charge s'il s'agit d'un dict."""
        identifiant = identifiant or identifiant_message()
        if isinstance(charge, dict):
            charge = dict(charge, id_message=identifiant)
            texte = json.dumps(charge, ensure_ascii=False)
        else:
            texte = charge
        with self._verrou:
            self.connexion.execute(
                "INSERT OR IGNORE INTO message VALUES (?, ?, ?, ?, ?)",
                (identifiant, sujet, texte, 1 if prioritaire else 0, time.time()))
            self._borner()
        return identifiant

    def _borner(self):
        nombre = self.connexion.execute("SELECT count(*) FROM message").fetchone()[0]
        exces = nombre - self.capacite
        if exces > 0:
            supprimes = self.connexion.execute(
                "DELETE FROM message WHERE id IN (SELECT id FROM message WHERE prioritaire = 0 "
                "ORDER BY id LIMIT ?)", (exces,)).rowcount
            self.abandonnes += supprimes

    def prochains(self, nombre=200):
        """Les plus anciens d'abord : [(id, sujet, charge)]."""
        with self._verrou:
            return self.connexion.execute(
                "SELECT id, sujet, charge FROM message ORDER BY id LIMIT ?", (nombre,)).fetchall()

    def retirer(self, identifiants):
        if not identifiants:
            return
        with self._verrou:
            self.connexion.executemany("DELETE FROM message WHERE id = ?",
                                       [(i,) for i in identifiants])

    def profondeur(self):
        with self._verrou:
            return self.connexion.execute("SELECT count(*) FROM message").fetchone()[0]

    def etat(self):
        profondeur = self.profondeur()
        return {"profondeur": profondeur, "capacite": self.capacite,
                "remplissage": round(profondeur / self.capacite, 4),
                "alerte": profondeur >= SEUIL_ALERTE * self.capacite,
                "abandonnes": self.abandonnes}

    def fermer(self):
        self.connexion.close()
