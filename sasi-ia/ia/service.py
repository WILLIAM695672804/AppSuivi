"""Service de l'intelligence artificielle, en continu.

Il reçoit les mesures validées par le connecteur, calcule la température
attendue, applique les trois signaux et publie les changements de niveau.

    python -m ia.service

C'est la version « en service » de ce que fait lancer_site.py sur des fichiers.
"""

import json
import os
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path

from ia import boite_noire, causes, emissivite, explication
from ia import risque as module_risque
from ia import seuils as module_seuils
from ia.derive import SuiviDerive
from ia.questions import SuiviAmbiguite
from ia.detection import DetecteurEquipement
from ia.site import Site

RACINE = Path(__file__).resolve().parents[1]
MODELES = RACINE / "modeles"

SUJET_VALIDEES = "sasi/{site}/interne/mesures_validees"
SUJET_CONTEXTE = "sasi/{site}/contexte"
# L'application demande le rechargement après une mise en service : le jugement
# reprend avec le nouveau modèle sans interrompre la surveillance.
SUJET_MODELE = "sasi/{site}/modele"
SUJET_NIVEAUX = "sasi/{site}/interne/niveaux"
# Chaque mesure jugée, pour les courbes de l'interface quand la base est absente.
SUJET_JUGEMENTS = "sasi/{site}/interne/jugements"
# Dérive du modèle : une alerte technique, pas une alerte incendie (I-04).
SUJET_TECHNIQUE = "sasi/{site}/interne/alertes_techniques"

MINUTES_PLAFOND = 180
MINUTES_TRANSITOIRE = 45
# Fenêtre de « charge_moy_30min », la même qu'à l'entraînement (ia/chaine.py).
FENETRE_CHARGE_S = 30 * 60


