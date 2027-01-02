"""Service SFPP central : grandeurs → moteur prédictif → risque, niveaux, alertes.

    SASI_SITE=brasserie ./venv/bin/python -m sfpp.service

Reçoit les messages de grandeurs des passerelles (sasi/<site>/<équipement>/grandeurs),
les agrège à la minute, interroge le moteur prédictif à chaque minute close, et :

  - publie la prédiction finale sur sasi/<site>/<équipement>/risque (écrans, Grafana,
    Node-RED) et l'enregistre en base (table prediction_risque) ;
  - traduit le risque en niveau d'alerte et le transmet au service d'alertes de
    SASI (sasi/<site>/interne/niveaux) : bons d'intervention, SMS, journal,
    clôture et retours d'expérience restent ceux de SASI ;
  - suit la dérive statistique du score d'anomalie (ADWIN) et signale toute
    dérive par une alerte technique, sans réapprendre seul.

Correspondance risque → niveau (seuils choisis sur la validation) :
    urgence       P5 au-dessus de son seuil
    inspection    P15 ou P30 au-dessus de son seuil
    surveillance  classe C1 ou plus, avec un score d'anomalie supérieur à 1
    normal        sinon, après dix minutes de calme (hystérésis)
"""

import json
import math
import os
from collections import OrderedDict, defaultdict, deque

import numpy as np
import pandas as pd

from sfpp.acquisition.passerelle import decoder_message
from sfpp.fusion import ACTIONS
from sfpp.grandeurs import HORIZONS_MIN, grandeurs_de
from sfpp.modeles.derive import SurveillanceDerive
from sfpp.modeles.lstm import LONGUEUR
from sfpp.moteur import RESOLUTION_S

SUJET_GRANDEURS = "sasi/{site}/+/grandeurs"
SUJET_RISQUE = "sasi/{site}/{equipement}/risque"
SUJET_NIVEAUX = "sasi/{site}/interne/niveaux"
SUJET_TECHNIQUE = "sasi/{site}/interne/alertes_techniques"
HISTORIQUE_MIN = 180
CALME_MIN = 10
MEMOIRE_DOUBLONS = 50_000
LIBELLES_SCENARIOS = {
    "surcharge": "Surcharge électrique", "mauvais_contact": "Mauvais contact (connexion échauffée)",
    "desequilibre_phase": "Déséquilibre de phase", "defaut_roulement": "Défaut de roulement",
    "desalignement": "Désalignement", "frottement": "Frottement de transmission",
    "surcharge_moteur": "Surcharge du moteur", "auto_echauffement": "Auto-échauffement de la masse",
    "fermentation": "Fermentation (humidité, CO)",
}
GRAVITE = {"normal": 0, "surveillance": 1, "inspection": 2, "urgence": 3}


def niveau_de(prediction, seuils):
    if prediction["p5"] >= seuils.get("p5", 1.0):
        return "urgence"
    if prediction["p15"] >= seuils.get("p15", 1.0) or prediction["p30"] >= seuils.get("p30", 1.0):
        return "inspection"
    if prediction["classe"] in ("C1", "C2", "C3") and prediction["score_anomalie"] > 1:
        return "surveillance"
    return "normal"


def _pourcent(p):
    """« 0,4 % » plutôt que « 0 % » : les seuils de ce moteur sont souvent sous 1 %."""
    valeur = 100 * float(p)
    texte = (f"{valeur:.2f}" if valeur < 0.1 else f"{valeur:.1f}" if valeur < 10
             else f"{valeur:.0f}")
    return texte.replace(".", ",") + " %"


def _motif_du_niveau(niveau, prediction, seuils):
    """Pourquoi ce niveau : le seuil franchi, choisi sur la validation pour anticiper
    95 % des départs de feu (choisir_seuil_evenements). Sans cette phrase, « urgence » à côté de « 0,4 % » paraît absurde."""
    if niveau == "urgence" and "p5" in seuils:
        return (f" Urgence : la probabilité à 5 min dépasse le seuil de ce modèle "
                f"({_pourcent(seuils['p5'])}), réglé pour anticiper 95 % des départs de feu "
                "de la validation (sfpp/validation.py).")
    if niveau == "inspection":
        franchis = [f"{h} min ({_pourcent(seuils[f'p{h}'])})" for h in (15, 30)
                    if f"p{h}" in seuils and prediction[f"p{h}"] >= seuils[f"p{h}"]]
        if franchis:
            return " Inspection : seuil franchi à " + " et ".join(franchis) + "."
    if niveau == "surveillance":
        return (f" Surveillance : classe {prediction['classe']} avec une anomalie "
                "mesurée, sans seuil de probabilité franchi.")
    return ""



