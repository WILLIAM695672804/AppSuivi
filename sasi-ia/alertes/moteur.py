"""Moteur d'alertes : vie d'une alerte, escalade, notifications.

Règles du cahier des charges technique, chapitre 7 :
  - une seule alerte ouverte par équipement ; si le niveau monte, l'alerte monte ;
  - chaque changement est enregistré (qui, quoi, quand) ;
  - escalade si personne n'acquitte dans le délai ;
  - clôture impossible sans compte rendu ;
  - un équipement en maintenance n'alerte pas, sauf seuil fixe d'urgence.

Gestion des alarmes selon ISA-18.2 / IEC 62682 / EEMUA 191 (A-02, A-12) :
  - trois états de suspension, chacun borné dans le temps, levé seul à
    l'échéance et attribué à un compte : maintenance (hors service), mise en
    sommeil (alerte connue, en attente de traitement), permis de feu (travaux
    par points chauds : la chaleur est voulue) ;
  - pendant une suspension, seule une urgence sur seuil fixe passe : c'est la
    protection de dernier recours, elle ne se désactive jamais ;
  - inondation : plus de 10 alertes nouvelles en 10 minutes. Les SMS
    individuels cèdent la place à un message groupé (sauf urgence), jusqu'à
    revenir sous 5 alertes en 10 minutes.

Ce fichier n'utilise que Python.
"""

from collections import deque
from itertools import count

ETATS = ("ouverte", "acquittee", "assignee", "cloturee")

NIVEAUX_NOTIFIES = ("surveillance", "inspection", "urgence")
NIVEAUX_SMS = ("inspection", "urgence")

DELAI_ESCALADE_S = 600          # 10 minutes sans acquittement
DELAI_ESCALADE_FINALE_S = 1200  # 20 minutes : responsable sécurité
DELAI_ANTI_RAFALE_S = 900       # au plus un SMS par équipement toutes les 15 minutes

# Suspensions : durée par défaut et plafond, en secondes. La durée maximale de
# mise en sommeil (4 h) suit une recommandation attribuée à EEMUA 191, non
# vérifiée dans le texte : elle reste réglable.
SUSPENSIONS = {
    "sommeil": {"defaut_s": 4 * 3600, "plafond_s": 12 * 3600},
    "permis_feu": {"defaut_s": 4 * 3600, "plafond_s": 12 * 3600},
    "maintenance": {"defaut_s": 24 * 3600, "plafond_s": 7 * 24 * 3600},
}

# Inondation (EEMUA 191) : début au-delà de 10 alertes en 10 minutes, fin sous 5.
FENETRE_INONDATION_S = 600
SEUIL_DEBUT_INONDATION = 10
SEUIL_FIN_INONDATION = 5


class Alerte:
    def __init__(self, identifiant, equipement, niveau, secondes, explication=None):
        self.identifiant = identifiant
        self.equipement = equipement
        self.niveau = niveau
        self.etat = "ouverte"
        self.debut = secondes
        self.fin = None
        self.assignee_a = None
        self.compte_rendu = None
        self.justifiee = None
        self.cause_constatee = None
        self.explication = explication or {}
        self.escalades = 0
        self.inondation = None            # numéro de l'inondation en cours à la création
        self.evenements = [{"secondes": secondes, "type": "creation",
                            "niveau": niveau, "par": "systeme"}]

    def journaliser(self, secondes, type_evenement, par="systeme", **details):
        self.evenements.append({"secondes": secondes, "type": type_evenement,
                                "par": par, **details})

    def resume(self):
        return {"id": self.identifiant, "equipement": self.equipement,
                "niveau": self.niveau, "etat": self.etat, "debut": self.debut,
                "fin": self.fin, "assignee_a": self.assignee_a,
                "justifiee": self.justifiee,
                "compte_rendu": self.compte_rendu,
                "cause_constatee": self.cause_constatee,
                "raison": self.explication.get("raison"),
                "action": self.explication.get("action"),
                "facteurs": self.explication.get("facteurs", []),
                # chiffres du jugement, affichés sur la fiche d'alerte
                "t_mesuree": self.explication.get("t_mesuree"),
                "t_attendue": self.explication.get("t_attendue"),
                "score": self.explication.get("score"),
                # prévision : probabilité d'atteindre le seuil dangereux
                "risque": self.explication.get("risque"),
                "risque_horizon_min": self.explication.get("risque_horizon_min"),
                "risque_minutes_avant_seuil": self.explication.get("risque_minutes_avant_seuil"),
                "risque_seuil": self.explication.get("risque_seuil"),
                "risque_raison": self.explication.get("risque_raison"),
                "cause": self.explication.get("cause"),
                "cause_probabilite": self.explication.get("cause_probabilite"),
                "causes": self.explication.get("causes"),
                "action_cause": self.explication.get("action_cause"),
                "mesure_fiable": self.explication.get("mesure_fiable", True),
                "fiabilite": self.explication.get("fiabilite"),
                "neta": self.explication.get("neta"),
                "inondation": self.inondation,
                # vie de l'alerte : ouverture, montées de niveau, prise en charge…
                "evenements": list(self.evenements)}


