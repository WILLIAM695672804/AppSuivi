"""Scénarios du jumeau Blender : lecture, contrôle et déroulement.

Un scénario est un fichier `jumeau_blender/scenarios/<id>.json`. Il décrit :
  - les pannes injectées (équipement, signature, instant, durée, intensité) ;
  - les animations qui les accompagnent sur la maquette ;
  - la solution de référence (cause, actions, niveau attendu), à confronter
    au raisonnement de l'IA.

    python3 jumeau_blender/scenarios.py lister
    python3 jumeau_blender/scenarios.py montrer S1-ELV-roulement
    python3 jumeau_blender/scenarios.py verifier                  tous les fichiers
    python3 jumeau_blender/scenarios.py jouer S1-ELV-roulement --sortie flux.jsonl
    ./venv/bin/python integration/verificateur.py --fichier flux.jsonl \
        --referentiel integration/referentiel_SIM01.json

La physique n'est pas réécrite ici : l'ambiance, le planning et la signature
thermique de chaque panne viennent de `outils/simulateur.py`, qui produit déjà
les lots d'apprentissage de l'IA. Le jumeau et l'IA voient donc la même usine.

Bibliothèque standard seulement : le module s'importe aussi depuis le Python
de Blender, qui servira l'extension de lancement des scénarios.
"""

import argparse
import json
import math
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ICI = Path(__file__).resolve().parent
RACINE = ICI.parent
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from ia.site import Site                      # noqa: E402
from integration import contrat               # noqa: E402
from outils import simulateur                 # noqa: E402
from outils.scenarios import repertoire_de    # noqa: E402

DOSSIER = ICI / "scenarios"
MANIFESTE = ICI / "usine_SIM01.objets.json"
NOM_SITE = "brasserie"                        # sites/brasserie.json = SIM01

PAS_S = contrat.PAS_MESURES_S
PAS_CONTEXTE_S = contrat.PAS_CONTEXTE_S
TAU_EMBALLEMENT_S = 60.0                      # même valeur que outils/simulateur.py
PRECHAUFFAGE_MIN = 180                        # régime établi avant la minute 0

# Vocabulaire des animations : type → paramètres admis. L'échauffement des
# équipements en panne et le halo d'état SASI ne se déclarent pas : ils
# découlent des températures et des niveaux reçus.
ANIMATIONS = {
    "vibration": {"amplitude_mm"},
    "vapeur": {"debit"},
    "fumee": {"debit"},
    "nappe_gaz": {"gaz", "rayon_m"},
    "niveau": {"de_pct", "a_pct"},
    "bourrage": set(),
    "etincelles": set(),
    "flamme": {"facteur"},
}
# Comportement d'une fuite selon la densité du gaz par rapport à l'air.
GAZ = {"NH3": "monte", "CH4": "monte", "CO2": "descend", "C3H8": "descend"}

CHAMPS_SCENARIO = ("id", "titre", "resume", "zone", "debut", "duree_min", "facteur",
                   "graine", "pannes", "animations", "solution")
CHAMPS_PANNE = ("id_panne", "equipement", "type", "debut_min", "duree_min",
                "intensite", "description")
CHAMPS_SOLUTION = ("niveau_attendu", "detection_max_min", "cause", "actions",
                   "fausses_pistes")


def lire_instant(texte):
    return datetime.fromisoformat(texte.replace("Z", "+00:00")).astimezone(timezone.utc)


def horodater(instant):
    return instant.strftime("%Y-%m-%dT%H:%M:%SZ")


# ------------------------------------------------------------------ lecture
def chemins():
    return sorted(DOSSIER.glob("*.json"))


def charger(identifiant_ou_chemin):
    chemin = Path(identifiant_ou_chemin)
    if not chemin.exists():
        chemin = DOSSIER / f"{identifiant_ou_chemin}.json"
    if not chemin.exists():
        connus = ", ".join(c.stem for c in chemins())
        raise FileNotFoundError(f"scénario « {identifiant_ou_chemin} » introuvable ; "
                                f"disponibles : {connus}")
    fiche = json.loads(chemin.read_text(encoding="utf-8"))
    fiche["_fichier"] = chemin
    return fiche