class ServiceIA:
    """Tient l'état de chaque équipement et juge chaque mesure à son arrivée."""

    def __init__(self, site, modeles=None, calibrages=None, publier=None, depot=None,
                 seuils=None, registre_retours=None, registre_questions=None,
                 archiver=False):
        self.site = site
        self.modeles = modeles or {}
        self.calibrages = calibrages or {}
        self.seuils = seuils or {}
        self.publier = publier or (lambda sujet, message: None)
        self.depot = depot
        self.registre_retours = registre_retours
        self.registre_questions = registre_questions
        self.suivis_ambiguite = {}             # equipement -> SuiviAmbiguite (I-05)
        self.suivis_derive = {}                # equipement -> SuiviDerive
        # écart récent, une valeur par minute sur 12 h : la forme de la montée,
        # dont on tire la cause probable (I-02)
        self.ecarts_recents = defaultdict(deque)

        self.detecteurs = {}
        self.contexte = defaultdict(dict)      # equipement -> {etat, charge_pct, depuis}
        # equipement -> [(secondes, charge)] des 30 dernières minutes
        self.historique_charge = defaultdict(deque)
        self.ambiance = {}                     # zone -> température
        self.dernieres_mesures = {}            # equipement -> (secondes, t_max)
        # boîte noire : les dernières mesures jugées, et l'archive des décisions
        self.memoire = boite_noire.Memoire()
        self.archive = boite_noire.Archive(site) if archiver else None

    def reinitialiser(self):
        """Remise à zéro des essais : l'état de chaque équipement repart de rien,
        les modèles et les seuils restent."""
        self.__init__(self.site, self.modeles, self.calibrages, self.publier, self.depot,
                      self.seuils, registre_retours=self.registre_retours,
                      registre_questions=self.registre_questions,
                      archiver=self.archive is not None)

    def recharger_modeles(self):
        """Reprend les modèles sur le disque, sans perdre l'état des détecteurs.

        Les détecteurs gardent leur historique : une alerte en cours le reste,
        et seul le jugement des mesures suivantes change.
        """
        from ia.modeles_en_service import charger, charger_seuils
        self.modeles, self.calibrages = charger(self.site)
        self.seuils = charger_seuils(self.site)
        # nouveaux seuils pour les détecteurs à venir ; ceux en cours gardent leur alerte
        for equipement, detecteur in list(self.detecteurs.items()):
            if detecteur.niveau == "normal":
                del self.detecteurs[equipement]
        # le nouveau modèle a sa propre référence d'écarts : on repart de zéro
        self.suivis_derive = {}
        return len(self.modeles)

    # ---------- contexte ----------
    def majorer_contexte(self, fiche):
        horodatage = fiche.get("horodatage")
        secondes = _en_secondes(horodatage)
        for ligne in fiche.get("equipements", []):
            equipement = ligne["equipement"]
            ancien = self.contexte[equipement]
            if ancien.get("etat") != ligne.get("etat"):
                ancien["depuis"] = secondes
            ancien["etat"] = ligne.get("etat", "marche")
            ancien["charge_pct"] = ligne.get("charge_pct", 0.0)
            self._retenir_charge(equipement, secondes, ancien["charge_pct"])
        for ligne in fiche.get("ambiance", []):
            self.ambiance[int(ligne["zone"])] = ligne.get("t_ambiante")

    def _retenir_charge(self, equipement, secondes, charge):
        if secondes is None or charge is None:
            return
        points = self.historique_charge[equipement]
        if points and secondes < points[-1][0]:
            points.clear()          # horloge revenue en arrière : autre journée, autre rejeu
        points.append((secondes, float(charge)))
        # On garde le dernier point antérieur à la fenêtre : il donne la charge
        # en vigueur à son ouverture.
        while len(points) >= 2 and points[1][0] <= secondes - FENETRE_CHARGE_S:
            points.popleft()

    def _charge_moyenne(self, equipement, secondes):
        """Charge moyenne des 30 dernières minutes, pondérée par la durée.

        À l'entraînement, `rolling("30min")` moyenne la charge reportée sur
        chaque mesure (ia/chaine.py), soit une fonction en escalier échantillonnée
        toutes les 10 s : la moyenne pondérée par la durée en est l'équivalent.
        Faute d'historique, la fenêtre se réduit à ce qui est connu, comme au
        début d'un lot d'entraînement. Renvoie None sans aucun contexte reçu.
        """
        points = [p for p in self.historique_charge.get(equipement, ()) if p[0] <= secondes]
        if not points:
            return None
        debut = max(secondes - FENETRE_CHARGE_S, points[0][0])
        if secondes <= debut:
            return points[-1][1]
        total = 0.0
        for rang, (instant, charge) in enumerate(points):
            fin = points[rang + 1][0] if rang + 1 < len(points) else secondes
            duree = min(fin, secondes) - max(instant, debut)
            if duree > 0:
                total += charge * duree
        return total / (secondes - debut)

    def _entrees(self, equipement, secondes):
        """Reconstitue les entrées du modèle pour cet équipement, à cet instant."""
        contexte = self.contexte.get(equipement, {})
        etat_marche = 1 if contexte.get("etat", "marche") == "marche" else 0
        depuis = contexte.get("depuis", secondes)
        minutes = min((secondes - depuis) / 60.0, MINUTES_PLAFOND)
        charge = contexte.get("charge_pct", 0.0)
        moyenne = self._charge_moyenne(equipement, secondes)
        zone = self.site.zone(equipement)
        t_ambiante = self.ambiance.get(zone, 28.0)
        temps_montee = self.site.temps_montee_min(equipement)
        instant = datetime.fromtimestamp(secondes, tz=timezone.utc)
        basse, haute = self.site.plage(equipement)

        import math
        constante = max(temps_montee / 3.0, 1.0)
        fraction = 1 - math.exp(-minutes / constante)
        return {
            "charge_pct": charge,
            "etat_marche": etat_marche,
            "t_ambiante": t_ambiante,
            "minutes_depuis_demarrage": minutes if etat_marche else 0.0,
            "minutes_depuis_arret": 0.0 if etat_marche else minutes,
            # Moyenne réelle, et non la charge instantanée : juste après un arrêt,
            # le modèle a appris qu'une machine encore chaude venait de tourner.
            "charge_moy_30min": charge if moyenne is None else moyenne,
            "heure": instant.hour,
            "jour_semaine": instant.weekday(),
            "plage_basse": basse,
            "plage_haute": haute,
            "fraction_chauffe": fraction if etat_marche else 1.0,
            "fraction_refroidissement": 1.0 if etat_marche else fraction,
        }

    def _regime(self, entrees):
        minutes = (entrees["minutes_depuis_demarrage"] if entrees["etat_marche"]
                   else entrees["minutes_depuis_arret"])
        return "transitoire" if minutes < MINUTES_TRANSITOIRE else "etabli"

    def _detecteur(self, equipement):
        if equipement not in self.detecteurs:
            inspection, urgence = self.site.seuils_fixes(equipement)
            self.detecteurs[equipement] = DetecteurEquipement(
                equipement, criticite=self.site.criticite(equipement),
                seuil_fixe_inspection=inspection, seuil_fixe_urgence=urgence,
                temps_montee_min=self.site.temps_montee_min(equipement),
                facteur_seuils=module_seuils.facteur_de(self.seuils, self.site.zone(equipement)),
                neta=self.site.norme_neta(equipement))
        return self.detecteurs[equipement]

    # ---------- traitement d'une mesure ----------
    def traiter(self, mesure):
        """Juge une mesure. Renvoie l'état, et publie tout changement de niveau."""
        equipement = mesure["equipement"]
        if equipement not in self.site.equipements:
            return None
        secondes = mesure.get("secondes") or _en_secondes(mesure.get("horodatage"))
        entrees = self._entrees(equipement, secondes)

        famille = self.site.famille(equipement)
        modele = self.modeles.get(famille)
        if modele is None:
            return None            # pas encore de modèle pour cette famille
        t_attendue = float(modele.predire(entrees))

        detecteur = self._detecteur(equipement)
        reglage = self.calibrages.get(equipement, {}).get(self._regime(entrees))
        if reglage:
            detecteur.biais = reglage["biais"]
            detecteur.dispersion = max(reglage["dispersion"], 0.2)

        # Surface réfléchissante : correction d'émissivité, puis fiabilité (I-06).
        t_mesuree, qualite = emissivite.corriger_mesure(
            self.site.fiche(equipement), mesure["t_max"], entrees["t_ambiante"])
        mediane = self._mediane_jumeaux(equipement, secondes)
        mediane_ecarts = self._mediane_jumeaux(equipement, secondes, indice=2)
        etat = detecteur.traiter(secondes, t_mesuree, t_attendue, mediane,
                                 # charge inconnue : la règle des 40 % ne s'applique pas
                                 charge_pct=self.contexte.get(equipement, {}).get("charge_pct"),
                                 mesure_fiable=qualite["fiable"],
                                 mediane_ecarts_jumeaux=mediane_ecarts)
        self.dernieres_mesures[equipement] = (secondes, t_mesuree, t_mesuree - t_attendue)
        self._suivre_derive(equipement, secondes, t_mesuree - t_attendue, etat)
        self._retenir_ecart(equipement, secondes, t_mesuree - t_attendue - detecteur.biais)
        self._questionner(equipement, etat, detecteur)
        self.memoire.noter(equipement, etat)

        if self.depot:
            try:
                self.depot.enregistrer_prediction(mesure.get("horodatage"), equipement, etat)
            except Exception as souci:      # juger passe avant conserver
                print(f"Base : prédiction non enregistrée ({souci})", flush=True)

        self.publier(SUJET_JUGEMENTS.format(site=self.site.identifiant), json.dumps({
            "equipement": equipement, "horodatage": mesure.get("horodatage"),
            "secondes": secondes, "t_max": etat["t_mesuree"], "t_attendue": etat["t_attendue"],
            "score": etat["score"], "niveau": etat["niveau"],
            "risque": etat["risque_pourcentage"]}))

        if etat["changement"]:
            message = {"equipement": equipement, "niveau": etat["niveau"],
                       "horodatage": mesure.get("horodatage"), "secondes": secondes,
                       "t_mesuree": etat["t_mesuree"], "t_attendue": etat["t_attendue"],
                       "score": etat["score"],
                       "seuil_fixe": etat["niveau_seuil_fixe"],
                       "neta": etat["neta"],
                       "mesure_fiable": qualite["fiable"],
                       "fiabilite": qualite["motif"],
                       # la prévision : où cela va, et pourquoi on le pense
                       "risque": etat["risque_pourcentage"],
                       "risque_horizon_min": etat["risque_horizon_min"],
                       "risque_minutes_avant_seuil": etat["risque_minutes_avant_seuil"],
                       "risque_seuil": etat["risque_seuil"],
                       "risque_raison": module_risque.expliquer(
                           etat["risque_detail"], self.site.nom_equipement(equipement))}
            # Les facteurs ne sont calculés qu'ici : une fois par changement de
            # niveau, et non à chaque mesure — le coût resterait sinon inutile.
            contributions = None
            if hasattr(modele, "contributions"):
                try:
                    contributions = modele.contributions(entrees)
                except Exception:          # un modèle de repli n'explique pas
                    contributions = None
            message.update(explication.expliquer(
                etat, self.site.nom_equipement(equipement), famille,
                contexte=entrees, duree_s=secondes - (etat["debut_alerte"] or secondes),
                # l'ordre doit être celui du modèle, pas celui du dictionnaire
                contributions=contributions, entrees=getattr(modele, "entrees", None),
                action_specifique=self.site.action_specifique(equipement)))
            if etat["niveau"] != "normal":
                message.update(self._cause_probable(equipement))
            self.publier(SUJET_NIVEAUX.format(site=self.site.identifiant),
                         json.dumps(message))
            self._tracer(equipement, etat, entrees, modele, contributions, detecteur, qualite,
                         message)
        return etat

    def _tracer(self, equipement, etat, entrees, modele, contributions, detecteur, qualite,
                message):
        """Boîte noire : la décision telle qu'elle vient d'être prise, avec son calcul.

        Jamais bloquant : une trace manquée ne doit pas empêcher d'alerter.
        """
        if self.archive is None:
            return None
        try:
            trace = boite_noire.trace_temperature(
                self.site, equipement, etat, entrees, getattr(modele, "entrees", None),
                contributions, detecteur, self._regime(entrees), qualite, message,
                self.memoire.liste(equipement))
            trace = self.archive.ajouter(trace)
            self.publier(boite_noire.SUJET_TRACES.format(site=self.site.identifiant),
                         json.dumps({c: trace[c] for c in (
                             "id", "moteur", "equipement", "secondes", "niveau",
                             "niveau_precedent", "empreinte")}))
            return trace
        except Exception as souci:
            print(f"Boîte noire : {souci}", flush=True)
            return None

    def _questionner(self, equipement, etat, detecteur):
        """Chauffe retombée sans alerte : peut-être une question pour l'équipe (I-05)."""
        if self.registre_questions is None:
            return None
        suivi = self.suivis_ambiguite.setdefault(equipement, SuiviAmbiguite(equipement))
        candidat = suivi.suivre(etat, detecteur.seuils_entree["surveillance"])
        if candidat is None:
            return None
        candidat.update(nom=self.site.nom_equipement(equipement),
                        criticite=self.site.criticite(equipement))
        try:
            return self.registre_questions.proposer(candidat)
        except OSError as souci:
            print(f"Question non posée : {souci}", flush=True)
            return None

    def _retenir_ecart(self, equipement, secondes, ecart):
        file = self.ecarts_recents[equipement]
        if not file or secondes - file[-1][0] >= 60:
            file.append((secondes, ecart))
        while file and secondes - file[0][0] > causes.FENETRE_MAX_S:
            file.popleft()

    def _cause_probable(self, equipement):
        """Cause probable, tirée de la forme de la montée (I-02)."""
        file = self.ecarts_recents.get(equipement)
        if not file:
            return {}
        try:
            resultat = causes.classer([t for t, _ in file], [e for _, e in file],
                                      self.site.fiche(equipement),
                                      self.site.temps_montee_min(equipement))
        except (ValueError, ZeroDivisionError, OverflowError):
            return {}
        if not resultat:
            return {}
        return {"cause": resultat["libelle"], "cause_type": resultat["type"],
                "cause_probabilite": resultat["probabilite"],
                "causes": resultat["causes"][:3], "action_cause": resultat["action"]}

    def _suivre_derive(self, equipement, secondes, residu, etat):
        """Dérive lente du modèle (I-04). Seules les périodes calmes l'alimentent :
        une panne en cours n'est pas une dérive, c'est une alerte."""
        if etat["niveau"] != "normal":
            return None
        suivi = self.suivis_derive.setdefault(equipement, SuiviDerive(equipement))
        derive = suivi.ajouter(secondes, residu)
        if not derive:
            return None
        nom = self.site.nom_equipement(equipement)
        message = (f"Modèle à revoir pour {nom} : l'écart entre mesure et prédiction "
                   f"augmente lentement (+{derive['ecart_moyen']} °C, test "
                   f"{derive['test'].replace('_', '-')}). Encrassement, capteur déréglé ou "
                   "changement de régime : faire vérifier avant tout réentraînement.")
        self.publier(SUJET_TECHNIQUE.format(site=self.site.identifiant), json.dumps({
            "type": "derive_modele", "equipement": equipement, "camera": None,
            "horodatage": datetime.fromtimestamp(secondes, tz=timezone.utc).isoformat(),
            "message": message, "derive": derive}))
        if self.registre_retours is not None:
            try:
                self.registre_retours.ajouter_derive(
                    equipement, derive["debut"], derive["detectee"], message)
            except (ValueError, OSError) as souci:
                print(f"Dérive non consignée : {souci}", flush=True)
        return derive

    def _mediane_jumeaux(self, equipement, secondes, indice=1):
        """Médiane chez les équipements identiques, si elle est récente.

        indice 1 : température mesurée ; indice 2 : écart à la température attendue.
        """
        jumeaux = self.site.jumeaux(equipement)
        valeurs = [self.dernieres_mesures[j][indice] for j in jumeaux
                   if j in self.dernieres_mesures
                   and secondes - self.dernieres_mesures[j][0] <= 60]
        if len(valeurs) < 2:
            return None
        valeurs.sort()
        milieu = len(valeurs) // 2
        return (valeurs[milieu] if len(valeurs) % 2
                else (valeurs[milieu - 1] + valeurs[milieu]) / 2.0)


