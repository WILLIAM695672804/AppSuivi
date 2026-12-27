"""Copie locale de l'état, tenue par le serveur de l'application.

Le service des alertes est le seul à décider : il ouvre, escalade et clôture les
alertes. Le serveur de l'application en garde une copie pour répondre vite aux
écrans, et lui transmet les actions des équipes par le serveur de messages.

Ce fichier ne dépend ni de FastAPI, ni de paho, ni de la base : il peut donc
être vérifié seul (outils/verifier_chaine.py).
"""

import base64
import binascii
import json
import math
import time
from collections import defaultdict, deque

from alertes.moteur import MoteurAlertes

# Sans base de données, le serveur garde en mémoire les dernières heures de
# mesures : assez pour les courbes de l'interface, rien de durable.
POINTS_PAR_EQUIPEMENT = 4000

# Au-delà, une courbe ne gagne plus en lisibilité mais fige le navigateur :
# on n'en sert qu'un point sur n.
POINTS_SERVIS = 400

# Une image thermique au-delà de cette taille est refusée : le serveur de
# messages n'est pas fait pour transporter des fichiers lourds.
TAILLE_IMAGE_MAX = 2 * 1024 * 1024


def reduire(points, maximum):
    """Garde au plus « maximum » points, régulièrement espacés, dernier compris."""
    if maximum and len(points) > maximum:
        pas = len(points) / maximum
        reduits = [points[int(rang * pas)] for rang in range(maximum)]
        if reduits[-1] is not points[-1]:
            reduits[-1] = points[-1]
        return reduits
    return list(points)



def _valeurs_finies(objet):
    """NaN et infinis deviennent None : la réponse JSON de l'API resterait sinon invalide."""
    if isinstance(objet, float):
        return objet if math.isfinite(objet) else None
    if isinstance(objet, dict):
        return {cle: _valeurs_finies(valeur) for cle, valeur in objet.items()}
    if isinstance(objet, list):
        return [_valeurs_finies(valeur) for valeur in objet]
    return objet