def objets_maquette():
    """Noms des objets de la maquette, ou None si le manifeste n'existe pas."""
    if not MANIFESTE.exists():
        return None
    return set(json.loads(MANIFESTE.read_text(encoding="utf-8")))


# ------------------------------------------------------------------ contrôle
def controler(fiche, site, objets=None):
    """Renvoie (erreurs, avertissements) : une erreur rend le scénario injouable."""
    erreurs, avertissements = [], []
    manquants = [c for c in CHAMPS_SCENARIO if c not in fiche]
    if manquants:
        return [f"champ(s) manquant(s) : {', '.join(manquants)}"], []

    if fiche.get("_fichier") and Path(fiche["_fichier"]).stem != fiche["id"]:
        erreurs.append(f"l'identifiant {fiche['id']} diffère du nom du fichier")
    if fiche["zone"] is not None and fiche["zone"] not in site.zones:
        erreurs.append(f"zone {fiche['zone']} inconnue")
    try:
        lire_instant(fiche["debut"])
    except ValueError:
        erreurs.append(f"début illisible : {fiche['debut']!r}, attendu 2026-09-21T06:00:00Z")
    duree = fiche["duree_min"]
    if not isinstance(duree, (int, float)) or duree <= 0:
        erreurs.append("duree_min doit être positive")
        duree = 0
    if not isinstance(fiche["facteur"], (int, float)) or fiche["facteur"] < 1:
        erreurs.append("facteur d'accélération : au moins 1")

    vus = set()
    for panne in fiche["pannes"]:
        absents = [c for c in CHAMPS_PANNE if c not in panne]
        if absents:
            erreurs.append(f"panne {panne.get('id_panne', '?')} : "
                           f"champ(s) manquant(s) : {', '.join(absents)}")
            continue
        nom = panne["id_panne"]
        if nom in vus:
            erreurs.append(f"panne {nom} en double")
        vus.add(nom)
        equipement = site.equipements.get(panne["equipement"])
        if equipement is None:
            erreurs.append(f"{nom} : équipement inconnu {panne['equipement']}")
            continue
        if panne["type"] not in contrat.TYPES_PANNE:
            avertissements.append(f"{nom} : signature {panne['type']} hors répertoire, "
                                  "comptée à part par le contrôle automatique")
        elif panne["type"] not in {t[0] for t in repertoire_de(equipement)}:
            avertissements.append(f"{nom} : {panne['type']} inhabituel pour la famille "
                                  f"{equipement['famille']} (voir outils/scenarios.py)")
        if panne["intensite"] <= 0:
            erreurs.append(f"{nom} : intensité nulle ou négative")
        if panne["debut_min"] < 0 or panne["debut_min"] + panne["duree_min"] > duree:
            erreurs.append(f"{nom} : la panne déborde du scénario")

    for rang, anim in enumerate(fiche["animations"]):
        etiquette = f"animation {rang + 1} ({anim.get('type')})"
        if anim.get("type") not in ANIMATIONS:
            erreurs.append(f"{etiquette} : type inconnu, attendu "
                           f"{', '.join(sorted(ANIMATIONS))}")
            continue
        inconnus = set(anim) - {"type", "objet", "debut_min", "fin_min"} \
            - ANIMATIONS[anim["type"]]
        if inconnus:
            erreurs.append(f"{etiquette} : paramètre(s) inconnu(s) {', '.join(sorted(inconnus))}")
        if objets is not None and anim.get("objet") not in objets:
            erreurs.append(f"{etiquette} : objet {anim.get('objet')!r} absent de la maquette")
        debut, fin = anim.get("debut_min"), anim.get("fin_min")
        if debut is None or fin is None or not 0 <= debut < fin <= duree:
            erreurs.append(f"{etiquette} : fenêtre {debut}–{fin} min hors du scénario")
        if anim["type"] == "nappe_gaz" and anim.get("gaz") not in GAZ:
            erreurs.append(f"{etiquette} : gaz attendu parmi {', '.join(GAZ)}")

    solution = fiche["solution"]
    absents = [c for c in CHAMPS_SOLUTION if c not in solution]
    if absents:
        erreurs.append(f"solution : champ(s) manquant(s) : {', '.join(absents)}")
    else:
        if solution["niveau_attendu"] not in contrat.NIVEAUX:
            erreurs.append(f"solution : niveau {solution['niveau_attendu']!r} inconnu")
        if not solution["cause"] or not solution["actions"]:
            erreurs.append("solution : cause et actions sont obligatoires")
    return erreurs, avertissements