def valeurs_finies(objet):
    """Copie où chaque flottant non fini (NaN, infini) devient None : le JSON
    standard les refuse, et un seul suffisait à faire échouer l'écran du risque."""
    if isinstance(objet, float):
        return objet if math.isfinite(objet) else None
    if isinstance(objet, dict):
        return {cle: valeurs_finies(valeur) for cle, valeur in objet.items()}
    if isinstance(objet, (list, tuple)):
        return [valeurs_finies(valeur) for valeur in objet]
    if isinstance(objet, np.generic):
        return valeurs_finies(objet.item())
    return objet


class ServiceSFPP:
    def __init__(self, site, moteur, publier=None, depot=None, journal=print, archiver=False):
        self.site = site
        from ia import boite_noire
        self.archive = boite_noire.Archive(site) if archiver else None
        self.moteur = moteur
        self.publier = publier or (lambda sujet, message: None)
        self.depot = depot
        self.journal = journal
        self.minute_en_cours = {}                       # équipement -> (case, {grandeur: [v]})
        self.historique = defaultdict(lambda: deque(maxlen=HISTORIQUE_MIN))
        self.niveaux = {e: "normal" for e in site.liste()}
        self.calme = defaultdict(int)
        self.derives = {e: SurveillanceDerive() for e in site.liste()}
        self.dernieres = {}
        self.vus = OrderedDict()
        self.compteurs = {"messages": 0, "doublons": 0, "predictions": 0, "rejetes": 0}

    def reinitialiser(self):
        """Remise à zéro des essais : historique et niveaux effacés, modèle conservé."""
        self.minute_en_cours.clear()
        self.historique.clear()
        self.niveaux = {e: "normal" for e in self.site.liste()}
        self.calme.clear()
        self.derives = {e: SurveillanceDerive() for e in self.site.liste()}
        self.dernieres.clear()
        self.vus.clear()

    # ------------------------------------------------------------ réception
    def recevoir(self, charge):
        try:
            message = decoder_message(charge)
        except (ValueError, TypeError, KeyError, json.JSONDecodeError):
            self.compteurs["rejetes"] += 1
            return []
        if message["equipement"] not in self.site.equipements:
            self.compteurs["rejetes"] += 1
            return []
        identifiant = message.get("id_message")
        if identifiant:
            if identifiant in self.vus:
                self.compteurs["doublons"] += 1
                return []
            self.vus[identifiant] = True
            if len(self.vus) > MEMOIRE_DOUBLONS:
                self.vus.popitem(last=False)
        self.compteurs["messages"] += 1
        equipement = message["equipement"]
        case = (message["horodatage"] // RESOLUTION_S) * RESOLUTION_S
        resultats = []
        courante = self.minute_en_cours.get(equipement)
        if courante is not None and case > courante[0]:
            resultats.append(self._clore_minute(equipement))
            courante = None
        if courante is None:
            courante = (case, defaultdict(list))
            self.minute_en_cours[equipement] = courante
        for grandeur, valeur in message["valeurs"].items():
            courante[1][grandeur].append(valeur)
        if self.depot:
            try:
                self.depot.enregistrer_grandeurs(message)
            except Exception as souci:
                self.journal(f"Base : grandeurs non enregistrées ({souci})")
        return [r for r in resultats if r]

    def _clore_minute(self, equipement):
        case, valeurs = self.minute_en_cours.pop(equipement)
        ligne = {g: float(np.mean(v)) for g, v in valeurs.items() if v}
        ligne["horodatage"] = case
        self.historique[equipement].append(ligne)
        return self.predire(equipement)

    # ------------------------------------------------------------ prédiction
    def _tableau(self, equipement):
        tableau = pd.DataFrame(list(self.historique[equipement])).set_index("horodatage")
        fiche = self.site.equipements[equipement]
        for g in grandeurs_de(fiche):
            if g not in tableau:
                tableau[g] = np.nan
        tableau["etat"] = tableau.get("etat", pd.Series(1.0, index=tableau.index)).fillna(1.0)
        if "charge" not in tableau:
            tableau["charge"] = 70.0
        if "t_ambiante" not in tableau:
            tableau["t_ambiante"] = 28.0
        tableau[["charge", "t_ambiante"]] = tableau[["charge", "t_ambiante"]].ffill().fillna(
            {"charge": 70.0, "t_ambiante": 28.0})
        return tableau

    def predire(self, equipement):
        modele = self.moteur.modeles.get(equipement) if self.moteur else None
        if modele is None or len(self.historique[equipement]) < LONGUEUR:
            return None
        tableau = self._tableau(equipement)
        # Incertitude de la dernière minute : sans elle, la confiance publiée
        # était toujours « élevée » (dispersion des arbres comptée pour zéro).
        sortie = modele.predire(tableau, incertitude="derniere")
        derniere = sortie.iloc[-1]
        instant = float(tableau.index[-1])
        prediction = {
            "equipement": equipement, "horodatage": instant,
            "score_anomalie": round(float(derniere["score_anomalie"]), 4),
            "classe": derniere["classe"], "proba_classe": round(float(derniere["proba_classe"]), 3),
            "risque_classe": round(float(derniere["risque_classe"]), 3),
            "derive": round(float(derniere["derive"]), 3), "risque": round(float(derniere["risque"]), 3),
            **{f"p{h}": round(float(derniere[f"p{h}"]), 4) for h in HORIZONS_MIN},
            **{f"prevision_{h}min": round(float(derniere[f"prevision_{h}min"]), 1)
               for h in HORIZONS_MIN},
            "incertitude": round(float(derniere["incertitude"]), 3),
            "confiance": derniere["confiance"], "scenario": derniere["scenario"],
            "scenario_libelle": LIBELLES_SCENARIOS.get(derniere["scenario"]),
            "action": derniere["action"], "valide": bool(derniere["valide"]),
            "seuils": modele.seuils, "version": self.moteur.version,
            "poids_fusion": list(modele.fusion.poids),
            "grandeurs": {g: round(float(v), 3) for g, v in tableau.iloc[-1].items()
                          if isinstance(v, (int, float, np.floating)) and math.isfinite(float(v))}}
        prediction["niveau"] = self._niveau(equipement, prediction, modele, tableau)
        self.dernieres[equipement] = prediction
        self.compteurs["predictions"] += 1
        self.publier(SUJET_RISQUE.format(site=self.site.identifiant, equipement=equipement),
                     json.dumps(valeurs_finies(prediction), allow_nan=False))
        if self.depot:
            try:
                self.depot.enregistrer_prediction_risque(prediction)
            except Exception as souci:
                self.journal(f"Base : prédiction non enregistrée ({souci})")
        if self.derives[equipement].ajouter(prediction["score_anomalie"], instant):
            self._signaler_derive(equipement, instant)
        return prediction

    def _niveau(self, equipement, prediction, modele, tableau):
        voulu = niveau_de(prediction, modele.seuils)
        actuel = self.niveaux[equipement]
        if GRAVITE[voulu] >= GRAVITE[actuel]:
            self.calme[equipement] = 0
        else:
            self.calme[equipement] += 1
            if self.calme[equipement] < CALME_MIN:
                voulu = actuel                   # hystérésis : pas de va-et-vient
        if voulu != actuel:
            self.niveaux[equipement] = voulu
            self._transmettre_niveau(equipement, voulu, prediction, modele, tableau,
                                     precedent=actuel)
        return self.niveaux[equipement]

    def _transmettre_niveau(self, equipement, niveau, prediction, modele, tableau,
                            precedent="normal"):
        nom = self.site.nom_equipement(equipement)
        scenario = prediction["scenario_libelle"]
        raison = (f"{nom} : probabilité de départ de feu {_pourcent(prediction['p30'])} "
                  f"dans les 30 minutes (5 min : {_pourcent(prediction['p5'])}), "
                  f"classe {prediction['classe']}, confiance {prediction['confiance']}."
                  + (f" Scénario probable : {scenario}." if scenario else "")
                  + _motif_du_niveau(niveau, prediction, modele.seuils))
        try:
            facteurs = [{"variable": v, "part": round(p, 3)} for v, p in modele.expliquer(tableau)]
        except Exception:
            facteurs = []
        message = {"equipement": equipement, "niveau": niveau, "source": "sfpp",
                   "horodatage": prediction["horodatage"], "secondes": prediction["horodatage"],
                   "score": prediction["score_anomalie"],
                   "t_mesuree": prediction.get("prevision_5min"),
                   "raison": raison if niveau != "normal" else f"{nom} : risque revenu à la normale.",
                   "action": prediction["action"], "facteurs": facteurs,
                   "risque": round(100 * prediction["p30"], 1), "risque_horizon_min": 30,
                   "risque_raison": raison,
                   "cause": scenario, "cause_probabilite": prediction["proba_classe"],
                   "action_cause": ACTIONS.get(prediction["scenario"])}
        self.publier(SUJET_NIVEAUX.format(site=self.site.identifiant), json.dumps(message))
        self.journal(f"{equipement} : niveau {niveau} ({raison})")
        self._tracer(equipement, niveau, precedent, prediction, modele, tableau, message["raison"],
                     [(f["variable"], f["part"]) for f in facteurs])

    def _tracer(self, equipement, niveau, precedent, prediction, modele, tableau, raison,
                facteurs):
        """Boîte noire : modules, fusion terme à terme et seuils, au moment de la décision."""
        if self.archive is None:
            return None
        from ia import boite_noire
        from ia.explication import en_francais
        try:
            lignes = None
            try:
                variables, valides = modele.variables(tableau)
                m = modele._modules({"variables": variables, "valides": valides}, "derniere")
                x = modele.fusion.entrees(m["A"], m["C"], m["T"], m["contexte"])[-1]
                lignes = []
                for horizon, tete in sorted(modele.fusion.tetes.items()):
                    z = (x - tete.centre) / tete.echelle
                    termes = z * tete.coef
                    score = float(termes.sum() + tete.ordonnee)
                    lignes.append([f"Horizon {horizon} min", en_francais(
                        f"A {termes[0]:+.3f} · C {termes[1]:+.3f} · T {termes[2]:+.3f}"
                        f" · contexte {termes[3:].sum():+.3f} · constante "
                        f"{tete.ordonnee:+.3f} → score {score:+.3f}"),
                        en_francais(f"P = {prediction[f'p{horizon}']:.4f}")])
            except Exception:                       # détail facultatif
                lignes = None
            trace = boite_noire.trace_risque(self.site, equipement, niveau, precedent, prediction,
                                             modele, tableau, raison, lignes, facteurs)
            trace = self.archive.ajouter(trace)
            self.publier(boite_noire.SUJET_TRACES.format(site=self.site.identifiant),
                         json.dumps({c: trace[c] for c in (
                             "id", "moteur", "equipement", "secondes", "niveau",
                             "niveau_precedent", "empreinte")}))
            return trace
        except Exception as souci:
            self.journal(f"Boîte noire : {souci}")
            return None

    def _signaler_derive(self, equipement, instant):
        self.publier(SUJET_TECHNIQUE.format(site=self.site.identifiant), json.dumps({
            "type": "derive_modele", "equipement": equipement, "camera": None, "secondes": instant,
            "message": f"Dérive statistique du score d'anomalie de "
                       f"{self.site.nom_equipement(equipement)} (ADWIN) : vieillissement, "
                       "remplacement de composant ou changement de régime. Vérifier avant "
                       "toute mise à jour du modèle."}))


# ---------------------------------------------------------------- exécution
def principal():
    import messagerie
    from ia.site import Site
    from sfpp.moteur import MoteurPredictif

    site = Site.charger(os.environ.get("SASI_SITE", "brasserie"))
    moteur = MoteurPredictif.charger(site)
    if moteur is None:
        raise SystemExit("Aucun modèle SFPP en service : lancer d'abord "
                         "« ./venv/bin/python lancer_sfpp.py --en-service ».")
    depot = None
    if os.environ.get("SASI_BASE"):
        from sfpp.depot import DepotSFPP
        depot = DepotSFPP(os.environ["SASI_BASE"])
    client = messagerie.client("sasi-sfpp")
    service = ServiceSFPP(site, moteur, depot=depot, archiver=True,
                          publier=lambda sujet, message: client.publish(sujet, message, qos=1))
    # Capteurs virtuels : sur un site simulé « par plage » (brasserie), les
    # grandeurs sont déduites des trames thermiques, du contexte et des pannes.
    virtuels = None
    defaut = "1" if site.donnees.get("physique") == "plage" else "0"
    if os.environ.get("SASI_CAPTEURS_VIRTUELS", defaut) == "1":
        from sfpp.capteurs_virtuels import CapteursVirtuels
        virtuels = CapteursVirtuels(site)
    sujets_virtuels = [f"sasi/{site.identifiant}/{s}" for s in
                       ("+/mesures", "contexte", "jumeau/pannes", "interne/reinitialiser")]

    def a_la_connexion(client, donnees, drapeaux, code, proprietes=None):
        client.subscribe(SUJET_GRANDEURS.format(site=site.identifiant), qos=1)
        client.subscribe(f"sasi/{site.identifiant}/interne/reinitialiser", qos=1)
        if virtuels is not None:
            for sujet in sujets_virtuels:
                client.subscribe(sujet, qos=1)
        print(f"Service SFPP prêt — site {site.identifiant}, modèle {moteur.version}, "
              f"{len(moteur.modeles)} équipement(s)"
              + (", capteurs virtuels actifs" if virtuels is not None else ""), flush=True)

    def a_la_reception(client, donnees, message):
        if message.topic.endswith("/grandeurs"):
            service.recevoir(message.payload)
            return
        if message.topic.endswith("/interne/reinitialiser"):
            service.reinitialiser()
            print("Remise à zéro des essais : état du moteur prédictif effacé", flush=True)
        if virtuels is not None:
            for sujet, contenu in virtuels.recevoir(message.topic, message.payload):
                client.publish(sujet, json.dumps(contenu, ensure_ascii=False), qos=1)

    client.on_connect = a_la_connexion
    client.on_message = a_la_reception
    messagerie.connecter(client)
    client.loop_forever()


if __name__ == "__main__":
    principal()
