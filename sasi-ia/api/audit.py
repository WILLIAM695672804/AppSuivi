"""Journal d'audit inaltérable : qui a fait quoi, quand, depuis où (A-06).

Chaque entrée scelle la précédente : son empreinte couvre son propre contenu et
l'empreinte de l'entrée d'avant. Modifier, supprimer, insérer ou réordonner une
ligne rompt la chaîne à cet endroit, et la vérification le dit.

Deux limites, assumées et compensées :
  - une chaîne simple peut être entièrement recalculée par qui détient le
    fichier. Si SASI_AUDIT_CLE est défini, les empreintes deviennent des HMAC :
    sans la clé, impossible de refaire une chaîne qui vérifie ;
  - supprimer tout le fichier ne laisse rien à vérifier. Le sceau du jour
    (nombre d'entrées et dernière empreinte) est donc publié pour être recopié
    hors du serveur : un journal raccourci ne correspond plus au sceau recopié.

Format : une ligne JSON par entrée (journaux/audit.jsonl). Bibliothèque standard
seulement. Les données personnelles se limitent à l'identifiant du compte et à
l'adresse réseau (loi n° 2024/017, minimisation).
"""

import hashlib
import hmac
import json
import os
import threading
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
CHEMIN_PAR_DEFAUT = Path(os.environ.get("SASI_AUDIT", RACINE / "journaux" / "audit.jsonl"))
ORIGINE = "0" * 64


def _canonique(entree):
    """Sérialisation stable : mêmes données, mêmes octets, même empreinte."""
    return json.dumps({k: v for k, v in entree.items() if k != "empreinte"},
                      sort_keys=True, ensure_ascii=False, separators=(",", ":"))