# ------------------------------------------------------------------ déroulement
class Deroulement:
    """Fait avancer un scénario pas à pas, toutes les 10 s de temps simulé.

    Chaque appel à `avancer()` renvoie un instantané : températures, contexte,
    pannes qui commencent ou finissent, animations en cours. `messages()` le
    traduit en messages MQTT conformes au contrat ; l'extension Blender s'en
    sert telle quelle, en publiant au lieu d'écrire dans un fichier.
    """

    def __init__(self, fiche, site, prechauffer=True):
        self.fiche = fiche
        self.site = site
        simulateur.SITE = site
        self.alea = random.Random(fiche["graine"])
        self.debut = lire_instant(fiche["debut"])
        self.fin_s = fiche["duree_min"] * 60
        # Mise en route : sans elle, un scénario lancé en plein poste partirait
        # de machines froides, et l'arrêt suivant ressemblerait à une anomalie.
        # Hors ligne, elle reste silencieuse ; l'extension Blender la publie,
        # pour que SASI dispose de l'historique qu'il aurait en production.
        self.ecoule_s = -PRECHAUFFAGE_MIN * 60
        self.liste = [dict(e) for e in site.donnees["equipements"]]
        # Départ identique au simulateur : ce qui tourne en continu est déjà chaud.
        self.temperature = {e["id"]: ((e["plage_basse"] + e["plage_haute"]) / 2.0
                                      if e.get("activite") == "continu" else 27.0)
                            for e in self.liste}
        self.charges = {e["id"]: self.alea.uniform(60, 95) for e in self.liste}
        self.pannes = []
        for p in fiche["pannes"]:
            depart = self.debut + timedelta(minutes=p["debut_min"])
            self.pannes.append({
                **p, "forcer_marche": p.get("forcer_marche", True),
                "tuple": (p["id_panne"], p["equipement"], p["type"], depart,
                          depart + timedelta(minutes=p["duree_min"]), p["intensite"])})
        if prechauffer:
            for _ in self.prechauffage():
                pass

    def prechauffage(self):
        """Instantanés de la mise en route (minutes négatives), jusqu'à la minute 0."""
        while self.ecoule_s < 0:
            yield self.avancer()

    @property
    def fini(self):
        return self.ecoule_s > self.fin_s

    def instant(self):
        return self.debut + timedelta(seconds=self.ecoule_s)

    def avancer(self):
        instant = self.instant()
        minute = self.ecoule_s / 60.0
        ambiances = {z: simulateur.ambiance(z, instant, self.alea) for z in sorted(self.site.zones)}
        actives = {p["equipement"]: p for p in self.pannes
                   if p["debut_min"] <= minute <= p["debut_min"] + p["duree_min"]}

        temperatures, contexte, mesures = {}, [], {}
        for e in self.liste:
            ident = e["id"]
            marche, charge_nominale = simulateur.en_marche(e.get("activite", "continu"), instant)
            panne = actives.get(ident)
            if panne and panne["forcer_marche"]:
                marche, charge_nominale = True, max(charge_nominale, 80)
            if marche:
                self.charges[ident] += self.alea.gauss(0, 0.4)
                self.charges[ident] = min(max(self.charges[ident], charge_nominale - 25), 100.0)
                charge = self.charges[ident]
            else:
                charge = 0.0

            t_ambiante = ambiances[e["zone"]]
            if marche:
                bande = e["plage_haute"] - e["plage_basse"]
                cible = e["plage_basse"] + bande * (0.1 + 0.8 * charge / 100.0)
                particulieres = self.site.climat.get("zones_particulieres", {})
                if not particulieres.get(str(e["zone"]), {}).get("base"):
                    cible += (t_ambiante - 28.0) * 0.5
                if e["plage_haute"] > t_ambiante:
                    cible = max(cible, t_ambiante + 1.0)
            else:
                cible = t_ambiante

            emballement = False
            for p in self.pannes:
                if p["equipement"] == ident:
                    supplement, sans_refroidissement = simulateur.supplement_panne(
                        p["tuple"], instant)
                    cible += supplement
                    emballement = emballement or sans_refroidissement

            tau = TAU_EMBALLEMENT_S if emballement else e["temps_montee_min"] * 60 / 3.0
            courant = self.temperature[ident]
            courant += (cible - courant) * (1 - math.exp(-PAS_S / tau))
            self.temperature[ident] = courant

            t_max = round(min(max(courant + self.alea.gauss(0, 0.3),
                                  contrat.TEMPERATURE_MINIMALE), contrat.TEMPERATURE_MAXIMALE), 1)
            t_moy = round(t_max - 6 - self.alea.uniform(0, 2), 1)
            t_min = round(t_moy - 8 - self.alea.uniform(0, 1), 1)
            temperatures[ident] = t_max
            mesures.setdefault(e["camera"], []).append(
                {"equipement": ident, "t_max": t_max, "t_moy": t_moy, "t_min": t_min})
            contexte.append({"equipement": ident, "etat": "marche" if marche else "arret",
                             "charge_pct": round(charge)})

        evenements = []
        for p in self.pannes:
            for evenement, borne in (("debut", p["debut_min"]),
                                     ("fin", p["debut_min"] + p["duree_min"])):
                if borne * 60 <= self.ecoule_s < borne * 60 + PAS_S:
                    evenements.append((evenement, p))

        animations = []
        for anim in self.fiche["animations"]:
            if anim["debut_min"] <= minute <= anim["fin_min"]:
                progres = (minute - anim["debut_min"]) / (anim["fin_min"] - anim["debut_min"])
                animations.append({**anim, "progres": round(progres, 3)})

        instantane = {"instant": instant, "minute": minute, "temperatures": temperatures,
                      "mesures": mesures, "contexte": contexte, "ambiances": ambiances,
                      "evenements": evenements, "pannes_actives": sorted(actives),
                      "animations": animations}
        self.ecoule_s += PAS_S
        return instantane

    def messages(self, instantane):
        """Messages MQTT (sujet, charge) de cet instantané."""
        site = self.site.identifiant
        horodatage = horodater(instantane["instant"])
        sortie = []
        for evenement, p in instantane["evenements"]:
            sortie.append((f"sasi/{site}/jumeau/pannes", {
                "id_panne": p["id_panne"], "equipement": p["equipement"], "type": p["type"],
                "evenement": evenement, "horodatage": horodatage,
                "intensite": p["intensite"], "description": p["description"]}))
        if round(instantane["minute"] * 60) % PAS_CONTEXTE_S == 0:
            sortie.append((f"sasi/{site}/contexte", {
                "site": site, "horodatage": horodatage, "equipements": instantane["contexte"],
                "ambiance": [{"zone": z, "t_ambiante": round(v, 1),
                              "humidite_pct": round(self.alea.uniform(70, 90))}
                             for z, v in instantane["ambiances"].items()]}))
        for camera, zones in sorted(instantane["mesures"].items()):
            sortie.append((f"sasi/{site}/{camera}/mesures", {
                "site": site, "camera": camera, "horodatage": horodatage,
                "source": "jumeau", "zones": zones}))
        return sortie

    def horloge(self, mode="accelere", facteur=None):
        facteur = 1 if mode == "reel" else (facteur or self.fiche["facteur"])
        return (f"sasi/{self.site.identifiant}/jumeau/horloge", {
            "site": self.site.identifiant, "mode": mode, "facteur": facteur,
            "scenario": self.fiche["id"], "debut_scenario": horodater(self.debut)})


