"""Jumeau numérique multigrandeurs des trois équipements pilotes (niveau 0).

Le document SFPP demande un démonstrateur « que nous ferons d'abord tourner
sur jumeau numérique » : un tableau électrique, un moteur avec roulement et
transmission, un silo. Ce module en donne une modélisation physique simplifiée,
suffisante pour produire des campagnes d'essais complètes et étiquetées :

  - tableau électrique : échauffement des connexions en R·I², avec constante
    de temps thermique ; défauts de surcharge, de mauvais contact et de
    déséquilibre de phase ;
  - moteur : échauffement de la carcasse en (I/In)², palier et transmission,
    vibration décomposée en quatre bandes ; défauts de roulement, de
    désalignement, de frottement et de surcharge ;
  - silo : trois niveaux de câble thermométrique, humidité, CO ; défauts
    d'auto-échauffement et de fermentation.

Chaque défaut a une sévérité s(t) qui croît depuis son apparition. Un défaut
« vers le feu » continue de croître jusqu'au critère d'inflammation de
l'équipement (température de connexion, de point chaud ou interne) : c'est
l'événement C3. Les autres s'arrêtent à la réparation.

Les perturbations sans incendie (classe C4) sont simulées aussi : vapeur,
poussière, variation de charge, démarrages, maintenance, remplissage du silo,
variation d'humidité. Le document l'exige : un modèle qui n'a vu que des
défauts confond toute anomalie avec un précurseur.

Sorties par équipement : grandeurs mesurées, contexte, classe (C0 à C4),
scénario, et cibles Y5, Y15, Y30 (« un départ de feu survient dans les h
minutes suivantes »). Une période d'exclusion suit chaque événement pour ne pas
compter deux fois le même incendie.

Les valeurs sont illustratives : elles ne constituent ni des seuils de
sécurité ni des mesures expérimentales.
"""

import json
import math
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.signal import lfilter

from sfpp import physique_plage
from sfpp.grandeurs import HORIZONS_MIN

RACINE = Path(__file__).resolve().parents[1]
PAS_S = 10
DUREE_EVENEMENT_MIN = 15          # l'inflammation est visible pendant ce temps
EXCLUSION_H = 4                   # puis l'équipement est arrêté et exclu
SEUIL_C1 = 0.15                   # sévérité à partir de laquelle la dérive se mesure
SEUIL_C2 = 0.55                   # à partir de laquelle plusieurs grandeurs dérivent

DEFAUTS = {
    "ARM": ("surcharge", "mauvais_contact", "desequilibre_phase"),
    "MOT": ("defaut_roulement", "desalignement", "frottement", "surcharge_moteur"),
    "SIL": ("auto_echauffement", "fermentation"),
}
PERTURBATIONS = {
    "ARM": ("variation_charge", "maintenance", "vapeur"),
    "MOT": ("demarrages", "vapeur", "poussiere", "maintenance"),
    "SIL": ("variation_humidite", "remplissage", "poussiere"),
}
# Durée typique (h) de montée d'un défaut jusqu'à sa sévérité 1.
# Les familles d'un site décrit « par plage » (brasserie) ont leurs propres
# défauts et perturbations, ajoutés plus bas (sfpp/physique_plage.py).
DUREES_DEFAUT_H = {
    "surcharge": (2, 6), "mauvais_contact": (6, 30), "desequilibre_phase": (4, 12),
    "defaut_roulement": (24, 96), "desalignement": (12, 48), "frottement": (2, 8),
    "surcharge_moteur": (1, 4), "auto_echauffement": (72, 168), "fermentation": (96, 240),
}
DUREES_PERTURBATION_MIN = {
    "variation_charge": (10, 60), "maintenance": (30, 180), "vapeur": (5, 25),
    "demarrages": (20, 90), "poussiere": (10, 60), "variation_humidite": (180, 720),
    "remplissage": (60, 240),
}