class JournalAudit:
    def __init__(self, chemin=None, cle=None, horloge=time.time):
        self.chemin = Path(chemin) if chemin else CHEMIN_PAR_DEFAUT
        cle = cle if cle is not None else os.environ.get("SASI_AUDIT_CLE", "")
        self.cle = cle.encode("utf-8") if cle else None
        self.horloge = horloge
        self._verrou = threading.Lock()
        self._dernier = None          # (numero, empreinte), lu au premier ajout

    # ---------- empreinte ----------
    def _sceller(self, entree, mode=None):
        """Empreinte d'une entrée. « mode » : celui inscrit dans l'entrée (« hmac »),
        sinon celui de ce journal. Un journal ouvert sans clé ne peut pas sceller en HMAC."""
        octets = _canonique(entree).encode("utf-8")
        mode = mode or entree.get("mode") or ("hmac" if self.cle else "sha256")
        if mode == "hmac":
            if not self.cle:
                return None
            return hmac.new(self.cle, octets, hashlib.sha256).hexdigest()
        return hashlib.sha256(octets).hexdigest()

    def _derniere_entree(self):
        if self._dernier is not None:
            return self._dernier
        numero, empreinte = 0, ORIGINE
        if self.chemin.exists():
            with self.chemin.open(encoding="utf-8") as fichier:
                for ligne in fichier:
                    if ligne.strip():
                        try:
                            fiche = json.loads(ligne)
                            numero, empreinte = fiche["n"], fiche["empreinte"]
                        except (ValueError, KeyError):
                            continue
        self._dernier = (numero, empreinte)
        return self._dernier

    # ---------- écriture ----------
    def ajouter(self, action, utilisateur=None, role=None, adresse=None, cible=None,
                details=None, reussi=True):
        """Ajoute une entrée et la renvoie. Ne lève jamais pour un disque plein :
        l'audit ne doit pas empêcher d'alerter, l'échec est signalé à la console."""
        with self._verrou:
            numero, precedente = self._derniere_entree()
            entree = {
                "n": numero + 1,
                "horodatage": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.horloge())),
                "utilisateur": utilisateur, "role": role, "adresse": adresse,
                "action": action, "cible": cible, "reussi": bool(reussi),
                "details": details or {}, "precedente": precedente,
            }
            if self.cle:
                entree["mode"] = "hmac"            # couvert par l'empreinte, comme le reste
            entree["empreinte"] = self._sceller(entree)
            try:
                self.chemin.parent.mkdir(parents=True, exist_ok=True)
                with self.chemin.open("a", encoding="utf-8") as fichier:
                    fichier.write(json.dumps(entree, ensure_ascii=False) + "\n")
                    fichier.flush()
                    os.fsync(fichier.fileno())
                self._dernier = (entree["n"], entree["empreinte"])
            except OSError as souci:
                print(f"Audit : entrée non écrite ({souci})", flush=True)
            return entree

    # ---------- lecture ----------
    def lire(self, nombre=100, action=None, utilisateur=None):
        """Les dernières entrées, la plus récente d'abord."""
        if not self.chemin.exists():
            return []
        entrees = []
        with self.chemin.open(encoding="utf-8") as fichier:
            for ligne in fichier:
                try:
                    fiche = json.loads(ligne)
                except ValueError:
                    continue
                if action and fiche.get("action") != action:
                    continue
                if utilisateur and fiche.get("utilisateur") != utilisateur:
                    continue
                entrees.append(fiche)
        return list(reversed(entrees[-nombre:]))

    def verifier(self):
        """Recalcule toute la chaîne. Indépendant du chemin d'écriture.

        Renvoie {"intact", "entrees", "rupture": None | {n, ligne, motif}, "sceau"}.
        """
        if not self.chemin.exists():
            return {"intact": True, "entrees": 0, "rupture": None,
                    "sceau": self._sceau(0, ORIGINE)}
        attendu_n, precedente, cle_en_service = 0, ORIGINE, False
        with self.chemin.open(encoding="utf-8") as fichier:
            for rang, ligne in enumerate(fichier, start=1):
                if not ligne.strip():
                    continue
                try:
                    fiche = json.loads(ligne)
                except ValueError:
                    return self._rupture(attendu_n, rang, "ligne illisible")
                if fiche.get("n") != attendu_n + 1:
                    return self._rupture(attendu_n, rang,
                                         f"numéro {fiche.get('n')} au lieu de {attendu_n + 1}")
                if fiche.get("precedente") != precedente:
                    return self._rupture(attendu_n, rang, "chaînage rompu")
                # Mode de scellement de l'entrée : inscrit (« hmac »), ou ancien
                # format sans mention (SHA-256 simple, ou HMAC d'avant la mention).
                if fiche.get("mode") == "hmac":
                    if not self.cle:
                        return self._rupture(attendu_n, rang, "clé AUDIT_CLE nécessaire pour vérifier")
                    mode = "hmac"
                elif hmac.compare_digest(str(fiche.get("empreinte")),
                                         self._sceller(fiche, "sha256")):
                    mode = "sha256"
                elif self.cle and hmac.compare_digest(str(fiche.get("empreinte")),
                                                      str(self._sceller(fiche, "hmac"))):
                    mode = "hmac"
                else:
                    return self._rupture(attendu_n, rang, "contenu modifié")
                attendu = self._sceller(fiche, mode)
                if attendu is None or not hmac.compare_digest(str(fiche.get("empreinte")), attendu):
                    return self._rupture(attendu_n, rang, "contenu modifié")
                # Une fois la clé en service, un retour au simple SHA-256 trahirait une
                # chaîne refaite sans la clé.
                if mode == "sha256" and cle_en_service:
                    return self._rupture(attendu_n, rang, "scellement par clé abandonné")
                cle_en_service = cle_en_service or mode == "hmac"
                attendu_n, precedente = fiche["n"], fiche["empreinte"]
        return {"intact": True, "entrees": attendu_n, "rupture": None,
                "sceau": self._sceau(attendu_n, precedente)}

    def _rupture(self, derniere_bonne, ligne, motif):
        return {"intact": False, "entrees": derniere_bonne,
                "rupture": {"n": derniere_bonne + 1, "ligne": ligne, "motif": motif},
                "sceau": None}

    def _sceau(self, nombre, empreinte):
        return {"entrees": nombre, "derniere_empreinte": empreinte,
                "cle": bool(self.cle),
                "le": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.horloge()))}

    def sceau(self):
        """État à recopier hors du serveur (courriel, carnet, autre machine)."""
        numero, empreinte = self._derniere_entree()
        return self._sceau(numero, empreinte)

    def comparer_au_sceau(self, sceau):
        """Le journal contient-il encore l'entrée scellée, avec la même empreinte ?"""
        if not sceau or not self.chemin.exists():
            return False
        with self.chemin.open(encoding="utf-8") as fichier:
            for ligne in fichier:
                try:
                    fiche = json.loads(ligne)
                except ValueError:
                    continue
                if fiche.get("n") == sceau.get("entrees"):
                    return fiche.get("empreinte") == sceau.get("derniere_empreinte")
        return sceau.get("entrees") == 0
