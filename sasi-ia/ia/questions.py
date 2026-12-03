"""L'IA questionne les équipes sur les cas ambigus (I-05).

Les retours du terrain ne viennent aujourd'hui que des alertes clôturées. Or
les cas les plus instructifs sont ceux où l'IA a hésité : une chauffe montée
jusqu'au niveau « information », retombée sans franchir le seuil d'alerte.
Était-ce un nettoyage à la vapeur, ou un début de défaut passé sous le radar ?

Les études relèvent que, sous la pression, les agents négligent les retours.
D'où trois règles :
  - un budget : au plus N questions par semaine glissante pour tout le site
    (3 par défaut, réglable dans sites/<site>.json : « questions_par_semaine ») ;
  - les cas les plus ambigus d'abord : pic du score le plus proche du seuil
    d'alerte, pondéré par la criticité de l'équipement ;
  - une réponse en un geste : « vraie anomalie », « normal », « je ne sais pas ».

La réponse devient un retour du terrain signé, que le prochain entraînement
exploite : une vraie anomalie sort de l'apprentissage (genre « manque »), un
fonctionnement normal confirmé y reste, « je ne sais pas » ne change rien.

Le registre est un fichier partagé entre le service d'IA, qui pose les
questions, et le serveur de l'application, qui recueille les réponses.
"""

import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from ia import retours

RACINE = Path(__file__).resolve().parents[1]
BUDGET_PAR_DEFAUT = 3
SEMAINE_S = 7 * 86400
EXPIRATION_S = 72 * 3600
AMBIGUITE_MINIMALE = 0.6        # pic / seuil de surveillance
DUREE_MINIMALE_S = 120          # une chauffe d'une minute ne vaut pas une question

REPONSES = {
    "anomalie": "Vraie anomalie",
    "normal": "Fonctionnement normal",
    "inconnu": "Je ne sais pas",
}


