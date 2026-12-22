"""Discussions avec l'IA du site (écran 10B).

Le LLM ne tourne pas sur le serveur : il tourne sur un poste du site (celui de
William) et se relie au serveur par un relais sortant (outils/relais_llm.py).
Le serveur ne fait que tenir les discussions et une file d'attente :

  1. une personne pose une question : un message « utilisateur » et une
     réponse « ia » à l'état « en_attente » sont ajoutés ;
  2. le relais demande du travail, reçoit la plus ancienne réponse en attente
     avec l'historique de sa discussion, et la passe à « en_cours » ;
  3. il interroge le LLM local, qui lit les données du site par des outils en
     lecture seule (api/outils_ia.py), puis renvoie le texte et ses sources.

Une réponse « en_cours » depuis plus de RELAIS_DELAI_S repasse en échec : le
poste a pu s'éteindre. Chaque discussion n'est visible que de son auteur.

Rangé dans journaux/discussions/<site>.json (volume conservé en production),
écriture atomique. Bibliothèque standard seulement.
"""

import json
import os
import secrets
import threading
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
RELAIS_DELAI_S = 300
TEXTE_MAX = 4000
DISCUSSIONS_PAR_PERSONNE = 200
STATUTS_FINIS = ("terminee", "echec", "interrompue")


def _maintenant():
    return time.time()