class Registre:
    """État courant du site, alimenté par les messages reçus."""

    def __init__(self, site):
        self.site = site
        self.niveaux = {equipement: "normal" for equipement in site.liste()}
        self.alertes = {}                    # identifiant -> fiche
        self.techniques = []
        self.moteur_local = MoteurAlertes()  # secours quand le serveur de messages est absent
        self.connecte = False
        self.series = defaultdict(lambda: deque(maxlen=POINTS_PAR_EQUIPEMENT))
        self.images = {}                     # caméra -> dernière image reçue (A-03)
        # Appelé à l'ouverture et à la clôture d'une alerte : capture, rapport.
        self.sur_evenement = None
        self.suspensions = []                # copie de l'état du service des alertes
        self.journal_suspensions = []
        self.inondation = None
        # SFPP : dernière prédiction de risque par équipement, et 24 h d'historique
        self.risques = {}
        self.historique_risque = defaultdict(lambda: deque(maxlen=1440))

    def reinitialiser(self):
        """Remise à zéro des essais. Les suspensions, copie du service des alertes, restent."""
        self.niveaux = {equipement: "normal" for equipement in self.site.liste()}
        self.alertes = {}
        self.techniques = []
        self.moteur_local = MoteurAlertes()
        self.series = defaultdict(lambda: deque(maxlen=POINTS_PAR_EQUIPEMENT))
        self.images = {}
        self.inondation = None
        self.risques = {}
        self.historique_risque = defaultdict(lambda: deque(maxlen=1440))

    # ---------- réception ----------
    def appliquer(self, sujet, charge_utile):
        """Range un message reçu. Renvoie ce qu'il faut envoyer aux écrans, ou None."""
        try:
            fiche = charge_utile if isinstance(charge_utile, dict) else json.loads(charge_utile)
        except (ValueError, TypeError):
            return None

        if sujet.endswith("/image"):
            return self._ranger_image(sujet, fiche)

        if sujet.endswith("/risque"):
            fiche = _valeurs_finies(fiche)
            equipement = fiche.get("equipement")
            if equipement in self.site.equipements:
                self.risques[equipement] = fiche
                self.historique_risque[equipement].append(fiche)
                return {"type": "risque", "prediction": fiche}
            return None

        if sujet.endswith("/jugements"):
            equipement = fiche.get("equipement")
            if equipement:
                self.series[equipement].append(fiche)
            return None                  # trop fréquent pour être envoyé aux écrans

        if sujet.endswith("/niveaux"):
            self.niveaux.update(fiche.get("niveaux") or {})
            return {"type": "niveaux", "niveaux": dict(self.niveaux)}

        if sujet.endswith("/suspensions"):
            self.suspensions = fiche.get("actives") or []
            self.journal_suspensions = fiche.get("journal") or self.journal_suspensions
            self.inondation = fiche.get("inondation")
            return {"type": "suspensions", "actives": self.suspensions,
                    "inondation": self.inondation}

        if sujet.endswith("/alertes_techniques"):
            self.techniques.insert(0, fiche)
            del self.techniques[20:]
            return {"type": "technique", "alerte": fiche}

        if sujet.endswith("/alertes"):
            if fiche.get("erreur"):
                return {"type": "erreur", "message": fiche["erreur"],
                        "equipement": fiche.get("equipement")}
            if fiche.get("id"):
                ancienne = self.alertes.get(fiche["id"])
                self.alertes[fiche["id"]] = fiche
                if ancienne is None:
                    self._prevenir("nouvelle", fiche)
                elif fiche.get("etat") == "cloturee" and ancienne.get("etat") != "cloturee":
                    self._prevenir("cloturee", fiche)
                return {"type": "alerte", "alerte": fiche}
        return None

    def _prevenir(self, evenement, fiche):
        if self.sur_evenement is None:
            return
        try:
            self.sur_evenement(evenement, fiche)
        except Exception as souci:            # une preuve ratée ne bloque jamais l'alerte
            print(f"Preuve non produite ({evenement}, {fiche.get('id')}) : {souci}", flush=True)

    def _ranger_image(self, sujet, fiche):
        """Dernière image de chaque caméra : {camera, horodatage, donnees (base64)}."""
        camera = fiche.get("camera") or sujet.split("/")[-2]
        try:
            octets = base64.b64decode(fiche.get("donnees") or "", validate=True)
        except (binascii.Error, ValueError):
            return None
        if not octets or len(octets) > TAILLE_IMAGE_MAX:
            return None
        self.images[camera] = {"camera": camera, "octets": octets,
                               "secondes": fiche.get("secondes") or time.time(),
                               "simulee": bool(fiche.get("simulee")),
                               "format": fiche.get("format", "png")}
        return None

    # ---------- lecture ----------
    def serie(self, equipement, heures=24, maximum=POINTS_SERVIS):
        """Mesures et températures attendues gardées en mémoire, les plus anciennes d'abord.

        La fenêtre part du dernier point reçu, et non de l'horloge de la machine :
        un lot rejoué garde ainsi ses courbes. Le nombre de points est plafonné,
        sans quoi le tracé de dix-sept courbes fige le navigateur.
        """
        points = self.series.get(equipement)
        if not points:
            return []
        fin = points[-1].get("secondes") or time.time()
        limite = fin - heures * 3600
        retenus = [point for point in points if (point.get("secondes") or 0) >= limite]
        return reduire(retenus, maximum)

    def suspensions_actives(self, maintenant=None):
        """Suspensions en cours, échéances dépassées retirées."""
        maintenant = time.time() if maintenant is None else maintenant
        if not self.connecte:
            self.suspensions = self.moteur_local.suspensions_actives(maintenant)
            self.journal_suspensions = self.moteur_local.journal_suspensions[-200:]
        return [s for s in self.suspensions if (s.get("fin_prevue") or 0) > maintenant]

    def liste_alertes(self):
        """Alertes connues, la plus récente d'abord."""
        connues = sorted(self.alertes.values(),
                         key=lambda a: a.get("debut") or 0, reverse=True)
        return connues or self.moteur_local.toutes()

    def alerte(self, identifiant):
        fiche = self.alertes.get(identifiant)
        if fiche:
            return fiche
        for alerte in self.moteur_local.historique:
            if alerte.identifiant == identifiant:
                return {**alerte.resume(), "evenements": alerte.evenements,
                        "explication": alerte.explication}
        return None

    # ---------- actions des équipes ----------
    def commande(self, action, equipement, **details):
        """Construit la fiche de commande envoyée au service des alertes."""
        return {"action": action, "equipement": equipement,
                "secondes": details.pop("secondes", time.time()), **details}

    def appliquer_localement(self, fiche):
        """Applique une commande sans serveur de messages (démonstration).

        Lève ValueError si la clôture est refusée, comme le moteur lui-même.
        """
        action = fiche.get("action")
        equipement = fiche.get("equipement")
        maintenant = fiche.get("secondes", time.time())
        par = fiche.get("par", "inconnu")
        moteur = self.moteur_local

        if action == "acquitter":
            alerte = moteur.acquitter(equipement, maintenant, par)
        elif action == "assigner":
            alerte = moteur.assigner(equipement, maintenant, par, fiche.get("a_qui"))
        elif action == "cloturer":
            alerte = moteur.cloturer(equipement, maintenant, par,
                                     fiche.get("constat"), fiche.get("justifiee"),
                                     fiche.get("cause_constatee"))
        elif action in ("maintenance", "sommeil", "permis_feu", "lever"):
            if action == "lever":
                moteur.lever(fiche.get("reference") or equipement, maintenant, par)
            elif action == "maintenance" and not fiche.get("en_maintenance", True):
                moteur.mettre_en_maintenance(equipement, False, maintenant, par)
            else:
                moteur.suspendre(fiche.get("equipements") or [equipement], action, maintenant,
                                 par, fiche.get("motif") or "Maintenance", fiche.get("duree_s"),
                                 fiche.get("reference"))
            self.suspensions = moteur.suspensions_actives(maintenant)
            self.inondation = moteur.inondation
            return None
        else:
            return None

        if alerte is not None:
            ancienne = self.alertes.get(alerte.identifiant)
            self.alertes[alerte.identifiant] = alerte.resume()
            if action == "cloturer" and (ancienne or {}).get("etat") != "cloturee":
                self._prevenir("cloturee", self.alertes[alerte.identifiant])
        return alerte