# ------------------------------------------------------------------ analyse
def niveau_par_seuils(site, ident, t_max):
    inspection, urgence = site.seuils_fixes(ident)
    if t_max >= urgence:
        return "urgence"
    if t_max >= inspection:
        return "inspection"
    return "normal"


def chronologie(fiche, site):
    """Déroule le scénario hors ligne et relève, par équipement, le maximum
    atteint et l'instant de franchissement des seuils fixes."""
    deroulement = Deroulement(fiche, site)
    releve = {e: {"t_max": -1e9, "inspection": None, "urgence": None}
              for e in site.equipements}
    while not deroulement.fini:
        inst = deroulement.avancer()
        for ident, t in inst["temperatures"].items():
            r = releve[ident]
            r["t_max"] = max(r["t_max"], t)
            niveau = niveau_par_seuils(site, ident, t)
            for seuil in ("inspection", "urgence"):
                if r[seuil] is None and contrat.NIVEAUX.index(niveau) >= contrat.NIVEAUX.index(seuil):
                    r[seuil] = inst["minute"]
    return releve


def montrer(fiche, site):
    print(f"\n{fiche['id']} — {fiche['titre']}")
    print(f"  {fiche['resume']}")
    debut = lire_instant(fiche["debut"])
    print(f"  début {horodater(debut)} ({['lun', 'mar', 'mer', 'jeu', 'ven', 'sam', 'dim'][debut.weekday()]}), "
          f"{fiche['duree_min']} min simulées, ×{fiche['facteur']} → "
          f"{fiche['duree_min'] / fiche['facteur']:.1f} min réelles")
    releve = chronologie(fiche, site)
    vises = {p["equipement"] for p in fiche["pannes"]}
    pire = "normal"
    for p in fiche["pannes"]:
        e = p["equipement"]
        r = releve[e]
        inspection, urgence = site.seuils_fixes(e)
        def apres(m):
            return "jamais" if m is None else f"+{m - p['debut_min']:.0f} min"
        print(f"  {p['id_panne']} {e} {p['type']} ({p['intensite']:g}) à +{p['debut_min']} min "
              f"pendant {p['duree_min']} min : max {r['t_max']:.1f} °C ; "
              f"inspection ({inspection} °C) {apres(r['inspection'])}, "
              f"urgence ({urgence} °C) {apres(r['urgence'])}")
    for e, r in releve.items():
        n = "urgence" if r["urgence"] is not None else \
            "inspection" if r["inspection"] is not None else "normal"
        if e not in vises:
            # Hors panne : la physique commune du simulateur, pas le scénario.
            # Signalé, car SASI émettrait là une fausse alerte de seuil fixe.
            if n != "normal":
                print(f"  ⚠ {e} franchit le seuil {n} sans panne ({r['t_max']:.1f} °C) : "
                      "seuil fixe trop proche de la plage normale")
            continue
        if contrat.NIVEAUX.index(n) > contrat.NIVEAUX.index(pire):
            pire = n
    attendu = fiche["solution"]["niveau_attendu"]
    accord = "cohérent" if attendu == pire or (
        pire == "normal" and attendu in ("information", "surveillance")) else "À REVOIR"
    print(f"  niveau attendu : {attendu} ; atteint par les seuils fixes : {pire} → {accord}")
    return accord == "cohérent"