class MoteurAlertes:
    """Tient la liste des alertes en cours et décide des notifications."""

    def __init__(self, delai_escalade_s=DELAI_ESCALADE_S,
                 delai_escalade_finale_s=DELAI_ESCALADE_FINALE_S,
                 premier_numero=1):
        self.delai_escalade_s = delai_escalade_s
        self.delai_escalade_finale_s = delai_escalade_finale_s
        # La numérotation reprend là où la base s'est arrêtée. Sans cela, un
        # redémarrage rouvrirait « A-0001 » et écraserait l'alerte de la veille
        # qui porte déjà ce numéro.
        self.numero = count(premier_numero)
        self.ouvertes = {}        # equipement -> Alerte
        self.historique = []
        self.suspensions = {}     # equipement -> fiche de suspension active
        self.journal_suspensions = []   # toutes les suspensions, levées comprises
        self.numero_suspension = count(1)
        self.dernier_sms = {}     # equipement -> secondes
        self.creations = deque()  # secondes des créations récentes (inondation)
        self.inondation = None    # {numero, debut, fin, alertes} en cours
        self.inondations = []     # inondations terminées
        self.numero_inondation = count(1)
        self.supprimees = []      # alertes retenues pendant une suspension

    def reinitialiser_alertes(self, premier_numero=1):
        """Remise à zéro des essais : alertes et inondations effacées, numérotation
        reprise à A-0001. Les suspensions en cours (permis de feu, maintenance) restent."""
        self.numero = count(premier_numero)
        self.ouvertes = {}
        self.historique = []
        self.dernier_sms = {}
        self.creations = deque()
        self.inondation = None
        self.inondations = []
        self.numero_inondation = count(1)
        self.supprimees = []

    # ---------- cycle de vie ----------
    def signaler(self, equipement, niveau, secondes, explication=None,
                 seuil_fixe_depasse=False):
        """Appelé par l'IA à chaque changement de niveau. Renvoie les notifications à envoyer."""
        if niveau == "normal":
            return []
        self._lever_echues(secondes)
        suspension = self.suspensions.get(equipement)
        if suspension is not None and not (niveau == "urgence" and seuil_fixe_depasse):
            self.supprimees.append({"equipement": equipement, "niveau": niveau,
                                    "secondes": secondes, "suspension": suspension["id"],
                                    "type": suspension["type"]})
            return []

        alerte = self.ouvertes.get(equipement)
        if alerte is None:
            alerte = Alerte(f"A-{next(self.numero):04d}", equipement, niveau,
                            secondes, explication)
            if suspension is not None:
                alerte.journaliser(secondes, "passe_outre_suspension",
                                   suspension=suspension["id"], motif="seuil fixe d'urgence")
            self.ouvertes[equipement] = alerte
            self.historique.append(alerte)
            debut_inondation = self._compter_creation(alerte, secondes)
            envois = self._notifications(alerte, secondes, "creation")
            return debut_inondation + envois

        if _rang(niveau) > _rang(alerte.niveau):
            alerte.niveau = niveau
            if explication:
                alerte.explication = explication
            alerte.journaliser(secondes, "montee_de_niveau", niveau=niveau)
            return self._notifications(alerte, secondes, "montee_de_niveau")
        return []

    def acquitter(self, equipement, secondes, par):
        alerte = self.ouvertes.get(equipement)
        if alerte is None or alerte.etat != "ouverte":
            return None
        alerte.etat = "acquittee"
        alerte.journaliser(secondes, "acquittement", par=par)
        return alerte

    def assigner(self, equipement, secondes, par, a_qui):
        alerte = self.ouvertes.get(equipement)
        if alerte is None or alerte.etat == "cloturee":
            return None
        alerte.etat = "assignee"
        alerte.assignee_a = a_qui
        alerte.journaliser(secondes, "assignation", par=par, a_qui=a_qui)
        return alerte

    def cloturer(self, equipement, secondes, par, compte_rendu, justifiee,
                 cause_constatee=None):
        """Clôture impossible sans compte rendu ni réponse à « alerte justifiée »."""
        alerte = self.ouvertes.get(equipement)
        if alerte is None:
            return None
        if not compte_rendu or justifiee is None:
            raise ValueError("Une clôture exige un compte rendu et la réponse "
                             "« alerte justifiée : oui ou non ».")
        alerte.etat = "cloturee"
        alerte.fin = secondes
        alerte.compte_rendu = compte_rendu
        alerte.justifiee = bool(justifiee)
        alerte.cause_constatee = cause_constatee
        alerte.journaliser(secondes, "cloture", par=par, justifiee=bool(justifiee),
                           cause_constatee=cause_constatee)
        del self.ouvertes[equipement]
        return alerte

    # ---------- suspensions : maintenance, sommeil, permis de feu ----------
    @property
    def en_maintenance(self):
        """Compatibilité : équipements dont la suspension est une maintenance."""
        return {e for e, s in self.suspensions.items() if s["type"] == "maintenance"}

    def suspendre(self, equipements, type_suspension, secondes, par, motif,
                  duree_s=None, reference=None):
        """Suspend un ou plusieurs équipements. Renvoie la fiche de suspension.

        Durée bornée par le plafond du type ; motif et auteur obligatoires.
        Une suspension remplace la précédente sur le même équipement.
        """
        if type_suspension not in SUSPENSIONS:
            raise ValueError(f"Suspension inconnue : {type_suspension}")
        if not motif or not str(motif).strip():
            raise ValueError("Une suspension exige un motif.")
        if not par:
            raise ValueError("Une suspension exige un auteur.")
        equipements = [equipements] if isinstance(equipements, str) else list(equipements)
        if not equipements:
            raise ValueError("Aucun équipement désigné.")
        regle = SUSPENSIONS[type_suspension]
        duree_s = regle["defaut_s"] if duree_s is None else float(duree_s)
        if duree_s <= 0:
            raise ValueError("La durée doit être positive.")
        duree_s = min(duree_s, regle["plafond_s"])
        prefixe = {"sommeil": "S", "permis_feu": "P", "maintenance": "M"}[type_suspension]
        fiche = {"id": reference or f"{prefixe}-{next(self.numero_suspension):04d}",
                 "type": type_suspension, "equipements": equipements,
                 "motif": str(motif).strip(), "par": par, "debut": secondes,
                 "fin_prevue": secondes + duree_s, "fin": None, "levee_par": None}
        for equipement in equipements:
            ancienne = self.suspensions.get(equipement)
            if ancienne is not None:
                self._terminer(ancienne, equipement, secondes, par, "remplacee")
            self.suspensions[equipement] = fiche
            alerte = self.ouvertes.get(equipement)
            if alerte is not None:
                alerte.journaliser(secondes, type_suspension, par=par, motif=fiche["motif"],
                                   jusqua=fiche["fin_prevue"])
        self.journal_suspensions.append(fiche)
        return fiche

    def lever(self, equipement_ou_reference, secondes, par):
        """Lève une suspension, par équipement ou par numéro. Renvoie les équipements levés."""
        leves = []
        for equipement, fiche in list(self.suspensions.items()):
            if equipement_ou_reference in (equipement, fiche["id"]):
                self._terminer(fiche, equipement, secondes, par, "levee")
                leves.append(equipement)
        return leves

    def _terminer(self, fiche, equipement, secondes, par, motif):
        if self.suspensions.get(equipement) is fiche:
            del self.suspensions[equipement]
        if not any(s is fiche for s in self.suspensions.values()):
            fiche["fin"] = secondes
            fiche["levee_par"] = par
            fiche["fin_motif"] = motif

    def _lever_echues(self, secondes):
        """Levée automatique à l'échéance : une suspension oubliée ne dure pas."""
        echues = [e for e, s in self.suspensions.items() if secondes >= s["fin_prevue"]]
        for equipement in echues:
            self._terminer(self.suspensions[equipement], equipement, secondes,
                           "systeme", "echeance")
        return echues

    def suspension(self, equipement, secondes=None):
        if secondes is not None:
            self._lever_echues(secondes)
        return self.suspensions.get(equipement)

    def suspensions_actives(self, secondes=None):
        if secondes is not None:
            self._lever_echues(secondes)
        vues, resultat = set(), []
        for fiche in self.suspensions.values():
            if id(fiche) not in vues:
                vues.add(id(fiche))
                resultat.append(dict(fiche, equipements=[
                    e for e, s in self.suspensions.items() if s is fiche]))
        return resultat

    def mettre_en_maintenance(self, equipement, en_maintenance=True, secondes=None,
                              par="systeme", motif="Maintenance", duree_s=None):
        """Compatibilité avec l'ancienne commande « maintenance » (oui / non)."""
        import time as _temps
        secondes = _temps.time() if secondes is None else secondes
        if en_maintenance:
            return self.suspendre(equipement, "maintenance", secondes, par, motif, duree_s)
        actuelle = self.suspensions.get(equipement)
        if actuelle is not None and actuelle["type"] == "maintenance":
            self.lever(equipement, secondes, par)
        return None

    # ---------- inondation ----------
    def _compter_creation(self, alerte, secondes):
        """Compte les créations ; renvoie la notification groupée au début d'une inondation."""
        self.creations.append(secondes)
        while self.creations and secondes - self.creations[0] > FENETRE_INONDATION_S:
            self.creations.popleft()
        envois = []
        if self.inondation is None and len(self.creations) > SEUIL_DEBUT_INONDATION:
            self.inondation = {"numero": next(self.numero_inondation),
                               "debut": self.creations[0], "fin": None, "alertes": []}
            envois.append({"alerte": None, "canal": "sms", "destinataire": "abonnes_zone",
                           "secondes": secondes, "motif": "inondation",
                           "inondation": self.inondation["numero"]})
        if self.inondation is not None:
            self.inondation["alertes"].append(alerte.identifiant)
            alerte.inondation = self.inondation["numero"]
        return envois

    def _fin_d_inondation(self, secondes):
        if self.inondation is None:
            return None
        while self.creations and secondes - self.creations[0] > FENETRE_INONDATION_S:
            self.creations.popleft()
        if len(self.creations) < SEUIL_FIN_INONDATION:
            self.inondation["fin"] = secondes
            self.inondations.append(self.inondation)
            terminee, self.inondation = self.inondation, None
            return terminee
        return None

    # ---------- escalade ----------
    def controler(self, secondes):
        """À appeler régulièrement : échéances, fin d'inondation, escalades."""
        self._lever_echues(secondes)
        self._fin_d_inondation(secondes)
        notifications = []
        for alerte in list(self.ouvertes.values()):
            if alerte.etat != "ouverte" or alerte.niveau not in NIVEAUX_SMS:
                continue
            attente = secondes - alerte.debut
            if alerte.escalades == 0 and attente >= self.delai_escalade_s:
                alerte.escalades = 1
                alerte.journaliser(secondes, "escalade", destinataire="personne_suivante")
                notifications.append({"alerte": alerte.identifiant, "canal": "sms",
                                      "destinataire": "personne_suivante",
                                      "secondes": secondes, "motif": "escalade"})
            elif alerte.escalades == 1 and attente >= self.delai_escalade_finale_s:
                alerte.escalades = 2
                alerte.journaliser(secondes, "escalade", destinataire="responsable_securite")
                notifications.append({"alerte": alerte.identifiant, "canal": "sms",
                                      "destinataire": "responsable_securite",
                                      "secondes": secondes, "motif": "escalade_finale"})
        return notifications

    # ---------- notifications ----------
    def _notifications(self, alerte, secondes, motif):
        envois = []
        if alerte.niveau in NIVEAUX_NOTIFIES:
            envois.append({"alerte": alerte.identifiant, "canal": "notification",
                           "destinataire": "abonnes_zone", "secondes": secondes,
                           "motif": motif})
        en_inondation = alerte.inondation is not None and alerte.niveau != "urgence"
        if (alerte.niveau in NIVEAUX_SMS and not en_inondation
                and self._sms_autorise(alerte, secondes, motif)):
            self.dernier_sms[alerte.equipement] = secondes
            envois.append({"alerte": alerte.identifiant, "canal": "sms",
                           "destinataire": "abonnes_zone", "secondes": secondes,
                           "motif": motif})
        return envois

    def _sms_autorise(self, alerte, secondes, motif):
        """Anti-rafale : un SMS au plus toutes les 15 min, sauf changement de niveau."""
        if motif == "montee_de_niveau":
            return True
        dernier = self.dernier_sms.get(alerte.equipement)
        return dernier is None or secondes - dernier >= DELAI_ANTI_RAFALE_S

    # ---------- consultation ----------
    def alertes_ouvertes(self):
        return [a.resume() for a in self.ouvertes.values()]

    def toutes(self):
        return [a.resume() for a in self.historique]


def _rang(niveau):
    ordre = ("normal", "information", "surveillance", "inspection", "urgence")
    return ordre.index(niveau)