def _en_secondes(horodatage):
    if horodatage is None:
        return time.time()
    if isinstance(horodatage, (int, float)):
        return float(horodatage)
    return datetime.fromisoformat(str(horodatage).replace("Z", "+00:00")).timestamp()


# ---------------------------------------------------------------- exécution
def principal():
    import messagerie
    from ia import retours
    from ia.modeles_en_service import charger, charger_seuils

    site = Site.charger(os.environ.get("SASI_SITE", "brasserie"))
    modeles, calibrages = charger(site)
    seuils = charger_seuils(site)

    depot = None
    if os.environ.get("SASI_BASE"):
        from connecteur.depot import Depot
        depot = Depot(os.environ["SASI_BASE"])

    client = messagerie.client("sasi-ia")
    from ia.questions import RegistreQuestions
    service = ServiceIA(site, modeles, calibrages, depot=depot, seuils=seuils,
                        registre_retours=retours.Registre(site),
                        registre_questions=RegistreQuestions(site), archiver=True,
                        publier=lambda sujet, message: client.publish(sujet, message, qos=1))

    def a_la_connexion(client, donnees, drapeaux, code, proprietes=None):
        client.subscribe(SUJET_VALIDEES.format(site=site.identifiant), qos=1)
        client.subscribe(SUJET_CONTEXTE.format(site=site.identifiant), qos=1)
        client.subscribe(SUJET_MODELE.format(site=site.identifiant), qos=1)
        client.subscribe(f"sasi/{site.identifiant}/interne/reinitialiser", qos=1)
        print(f"Service IA prêt — site {site.identifiant}, "
              f"{len(service.modeles)} modèle(s) chargé(s)")

    def a_la_reception(client, donnees, message):
        fiche = json.loads(message.payload)
        if message.topic.endswith("/contexte"):
            service.majorer_contexte(fiche)
        elif message.topic.endswith("/interne/reinitialiser"):
            service.reinitialiser()
            client.publish(f"sasi/{site.identifiant}/interne/reinitialise",
                           json.dumps({"service": "ia", "id": fiche.get("id")}), qos=1)
            print("Remise à zéro des essais : état des équipements effacé", flush=True)
        elif message.topic.endswith("/modele"):
            if fiche.get("action") == "recharger":
                nombre = service.recharger_modeles()
                print(f"Modèle rechargé : version {fiche.get('version')}, "
                      f"{nombre} famille(s)")
        else:
            for mesure in fiche.get("mesures", []):
                service.traiter(mesure)

    client.on_connect = a_la_connexion
    client.on_message = a_la_reception
    messagerie.connecter(client)
    client.loop_forever()


if __name__ == "__main__":
    principal()