# ------------------------------------------------------------------ comparaison
SEUIL_DETECTION = "surveillance"     # à partir de ce niveau, SASI a « vu » la panne
SEUIL_FAUSSE_ALERTE = "inspection"   # hors panne, à partir de ce niveau, c'est une fausse alerte


def _rang(niveau):
    return contrat.NIVEAUX.index(niveau) if niveau in contrat.NIVEAUX else 0


class Comparaison:
    """Confronte ce que SASI a signalé à la solution de référence du scénario.

    Les minutes sont celles du scénario (temps simulé). Pour une alerte, on
    prend son champ `debut` quand il tombe dans la fenêtre du scénario — le
    connecteur s'aligne sur l'horloge des données — et sinon la minute de
    réception : à ×240, une seconde de traitement vaudrait quatre minutes.

    SASI garde ses alertes ouvertes d'un scénario à l'autre : une alerte née
    avant la minute 0 est « héritée », affichée mais exclue du bilan. Pour la
    même raison, le message `niveaux` — un état complet, sans date — ne sert
    qu'à colorer la maquette.
    """

    def __init__(self, fiche):
        self.fiche = fiche
        self.debut_s = lire_instant(fiche["debut"]).timestamp()
        self.alertes = {}            # id → dernière version reçue
        self.premiers = {}           # (équipement, niveau) → première minute
        self.niveaux = {}            # équipement → niveau courant
        self.heritees = set()        # alertes ouvertes avant le scénario

    def _minute(self, alerte, minute_reception):
        debut = alerte.get("debut")
        if isinstance(debut, (int, float)) and not isinstance(debut, bool):
            minute = (debut - self.debut_s) / 60.0
            if minute < -1:
                return None                              # alerte héritée
            if minute <= self.fiche["duree_min"] + 60:
                return max(minute, 0.0)
        return minute_reception

    def _noter(self, equipement, niveau, minute):
        cle = (equipement, niveau)
        if niveau in contrat.NIVEAUX and cle not in self.premiers:
            self.premiers[cle] = minute

    def noter_alerte(self, alerte, minute_reception):
        identifiant = alerte.get("id") or alerte.get("id_alerte")
        if identifiant in self.heritees:
            return
        ancienne = self.alertes.get(identifiant)
        if ancienne is None:
            minute = self._minute(alerte, minute_reception)
            if minute is None:
                self.heritees.add(identifiant)
                return
        else:
            minute = minute_reception                    # changement de niveau ou d'état
        self.alertes[identifiant] = {**alerte, "_minute": ancienne["_minute"] if ancienne else minute}
        self._noter(alerte.get("equipement"), alerte.get("niveau"), minute)

    def noter_niveaux(self, niveaux, minute):
        self.niveaux.update(niveaux)

    def _premiere(self, equipement, rang_minimal, apres=-1e9):
        minutes = [m for (e, n), m in self.premiers.items()
                   if e == equipement and _rang(n) >= rang_minimal and m >= apres]
        return min(minutes) if minutes else None

    def _niveau_max(self, equipement, apres=-1e9):
        rangs = [_rang(n) for (e, n), m in self.premiers.items() if e == equipement and m >= apres]
        return contrat.NIVEAUX[max(rangs)] if rangs else "normal"

    def bilan(self):
        solution = self.fiche["solution"]
        attendu = solution["niveau_attendu"]
        pannes = []
        for p in self.fiche["pannes"]:
            detection = self._premiere(p["equipement"], _rang(SEUIL_DETECTION), p["debut_min"])
            delai = None if detection is None else detection - p["debut_min"]
            niveau = self._niveau_max(p["equipement"], p["debut_min"])
            cause_ia = next((a.get("cause") or a.get("raison")
                             for a in sorted(self.alertes.values(), key=lambda a: a["_minute"])
                             if a.get("equipement") == p["equipement"]
                             and a["_minute"] >= p["debut_min"]), None)
            pannes.append({
                "id_panne": p["id_panne"], "equipement": p["equipement"],
                "detectee": detection is not None,
                "delai_min": None if delai is None else round(delai, 1),
                "dans_les_temps": delai is not None and (solution["detection_max_min"] is None
                                                         or delai <= solution["detection_max_min"]),
                "niveau_atteint": niveau, "cause_ia": cause_ia})

        en_panne = {p["equipement"]: p["debut_min"] for p in self.fiche["pannes"]}
        fausses = []
        for (equipement, niveau), minute in sorted(self.premiers.items(), key=lambda x: x[1]):
            if _rang(niveau) < _rang(SEUIL_FAUSSE_ALERTE):
                continue
            if equipement in en_panne and minute >= en_panne[equipement]:
                continue
            fausses.append({"equipement": equipement, "niveau": niveau, "minute": round(minute, 1)})

        niveau_global = max((p["niveau_atteint"] for p in pannes), key=_rang, default="normal")
        if not pannes:                   # scénario témoin : seul compte le silence
            verdict = "échec" if fausses else "réussi"
        elif (all(p["dans_les_temps"] for p in pannes)
              and _rang(niveau_global) >= _rang(attendu) and not fausses):
            verdict = "réussi"
        elif any(p["detectee"] for p in pannes):
            verdict = "partiel"
        else:
            verdict = "échec"
        return {"scenario": self.fiche["id"], "verdict": verdict,
                "niveau_attendu": attendu, "niveau_atteint": niveau_global,
                "detection_max_min": solution["detection_max_min"],
                "pannes": pannes, "fausses_alertes": fausses,
                "alertes_recues": len(self.alertes)}