DUREES_DEFAUT_H = {**DUREES_DEFAUT_H, **physique_plage.DUREES_DEFAUT_H}
DUREES_PERTURBATION_MIN = {**DUREES_PERTURBATION_MIN, **physique_plage.DUREES_PERTURBATION_MIN}


def par_plage(site):
    """Vrai si le site décrit ses équipements par plages (physique_plage), non par grandeurs nominales."""
    return site.donnees.get("physique") == "plage"


def defauts_de(site, famille):
    return (physique_plage.DEFAUTS if par_plage(site) else DEFAUTS)[famille]


def perturbations_de(site, famille):
    return (physique_plage.PERTURBATIONS if par_plage(site) else PERTURBATIONS)[famille]


def facteur_calendaire(site, identifiant):
    """Rapport entre durée calendaire et temps de marche (les défauts ne progressent qu'en marche)."""
    if not par_plage(site):
        return 1.6 if site.famille(identifiant) in ("ARM", "MOT") else 1.0
    regle = site.planning.get(site.equipements[identifiant].get("activite"), {})
    heures = max(0.5, regle.get("fin", 24) - regle.get("debut", 0))
    jours = 7 if regle.get("jours") == "tous" else 6
    return max(1.0, 24 / heures * 7 / jours)


@dataclass
class Scenario:
    """Un défaut ou une perturbation programmé sur un équipement."""
    equipement: str
    type: str
    debut_s: float
    duree_s: float                 # défaut : montée jusqu'à s = 1 ; perturbation : durée
    perturbation: bool = False
    vers_feu: bool = False
    phase: int = 1                 # phase concernée (défauts électriques)
    exposant: float = 1.6
    id: str = ""
    arret_s: float | None = None   # fin forcée : mise en sécurité après l'événement

    def severite(self, t, marche=None):
        """Sévérité du défaut à chaque instant (0 avant, puis croissante).

        Avec « marche », le défaut ne progresse que pendant le fonctionnement :
        une surcharge ou un roulement ne s'aggravent pas équipement arrêté. Sans
        cette règle, la sévérité accumulée la nuit se libère d'un coup au
        redémarrage, et l'inflammation survient sans aucun précurseur.
        """
        if marche is None:
            ecoule = np.clip(t - self.debut_s, 0, None)
        else:
            pas = float(t[1] - t[0]) if len(t) > 1 else PAS_S
            ecoule = np.cumsum(np.where(t >= self.debut_s, np.asarray(marche) > 0, 0) * pas)
        x = ecoule / self.duree_s
        s = np.where(t >= self.debut_s, x ** self.exposant, 0.0)
        if not self.vers_feu:
            # réparé à la fin de la montée (plus un quart de la durée de repos)
            s = np.where(x > 1.25, 0.0, np.minimum(s, 1.0))
        if self.arret_s is not None:
            s = np.where(t >= self.arret_s, 0.0, s)
        return s

    def s(self, t):
        """Sévérité calculée pour la passe en cours (temps de marche), sinon calendaire."""
        calculee = getattr(self, "_severite", None)
        return calculee if calculee is not None and len(calculee) == len(t) else self.severite(t)

    def actif(self, t):
        return (t >= self.debut_s) & (t < self.debut_s + self.duree_s)


@dataclass
class Campagne:
    """Une campagne d'essais : site, période, scénarios et graine."""
    nom: str
    site: str
    debut: str                     # ISO 8601, UTC
    jours: float
    graine: int
    scenarios: list = field(default_factory=list)

    def vers_json(self):
        return {**{k: v for k, v in asdict(self).items() if k != "scenarios"},
                "scenarios": [asdict(s) for s in self.scenarios]}

    @classmethod
    def depuis_json(cls, donnees):
        scenarios = [Scenario(**s) for s in donnees.get("scenarios", [])]
        return cls(**{k: v for k, v in donnees.items() if k != "scenarios"},
                   scenarios=scenarios)