class Discussions:
    def __init__(self, site, dossier=None, horloge=_maintenant):
        dossier = Path(dossier or os.environ.get("SASI_DISCUSSIONS",
                                                 RACINE / "journaux" / "discussions"))
        self.chemin = dossier / f"{site.identifiant.lower()}.json"
        self.horloge = horloge
        self._verrou = threading.Lock()

    # ---------- disque ----------
    def _lire(self):
        try:
            return json.loads(self.chemin.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"discussions": {}}

    def _ecrire(self, contenu):
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        provisoire = self.chemin.with_suffix(".tmp")
        provisoire.write_text(json.dumps(contenu, ensure_ascii=False), encoding="utf-8")
        try:
            os.chmod(provisoire, 0o600)
        except OSError:
            pass
        os.replace(provisoire, self.chemin)

    @staticmethod
    def _resume(discussion):
        derniere = discussion["messages"][-1] if discussion["messages"] else None
        return {"id": discussion["id"], "titre": discussion["titre"],
                "cree_le": discussion["cree_le"], "maj_le": discussion["maj_le"],
                "contexte": discussion.get("contexte") or {},
                "en_attente": bool(derniere and derniere["role"] == "ia"
                                   and derniere["statut"] in ("en_attente", "en_cours"))}

    def _expirer(self, contenu):
        """Une réponse prise par le relais et jamais rendue passe en échec."""
        change = False
        for discussion in contenu["discussions"].values():
            for message in discussion["messages"]:
                if (message["role"] == "ia" and message["statut"] == "en_cours"
                        and self.horloge() - message.get("pris_le", 0) > RELAIS_DELAI_S):
                    message.update(statut="echec", texte="Le poste de l'IA n'a pas répondu "
                                   "à temps. Reposez la question, ou utilisez la recherche "
                                   "documentaire.")
                    change = True
        return change

    # ---------- côté personnes ----------
    def liste(self, auteur):
        contenu = self._lire()
        siennes = [d for d in contenu["discussions"].values() if d["auteur"] == auteur]
        return [self._resume(d) for d in sorted(siennes, key=lambda d: -d["maj_le"])]

    def lire(self, identifiant, auteur):
        with self._verrou:
            contenu = self._lire()
            if self._expirer(contenu):
                self._ecrire(contenu)
        discussion = contenu["discussions"].get(identifiant)
        if discussion is None or discussion["auteur"] != auteur:
            raise KeyError(identifiant)
        return discussion

    def creer(self, auteur, contexte=None):
        with self._verrou:
            contenu = self._lire()
            siennes = [d for d in contenu["discussions"].values() if d["auteur"] == auteur]
            if len(siennes) >= DISCUSSIONS_PAR_PERSONNE:       # les plus anciennes partent
                for ancienne in sorted(siennes, key=lambda d: d["maj_le"])[
                        :len(siennes) - DISCUSSIONS_PAR_PERSONNE + 1]:
                    del contenu["discussions"][ancienne["id"]]
            identifiant = f"D-{secrets.token_hex(5)}"
            contenu["discussions"][identifiant] = {
                "id": identifiant, "auteur": auteur, "titre": "Nouvelle discussion",
                "cree_le": self.horloge(), "maj_le": self.horloge(),
                "contexte": contexte or {}, "messages": []}
            self._ecrire(contenu)
        return contenu["discussions"][identifiant]

    def poser(self, identifiant, auteur, texte, contexte=None):
        texte = (texte or "").strip()
        if not texte:
            raise ValueError("La question est vide.")
        if len(texte) > TEXTE_MAX:
            raise ValueError(f"Au plus {TEXTE_MAX} caractères.")
        with self._verrou:
            contenu = self._lire()
            discussion = contenu["discussions"].get(identifiant)
            if discussion is None or discussion["auteur"] != auteur:
                raise KeyError(identifiant)
            if any(m["role"] == "ia" and m["statut"] in ("en_attente", "en_cours")
                   for m in discussion["messages"]):
                raise ValueError("Une réponse est déjà en cours de rédaction.")
            if contexte is not None:
                discussion["contexte"] = contexte
            if not discussion["messages"]:
                discussion["titre"] = texte[:70] + ("…" if len(texte) > 70 else "")
            maintenant = self.horloge()
            discussion["messages"].append({"id": f"M-{secrets.token_hex(5)}", "role": "utilisateur",
                                           "texte": texte, "horodatage": maintenant})
            reponse = {"id": f"M-{secrets.token_hex(5)}", "role": "ia", "texte": "",
                       "horodatage": maintenant, "statut": "en_attente", "sources": []}
            discussion["messages"].append(reponse)
            discussion["maj_le"] = maintenant
            self._ecrire(contenu)
        return discussion

    def interrompre(self, identifiant, auteur):
        with self._verrou:
            contenu = self._lire()
            discussion = contenu["discussions"].get(identifiant)
            if discussion is None or discussion["auteur"] != auteur:
                raise KeyError(identifiant)
            for message in discussion["messages"]:
                if message["role"] == "ia" and message["statut"] in ("en_attente", "en_cours"):
                    message.update(statut="interrompue", texte="Rédaction interrompue.")
            self._ecrire(contenu)
        return discussion

    def avis(self, identifiant, auteur, message_id, avis, motif=""):
        if avis not in ("utile", "inexacte"):
            raise ValueError("Avis : « utile » ou « inexacte ».")
        if avis == "inexacte" and not (motif or "").strip():
            raise ValueError("Dites ce qui est inexact : cela sert à corriger l'IA.")
        with self._verrou:
            contenu = self._lire()
            discussion = contenu["discussions"].get(identifiant)
            if discussion is None or discussion["auteur"] != auteur:
                raise KeyError(identifiant)
            message = next((m for m in discussion["messages"]
                            if m["id"] == message_id and m["role"] == "ia"), None)
            if message is None:
                raise KeyError(message_id)
            message["avis"] = {"avis": avis, "motif": (motif or "")[:500],
                               "le": self.horloge()}
            self._ecrire(contenu)
        return message

    # ---------- côté relais ----------
    def prendre(self):
        """La plus ancienne réponse en attente, passée « en_cours », avec son contexte."""
        with self._verrou:
            contenu = self._lire()
            change = self._expirer(contenu)
            attente = sorted(((m["horodatage"], d, m) for d in contenu["discussions"].values()
                              for m in d["messages"]
                              if m["role"] == "ia" and m["statut"] == "en_attente"),
                             key=lambda x: x[0])
            if not attente:
                if change:
                    self._ecrire(contenu)
                return None
            _, discussion, message = attente[0]
            message.update(statut="en_cours", pris_le=self.horloge())
            self._ecrire(contenu)
        rang = discussion["messages"].index(message)
        historique = [{"role": m["role"], "texte": m["texte"]}
                      for m in discussion["messages"][:rang] if m["texte"]]
        return {"discussion": discussion["id"], "message": message["id"],
                "contexte": discussion.get("contexte") or {}, "historique": historique}

    def rendre(self, message_id, texte, sources=(), statut="terminee", modele=None):
        if statut not in STATUTS_FINIS:
            raise ValueError("Statut inconnu.")
        with self._verrou:
            contenu = self._lire()
            for discussion in contenu["discussions"].values():
                for message in discussion["messages"]:
                    if message["id"] == message_id and message["role"] == "ia":
                        if message["statut"] != "en_cours":
                            return message          # interrompue entre-temps : on garde
                        message.update(texte=(texte or "")[:TEXTE_MAX * 3], statut=statut,
                                       sources=list(sources)[:20], modele=modele,
                                       horodatage=self.horloge())
                        discussion["maj_le"] = self.horloge()
                        self._ecrire(contenu)
                        return message
        raise KeyError(message_id)