# ------------------------------------------------------------------ commandes
def principal(arguments=None):
    analyseur = argparse.ArgumentParser(description="Scénarios du jumeau Blender")
    sous = analyseur.add_subparsers(dest="commande", required=True)
    sous.add_parser("lister")
    m = sous.add_parser("montrer")
    m.add_argument("scenario")
    sous.add_parser("verifier")
    j = sous.add_parser("jouer")
    j.add_argument("scenario")
    j.add_argument("--sortie", required=True, help="fichier .jsonl, lu par integration/verificateur.py")
    j.add_argument("--mode", choices=contrat.MODES_HORLOGE, default="accelere")
    args = analyseur.parse_args(arguments)

    site = Site.charger(NOM_SITE)
    objets = objets_maquette()

    if args.commande == "lister":
        for chemin in chemins():
            fiche = charger(chemin)
            print(f"  {fiche['id']:22s} zone {fiche['zone'] or '—'}  {fiche['titre']}")
        return 0

    if args.commande == "montrer":
        fiche = charger(args.scenario)
        erreurs, avertissements = controler(fiche, site, objets)
        for texte in erreurs + avertissements:
            print(f"  ! {texte}")
        return 0 if not erreurs and montrer(fiche, site) else 1

    if args.commande == "verifier":
        if objets is None:
            print("  (manifeste absent : objets des animations non contrôlés ; "
                  "relancer construire_usine.py)")
        echecs = 0
        for chemin in chemins():
            fiche = charger(chemin)
            erreurs, avertissements = controler(fiche, site, objets)
            for texte in avertissements:
                print(f"  {fiche['id']} : avertissement : {texte}")
            for texte in erreurs:
                print(f"  {fiche['id']} : ERREUR : {texte}")
            if erreurs or not montrer(fiche, site):
                echecs += 1
        print(f"\n  {len(chemins()) - echecs}/{len(chemins())} scénario(s) conforme(s)")
        return 1 if echecs else 0

    fiche = charger(args.scenario)
    erreurs, _ = controler(fiche, site, objets)
    if erreurs:
        for texte in erreurs:
            print(f"  ERREUR : {texte}")
        return 1
    deroulement = Deroulement(fiche, site)
    nombre = 0
    with open(args.sortie, "w", encoding="utf-8") as sortie:
        def ecrire(sujet, charge):
            sortie.write(json.dumps({"sujet": sujet, "charge": charge}, ensure_ascii=False) + "\n")
        ecrire(*deroulement.horloge(args.mode))
        nombre += 1
        while not deroulement.fini:
            for sujet, charge in deroulement.messages(deroulement.avancer()):
                ecrire(sujet, charge)
                nombre += 1
    print(f"  {nombre} messages → {args.sortie}")
    return 0


if __name__ == "__main__":
    sys.exit(principal())