# ---------------------------------------------------------------- outils
def _retard(x, tau_s, pas_s=PAS_S, initial=None):
    """Système du premier ordre (inertie thermique) : y' = (x - y) / tau."""
    a = math.exp(-pas_s / max(tau_s, pas_s))
    y0 = x[0] if initial is None else initial
    y, _ = lfilter([1 - a], [1, -a], x, zi=[a * y0])
    return y


def _bruit(alea, n, ecart):
    return alea.normal(0.0, ecart, n)


def _heures_locales(t):
    """Heure locale de Douala (UTC+1) et jour de semaine (0 = lundi)."""
    locale = t + 3600
    return (locale % 86400) / 3600.0, ((locale // 86400 + 3) % 7).astype(int)


def climat(site, t, alea):
    """Température et humidité ambiantes (cycle journalier, bruit lent)."""
    regle = site.climat
    heure, _ = _heures_locales(t)
    base, amplitude = regle.get("base", 28.0), regle.get("amplitude", 4.0)
    t_amb = base + amplitude * np.cos(2 * np.pi * (heure - regle.get("heure_maximum", 15)) / 24)
    t_amb += _retard(_bruit(alea, len(t), 2.0), 3600)
    basse, haute = regle.get("humidite", [70, 90])
    hum = (basse + haute) / 2 - (haute - basse) / 2 * np.cos(
        2 * np.pi * (heure - regle.get("heure_maximum", 15)) / 24 + np.pi)
    hum = np.clip(hum + _retard(_bruit(alea, len(t), 6.0), 3600), 30, 100)
    return t_amb, hum


def planning(site, activite, t):
    """État de marche (0/1) et charge (%) d'après le planning du site."""
    regle = site.planning.get(activite, {"jours": "tous", "debut": 0, "fin": 24, "charge": 70})
    heure, jour = _heures_locales(t)
    ouvre = np.ones_like(t, dtype=bool) if regle.get("jours") == "tous" else jour < 6
    marche = ouvre & (heure >= regle["debut"]) & (heure < regle["fin"])
    return marche.astype(float), np.where(marche, float(regle["charge"]), 0.0)


# ---------------------------------------------------------------- équipements
def _arm(fiche, t, marche, charge, t_amb, defauts, perturbations, alea):
    nominal = fiche["nominal"]
    n = len(t)
    i_nom, u_nom = nominal["courant_a"], nominal["tension_v"]
    rth, tau = nominal["rth_k_par_a2"], nominal["tau_min"] * 60
    charge = charge * (1 + _retard(_bruit(alea, n, 0.08), 600))
    for p in perturbations:
        if p.type == "variation_charge":
            charge = np.where(p.actif(t), charge * 1.35, charge)
        if p.type == "maintenance":
            charge = np.where(p.actif(t), 0.0, charge)
    courants = np.array([i_nom * charge / 100.0] * 3)
    resistance = np.ones((3, n))
    tensions = np.full((3, n), u_nom / math.sqrt(3))
    for d in defauts:
        s = d.s(t)
        k = d.phase - 1
        if d.type == "surcharge":
            courants *= 1 + 0.9 * s
            resistance *= 1 + 6 * np.maximum(s - 0.6, 0) ** 2
        elif d.type == "mauvais_contact":
            resistance[k] *= 1 + 12 * s ** 2
            tensions[k] *= 1 - 0.01 * s
        elif d.type == "desequilibre_phase":
            facteur = np.ones((3, n)) * (1 - 0.25 * s)
            facteur[k] = 1 + 0.5 * s
            courants *= facteur
            tensions[k] *= 1 - 0.03 * s
            resistance[k] *= 1 + 4 * np.maximum(s - 0.5, 0) ** 2
    courants = np.maximum(courants, 0) * (1 + _bruit(alea, n, 0.01))
    connexions = np.array([_retard(t_amb + 6 + rth * courants[k] ** 2 * resistance[k], tau)
                           for k in range(3)])
    point_chaud = connexions.max(axis=0)
    mesures = {
        "temperature_thermique": point_chaud + _bruit(alea, n, 0.8),
        "temperature": _retard(t_amb + 4 + rth * (courants ** 2).mean(axis=0), tau * 1.5)
        + _bruit(alea, n, 0.1),
        "fumee": np.zeros(n),
    }
    for k in range(3):
        mesures[f"courant_l{k + 1}"] = courants[k]
        mesures[f"tension_l{k + 1}"] = tensions[k] + _bruit(alea, n, 0.6)
    for p in perturbations:
        if p.type == "vapeur":
            mesures["temperature_thermique"] = np.where(
                p.actif(t), mesures["temperature_thermique"] + 22, mesures["temperature_thermique"])
    return mesures, point_chaud, charge


def _mot(fiche, t, marche, charge, t_amb, defauts, perturbations, alea):
    nominal = fiche["nominal"]
    n = len(t)
    i_nom, n_nom = nominal["courant_a"], nominal["vitesse_tr_min"]
    v_nom, echauffement, tau = nominal["vibration_mm_s"], nominal["echauffement_k"], nominal["tau_min"] * 60
    charge = charge * (1 + _retard(_bruit(alea, n, 0.06), 300))
    for p in perturbations:
        if p.type == "maintenance":
            marche = np.where(p.actif(t), 0.0, marche)
    charge = charge * marche
    courant = i_nom * (0.35 + 0.65 * charge / 100.0) * marche
    vitesse = n_nom * marche * (1 - 0.02 * charge / 100.0)
    bandes = np.array([0.7, 0.8, 0.4, 0.15])[:, None] * v_nom * marche
    chaleur_palier = np.zeros(n)
    chaleur_transmission = np.zeros(n)
    for d in defauts:
        s = d.s(t) * marche
        if d.type == "defaut_roulement":
            bandes[3] += 3.0 * np.sqrt(s)
            bandes[2] += 6.0 * s ** 2
            chaleur_palier += 75 * s ** 2
            courant *= 1 + 0.03 * s
        elif d.type == "desalignement":
            bandes[0] += 4.0 * s
            bandes[1] += 1.0 * s
            chaleur_palier += 25 * s ** 2
            courant *= 1 + 0.05 * s
        elif d.type == "frottement":
            bandes[1] += 3.0 * s
            courant *= 1 + 0.2 * s
            vitesse *= 1 - 0.02 * s
            chaleur_palier += 30 * s ** 2
            chaleur_transmission += 120 * s ** 2
        elif d.type == "surcharge_moteur":
            courant *= 1 + 0.6 * s
            chaleur_palier += 20 * np.maximum(s - 0.5, 0) ** 2 * 10
    for p in perturbations:
        if p.type == "demarrages":
            # cycles marche/arrêt rapprochés : courant d'appel à chaque démarrage
            cycle = ((t - p.debut_s) % 600) < 20
            courant = np.where(p.actif(t) & cycle, courant + 5 * i_nom * marche, courant)
        if p.type == "poussiere":
            bandes = np.where(p.actif(t), bandes * (1 + alea.uniform(0, 0.6, n)), bandes)
    carcasse = _retard(t_amb + echauffement * (courant / i_nom) ** 2, tau)
    palier = _retard(t_amb + 0.85 * echauffement * (courant / i_nom) ** 2 + chaleur_palier, tau / 2)
    transmission = _retard(t_amb + 8 * marche + chaleur_transmission, tau / 3)
    point_chaud = np.maximum(palier, transmission)
    bandes = np.abs(bandes * (1 + _bruit(alea, n, 0.05)))
    mesures = {
        "temperature_thermique": np.maximum(carcasse, point_chaud) + 2 + _bruit(alea, n, 0.8),
        "temperature": carcasse + _bruit(alea, n, 0.1),
        "temperature_palier": palier + _bruit(alea, n, 0.1),
        "courant": courant * (1 + _bruit(alea, n, 0.01)),
        "vitesse": vitesse + _bruit(alea, n, 2.0) * marche,
        "vibration_rms": np.sqrt((bandes ** 2).sum(axis=0)),
    }
    for k in range(4):
        mesures[f"vib_bande_{k + 1}"] = bandes[k]
    for p in perturbations:
        if p.type == "vapeur":
            mesures["temperature_thermique"] = np.where(
                p.actif(t), mesures["temperature_thermique"] + 25, mesures["temperature_thermique"])
    return mesures, point_chaud, charge


def _sil(fiche, t, marche, charge, t_amb, defauts, perturbations, alea, hum_amb):
    n = len(t)
    nominal = fiche["nominal"]
    masse = _retard(t_amb, 36 * 3600, initial=float(np.mean(t_amb)))
    haut = _retard(t_amb, 6 * 3600) - 1.0
    milieu = masse.copy()
    bas = masse - 2.0
    humidite = nominal["humidite_pct"] + 0.2 * (hum_amb - 80) + _retard(_bruit(alea, n, 2.0), 7200)
    co = np.full(n, float(nominal["co_ppm"]))
    for d in defauts:
        s = d.s(t)
        if d.type == "auto_echauffement":
            source = 50 * s ** 1.5
        else:                                   # fermentation : l'humidité monte d'abord
            humidite = humidite + 25 * np.minimum(1.0, 2 * s)
            co = co + 20 * s
            source = 40 * np.maximum(s - 0.2, 0) ** 1.5 / 0.8 ** 1.5
        milieu = milieu + source
        haut = haut + _retard(0.4 * source, 6 * 3600)
        bas = bas + _retard(0.3 * source, 12 * 3600)
    for p in perturbations:
        actif = p.actif(t)
        if p.type == "variation_humidite":
            humidite = np.where(actif, humidite + 20, humidite)
        if p.type == "remplissage":
            apport = np.where(t >= p.debut_s, 6 * np.exp(-(t - p.debut_s) / 86400), 0)
            haut, milieu = haut + apport, milieu + 0.5 * apport
        if p.type == "poussiere":
            co = np.where(actif, co + alea.uniform(0, 6, n), co)
    interne = np.maximum.reduce([haut, milieu, bas])
    co = co + 3.0 * np.maximum(interne - 40, 0)
    mesures = {
        "temperature_haut": haut + _bruit(alea, n, 0.2),
        "temperature_milieu": milieu + _bruit(alea, n, 0.2),
        "temperature_bas": bas + _bruit(alea, n, 0.2),
        "humidite": np.clip(humidite, 0, 100),
        "co": np.maximum(co + _bruit(alea, n, 0.8), 0),
    }
    return mesures, interne, charge


# ---------------------------------------------------------------- simulation
def simuler_equipement(site, identifiant, t, scenarios, graine, ambiance=None):
    """Mesures, contexte et étiquettes d'un équipement : DataFrame indexé par horodatage.

    Deux passes : la première trouve l'instant d'inflammation de chaque défaut
    « vers le feu » ; la seconde, avec le même aléa, arrête le défaut à la fin
    de la période d'exclusion (l'équipement a été mis en sécurité et réparé).
    """
    propres = [s for s in scenarios if s.equipement == identifiant]
    fiche = site.equipements[identifiant]
    vers_feu = [d for d in propres if d.vers_feu and not d.perturbation]
    for d in vers_feu:
        d.arret_s = None
    tableau = _simuler_une_passe(site, fiche, t, propres, graine, ambiance)
    # Une inflammation à la fois, dans l'ordre : tant que la première n'est pas
    # suivie d'une mise en sécurité, son échauffement fausserait les suivantes.
    for _ in range(len(vers_feu)):
        attribues = {d.arret_s - EXCLUSION_H * 3600 for d in vers_feu if d.arret_s is not None}
        nouveaux = sorted(i for i, _ in tableau.attrs["natures_feu"] if i not in attribues)
        if not nouveaux:
            break
        instant = nouveaux[0]
        nature = dict((i, n) for i, n in tableau.attrs["natures_feu"])[instant]
        candidats = [d for d in vers_feu if d.arret_s is None and d.type == nature
                     and d.debut_s <= instant]
        if not candidats:
            break
        max(candidats, key=lambda d: d.debut_s).arret_s = instant + EXCLUSION_H * 3600
        tableau = _simuler_une_passe(site, fiche, t, propres, graine, ambiance)
    return tableau


def _simuler_une_passe(site, fiche, t, propres, graine, ambiance):
    alea = np.random.default_rng(graine)
    famille = fiche["famille"]
    t_amb, hum_amb = ambiance if ambiance is not None else climat(site, t, alea)
    marche, charge = planning(site, fiche.get("activite"), t)
    plage = par_plage(site)
    for d in propres:
        if not d.perturbation:
            en_marche = plage or famille in ("ARM", "MOT")
            d._severite = d.severite(t, marche if en_marche else None)
    defauts = [s for s in propres if not s.perturbation]
    perturbations = [s for s in propres if s.perturbation]
    if plage:
        mesures, point_chaud, charge = physique_plage.simuler(
            site, fiche, t, marche, charge, t_amb, hum_amb, defauts, perturbations, alea)
    elif famille == "ARM":
        mesures, point_chaud, charge = _arm(fiche, t, marche, charge, t_amb, defauts,
                                            perturbations, alea)
    elif famille == "MOT":
        mesures, point_chaud, charge = _mot(fiche, t, marche, charge, t_amb, defauts,
                                            perturbations, alea)
    elif famille == "SIL":
        mesures, point_chaud, charge = _sil(fiche, t, marche, charge, t_amb, defauts,
                                            perturbations, alea, hum_amb)
    else:
        raise ValueError(f"Famille non modélisée par le jumeau : {famille}")

    tableau = pd.DataFrame(mesures, index=pd.Index(t, name="horodatage"))
    tableau["charge"] = charge
    tableau["etat"] = marche
    tableau["t_ambiante"] = t_amb
    tableau["humidite_ambiante"] = hum_amb
    _etiqueter(tableau, fiche, t, defauts, perturbations, point_chaud, alea)
    return tableau


def _etiqueter(tableau, fiche, t, defauts, perturbations, point_chaud, alea):
    """Classe C0–C4, scénario, instant d'inflammation, cibles Y5/Y15/Y30, exclusion."""
    n = len(t)
    classe = np.array(["C0"] * n, dtype=object)
    scenario = np.array([""] * n, dtype=object)
    exclu = np.zeros(n, dtype=bool)
    instants_feu = []
    seuil = physique_plage.seuil_feu(fiche)
    for p in perturbations:
        actif = p.actif(t)
        if p.type == "remplissage":
            actif = (t >= p.debut_s) & (t < p.debut_s + 86400)
        classe[actif] = "C4"
        scenario[actif] = p.type
    for d in defauts:
        s = d.s(t)
        classe[(s >= SEUIL_C1) & (s < SEUIL_C2)] = "C1"
        classe[s >= SEUIL_C2] = "C2"
        scenario[s >= SEUIL_C1] = d.type
        if d.vers_feu:
            fin = d.arret_s if d.arret_s is not None else np.inf
            depasse = np.nonzero((t >= d.debut_s) & (t < fin) & (point_chaud >= seuil))[0]
            if len(depasse):
                instants_feu.append((float(t[depasse[0]]), d.type))
    for instant, nature in instants_feu:
        evenement = (t >= instant) & (t < instant + DUREE_EVENEMENT_MIN * 60)
        apres = (t >= instant + DUREE_EVENEMENT_MIN * 60) & (t < instant + EXCLUSION_H * 3600)
        classe[evenement] = "C3"
        scenario[evenement] = nature
        exclu |= apres
        if "fumee" in tableau:
            tableau.loc[evenement, "fumee"] = np.linspace(0.5, 12, evenement.sum())
        if "co" in tableau:
            tableau.loc[evenement, "co"] += np.linspace(20, 400, evenement.sum())
        # après l'événement : arrêt, mise en sécurité, plus aucune mesure exploitable
        tableau.loc[apres | evenement, "etat"] = np.where(evenement[apres | evenement], 1, 0)
    tableau["classe"] = classe
    tableau["scenario"] = scenario
    tableau["exclu"] = exclu
    tableau["t_feu"] = np.nan
    for h in HORIZONS_MIN:
        tableau[f"y{h}"] = 0
    for instant, _ in instants_feu:
        for h in HORIZONS_MIN:
            fenetre = (t >= instant - h * 60) & (t < instant)
            tableau.loc[fenetre, f"y{h}"] = 1
        tableau.loc[(t >= instant - 24 * 3600) & (t < instant + EXCLUSION_H * 3600), "t_feu"] = instant
    tableau.attrs["instants_feu"] = [i for i, _ in instants_feu]
    tableau.attrs["natures_feu"] = instants_feu


def simuler(site, campagne, pas_s=PAS_S):
    """Toute la campagne : {équipement: DataFrame}. Reproductible par la graine."""
    alea = np.random.default_rng(campagne.graine)
    debut = datetime.fromisoformat(campagne.debut).replace(tzinfo=timezone.utc).timestamp()
    t = debut + np.arange(0, campagne.jours * 86400, pas_s, dtype=float)
    ambiance = climat(site, t, alea)
    resultats = {}
    for rang, identifiant in enumerate(site.liste()):
        tableau = simuler_equipement(site, identifiant, t, campagne.scenarios,
                                     [campagne.graine, rang + 1], ambiance)
        tableau.attrs["campagne"] = campagne.nom
        resultats[identifiant] = tableau
    return resultats


# ---------------------------------------------------------------- scénarisation
def planifier(site, nom, jours=30, graine=1, debut="2026-06-01T00:00:00",
              defauts_par_equipement=4, part_vers_feu=0.5, perturbations_par_equipement=6,
              feux_min=0):
    """Scénarisation virtuelle : un plan de défauts et de perturbations sans chevauchement."""
    alea = np.random.default_rng(graine)
    origine = datetime.fromisoformat(debut).replace(tzinfo=timezone.utc).timestamp()
    scenarios = []
    for identifiant in site.liste():
        famille = site.famille(identifiant)
        occupe = []

        def libre(a, b):
            return all(b + 6 * 3600 < x or a > y + 6 * 3600 for x, y in occupe)

        for rang in range(defauts_par_equipement):
            types = defauts_de(site, famille)
            type_ = types[rang % len(types)]
            bas, haut = DUREES_DEFAUT_H[type_]
            deja = sum(1 for x in scenarios if x.equipement == identifiant and x.vers_feu)
            for _ in range(200):
                duree = alea.uniform(bas, haut) * 3600
                vers_feu = bool(alea.random() < part_vers_feu) or deja < feux_min
                # en temps de marche : ~16 h par jour ouvré, d'où l'allongement calendaire
                calendaire = facteur_calendaire(site, identifiant)
                etendue = duree * (1.8 if vers_feu else 1.3) * calendaire + EXCLUSION_H * 3600
                marge = min(86400, jours * 86400 * 0.1)
                if etendue > jours * 86400 * 0.6 or jours * 86400 - etendue <= marge:
                    continue
                a = origine + alea.uniform(marge, jours * 86400 - etendue)
                if libre(a, a + etendue):
                    occupe.append((a, a + etendue))
                    scenarios.append(Scenario(identifiant, type_, a, duree, vers_feu=vers_feu,
                                              phase=int(alea.integers(1, 4)),
                                              id=f"{identifiant}-D{rang + 1:02d}"))
                    break
        for rang in range(perturbations_par_equipement):
            types = perturbations_de(site, famille)
            type_ = types[rang % len(types)]
            bas, haut = DUREES_PERTURBATION_MIN[type_]
            for _ in range(200):
                duree = alea.uniform(bas, haut) * 60
                marge = min(43200, jours * 86400 * 0.05)
                if jours * 86400 - duree - 3600 <= marge:
                    continue
                a = origine + alea.uniform(marge, jours * 86400 - duree - 3600)
                if libre(a, a + max(duree, 86400 if type_ == "remplissage" else duree)):
                    occupe.append((a, a + duree))
                    scenarios.append(Scenario(identifiant, type_, a, duree, perturbation=True,
                                              id=f"{identifiant}-P{rang + 1:02d}"))
                    break
    scenarios.sort(key=lambda s: s.debut_s)
    return Campagne(nom, site.identifiant, debut, jours, graine, scenarios)


def enregistrer(campagne, resultats, dossier=None):
    """Écrit le plan et un CSV par équipement dans donnees/<site>/<campagne>/."""
    dossier = Path(dossier or RACINE / "donnees" / campagne.site.lower() / campagne.nom)
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "plan.json").write_text(json.dumps(campagne.vers_json(), ensure_ascii=False,
                                                  indent=2), encoding="utf-8")
    for identifiant, tableau in resultats.items():
        tableau.to_csv(dossier / f"{identifiant}.csv", float_format="%.3f")
    return dossier


def charger(dossier):
    """Relit une campagne enregistrée : (Campagne, {équipement: DataFrame})."""
    dossier = Path(dossier)
    campagne = Campagne.depuis_json(json.loads((dossier / "plan.json").read_text("utf-8")))
    resultats = {}
    for chemin in sorted(dossier.glob("*.csv")):
        tableau = pd.read_csv(chemin, index_col="horodatage", keep_default_na=False,
                              na_values={"t_feu": [""]})
        tableau["scenario"] = tableau["scenario"].astype(str)
        tableau.attrs["campagne"] = campagne.nom
        resultats[chemin.stem] = tableau
    return campagne, resultats


# ---------------------------------------------------------------- vibration brute
CENTRES_BANDES_HZ = (24.7, 98.0, 650.0, 4200.0)


def signal_vibratoire(bandes_mm_s, fs=25600, duree_s=1.0, alea=None):
    """Signal brut de vitesse vibratoire (mm/s) dont chaque bande a la valeur efficace voulue.

    Sert à éprouver l'extraction locale des caractéristiques au boîtier
    (niveau 2) : le jumeau ne transmet que les indicateurs, comme le
    recommande le document pour les données volumineuses.
    """
    alea = alea or np.random.default_rng(0)
    t = np.arange(int(fs * duree_s)) / fs
    signal = np.zeros_like(t)
    for rms, centre in zip(bandes_mm_s, CENTRES_BANDES_HZ):
        frequences = centre * np.array([0.9, 1.0, 1.1])
        composantes = sum(np.sin(2 * np.pi * f * t + alea.uniform(0, 2 * np.pi))
                          for f in frequences)
        composantes /= np.sqrt(np.mean(composantes ** 2))
        signal += rms * composantes
    return signal


def messages(tableau, identifiant, grandeurs, source="jumeau"):
    """Messages MQTT multigrandeurs d'un équipement, un par instant."""
    for instant, ligne in tableau[list(grandeurs)].iterrows():
        yield {"equipement": identifiant, "horodatage": float(instant), "source": source,
               "valeurs": {g: round(float(v), 3) for g, v in ligne.items()}}