class RegistreQuestions:
    def __init__(self, site, dossier=None, horloge=time.time):
        self.site = site
        identifiant = site if isinstance(site, str) else site.identifiant
        self.identifiant = identifiant
        self.dossier = Path(dossier) if dossier else retours.RETOURS
        self.chemin = self.dossier / f"{identifiant.lower()}_questions.json"
        self.horloge = horloge
        self._verrou = threading.Lock()

    # ---------- fichier ----------
    def _lire(self):
        if not self.chemin.exists():
            return []
        try:
            return json.loads(self.chemin.read_text(encoding="utf-8")).get("questions", [])
        except (ValueError, OSError):
            return []

    def _ecrire(self, questions):
        self.dossier.mkdir(parents=True, exist_ok=True)
        provisoire = self.chemin.with_suffix(".tmp")
        provisoire.write_text(json.dumps({"site": self.identifiant, "questions": questions},
                                         ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(provisoire, self.chemin)

    def budget(self):
        if isinstance(self.site, str):
            return BUDGET_PAR_DEFAUT
        return int(self.site.donnees.get("questions_par_semaine", BUDGET_PAR_DEFAUT))

    # ---------- lecture ----------
    def toutes(self):
        maintenant = self.horloge()
        questions = self._lire()
        for q in questions:
            if q["statut"] == "ouverte" and maintenant - q["posee_le"] > EXPIRATION_S:
                q["statut"] = "expiree"
        return questions

    def ouvertes(self):
        return [q for q in self.toutes() if q["statut"] == "ouverte"]

    def posees_cette_semaine(self):
        limite = self.horloge() - SEMAINE_S
        return [q for q in self._lire() if q["posee_le"] >= limite]

    # ---------- poser ----------
    def proposer(self, candidat):
        """Pose la question si le budget et l'ambiguïté le permettent.

        candidat : {equipement, nom, debut, fin, pic, seuil, ecart_max, criticite}
        Renvoie la question posée, ou None.
        """
        ambiguite = candidat["pic"] / candidat["seuil"] if candidat["seuil"] else 0.0
        if ambiguite < AMBIGUITE_MINIMALE or ambiguite >= 1.0:
            return None
        if candidat["fin"] - candidat["debut"] < DUREE_MINIMALE_S:
            return None
        with self._verrou:
            questions = self._lire()
            limite = self.horloge() - SEMAINE_S
            posees = [q for q in questions if q["posee_le"] >= limite]
            if len(posees) >= self.budget():
                # budget épuisé : on ne remplace une question ouverte que par plus ambigu
                ouvertes = [q for q in posees if q["statut"] == "ouverte"]
                moins_utile = min(ouvertes, key=lambda q: q["priorite"], default=None)
                priorite = round(ambiguite * candidat.get("criticite", 1), 3)
                if moins_utile is None or moins_utile["priorite"] >= priorite:
                    return None
                moins_utile["statut"] = "remplacee"
            if any(q["equipement"] == candidat["equipement"] and q["statut"] == "ouverte"
                   for q in questions):
                return None
            heure = datetime.fromtimestamp(candidat["debut"], tz=timezone.utc)
            duree_min = round((candidat["fin"] - candidat["debut"]) / 60)
            question = {
                "id": f"Q-{len(questions) + 1:04d}",
                "equipement": candidat["equipement"],
                "debut": candidat["debut"], "fin": candidat["fin"],
                "texte": (f"{candidat['nom']} a chauffé de {candidat['ecart_max']:+.1f} °C "
                          f"le {heure:%d/%m} vers {heure:%H:%M} (UTC) pendant {duree_min} min, "
                          "sans atteindre le seuil d'alerte. Était-ce normal (nettoyage, "
                          "changement de production) ou un vrai défaut ?"),
                "ambiguite": round(ambiguite, 3),
                "priorite": round(ambiguite * candidat.get("criticite", 1), 3),
                "posee_le": self.horloge(), "statut": "ouverte",
                "reponse": None, "par": None, "repondu_le": None,
            }
            questions.append(question)
            self._ecrire(questions)
            return question

    # ---------- répondre ----------
    def repondre(self, identifiant, reponse, par, registre_retours=None):
        """Enregistre la réponse et la transforme en retour du terrain."""
        if reponse not in REPONSES:
            raise ValueError(f"Réponse inconnue : {reponse}")
        with self._verrou:
            questions = self._lire()
            question = next((q for q in questions if q["id"] == identifiant), None)
            if question is None:
                raise KeyError(identifiant)
            if question["statut"] != "ouverte":
                raise ValueError("Cette question n'attend plus de réponse.")
            question.update(statut="repondue", reponse=reponse, par=par,
                            repondu_le=self.horloge())
            self._ecrire(questions)
        registre = registre_retours or retours.Registre(self.identifiant, dossier=self.dossier)
        motif = f"Réponse à {identifiant} : {REPONSES[reponse]}"
        genre = {"anomalie": retours.MANQUE, "normal": retours.NORMAL,
                 "inconnu": retours.INCERTAIN}[reponse]
        fiche = registre.ajouter(genre, question["equipement"], question["debut"],
                                 question["fin"], motif, par)
        return question, fiche


class SuiviAmbiguite:
    """Repère, pour un équipement, les chauffes montées à « information » puis
    retombées sans alerte. Alimenté par chaque état du détecteur."""

    def __init__(self, equipement):
        self.equipement = equipement
        self.en_cours = None

    def suivre(self, etat, seuil_surveillance):
        niveau = etat["niveau"]
        if niveau == "information":
            if self.en_cours is None:
                self.en_cours = {"debut": etat["secondes"], "pic": 0.0, "ecart_max": 0.0}
            self.en_cours["pic"] = max(self.en_cours["pic"], etat["score"])
            self.en_cours["ecart_max"] = max(self.en_cours["ecart_max"], etat["ecart"])
            self.en_cours["fin"] = etat["secondes"]
            return None
        if niveau != "normal":
            self.en_cours = None            # devenue une alerte : la clôture jugera
            return None
        fini, self.en_cours = self.en_cours, None
        if fini is None:
            return None
        return {"equipement": self.equipement, "debut": fini["debut"], "fin": fini["fin"],
                "pic": fini["pic"], "seuil": seuil_surveillance,
                "ecart_max": fini["ecart_max"]}
