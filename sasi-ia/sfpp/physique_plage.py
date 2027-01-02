"""Physique multigrandeurs « par plage » des équipements d'un site exploité (brasserie).

Le jumeau SFPP d'origine décrit trois équipements pilotes par leurs grandeurs
nominales (courant, résistance thermique, constante de temps). Les 17
équipements de la brasserie sont décrits autrement, par le cahier des scénarios :
une plage normale de température, un temps de montée, un planning. Ce module
reprend cette description, **la même que celle du simulateur thermique**
(outils/simulateur.py), et y ajoute les grandeurs qui accompagnent la chaleur :

    température attendue = plage basse + bande × (0,1 + 0,8 × charge), corrigée
    de l'ambiance, filtrée par l'inertie (temps de montée / 3)

  - MOT (moteurs, convoyeurs) : courant, vitesse, vibration en quatre bandes,
    palier ; défauts de roulement, désalignement, frottement (bourrage), surcharge ;
  - ARM (une phase d'armoire) : courant, tension, fumée ; mauvais contact,
    surcharge, déséquilibre ;
  - CHD (chaudières, pasteurisateur, cuve) : température interne, pression, CO,
    fumée ; brûleur bloqué, colmatage du filtre d'air, rupture de calorifuge,
    chauffe à vide ;
  - POM (pompes, groupe froid, compresseur) : courant, palier, vibration, pression,
    gaz ; défaut de refroidissement, fuite de fluide, marche à sec, roulement ;
  - RES (résistance de chauffe) : courant, fumée ; emballement, mauvais contact.

Un défaut ajoute une chaleur A × s(t) à la température attendue, où A est calé
sur l'écart entre la plage haute et le critère d'inflammation de l'équipement :
un défaut « vers le feu » finit par l'atteindre, les autres s'arrêtent avant.
Les mêmes fonctions servent à l'entraînement (campagnes du jumeau) et aux
capteurs virtuels en service (sfpp/capteurs_virtuels.py) : une seule physique.

Valeurs illustratives, ni seuils de sécurité ni mesures expérimentales.
"""

import math

import numpy as np
from scipy.signal import lfilter

PAS_S = 10

# Défauts et perturbations simulés par famille (types du cahier des scénarios).
DEFAUTS = {
    "MOT": ("defaut_roulement", "desalignement", "frottement", "surcharge_moteur"),
    "ARM": ("mauvais_contact", "surcharge", "desequilibre_phase"),
    "CHD": ("surchauffe_bruleur", "colmatage_filtre", "rupture_calorifuge", "chauffe_a_vide"),
    "POM": ("defaut_refroidissement", "fuite_fluide", "marche_a_sec", "defaut_roulement"),
    "RES": ("emballement_resistance", "mauvais_contact"),
}
PERTURBATIONS = {
    "MOT": ("demarrages", "vapeur", "poussiere", "maintenance"),
    "ARM": ("variation_charge", "maintenance", "vapeur"),
    "CHD": ("vapeur", "nettoyage", "maintenance"),
    "POM": ("demarrages", "nettoyage", "maintenance"),
    "RES": ("nettoyage", "maintenance"),
}
DUREES_DEFAUT_H = {
    "surchauffe_bruleur": (0.5, 2), "colmatage_filtre": (6, 30), "rupture_calorifuge": (1, 4),
    "chauffe_a_vide": (0.5, 2), "defaut_refroidissement": (2, 8), "fuite_fluide": (4, 24),
    "marche_a_sec": (0.5, 3), "emballement_resistance": (0.5, 2),
}
DUREES_PERTURBATION_MIN = {"nettoyage": (20, 90)}

# Inertie propre du défaut (minutes) : un brûleur bloqué chauffe vite, un roulement lentement.
TAU_DEFAUT_MIN = {
    "surchauffe_bruleur": 4, "chauffe_a_vide": 3, "marche_a_sec": 4, "rupture_calorifuge": 2,
    "emballement_resistance": 3, "frottement": 6, "mauvais_contact": 10,
}

# Grandeurs nominales par défaut, si la fiche ne les précise pas.
NOMINAL = {
    "MOT": {"courant_a": 25, "tension_v": 400, "vitesse_tr_min": 1480, "vibration_mm_s": 1.4},
    "ARM": {"courant_a": 250, "tension_v": 230},
    "CHD": {"pression_bar": 3.0, "co_ppm": 8},
    "POM": {"courant_a": 18, "vibration_mm_s": 1.8, "pression_bar": 4.0, "gaz_lie": 0.0},
    "RES": {"courant_a": 40},
}

# Capteurs d'une fiche, par famille : (grandeur, type, unité).
CAPTEURS = {
    "MOT": [("temperature_thermique", "camera_thermique", "°C"),
            ("temperature_palier", "pt100", "°C"), ("courant", "pince_courant", "A"),
            ("vitesse", "codeur", "tr/min"), ("vibration_rms", "accelerometre", "mm/s")],
    "ARM": [("temperature_thermique", "camera_thermique", "°C"), ("courant", "tore", "A"),
            ("tension", "transformateur_tension", "V"), ("fumee", "detecteur_fumee", "%/m")],
    "CHD": [("temperature_thermique", "camera_thermique", "°C"), ("temperature", "pt100", "°C"),
            ("pression", "capteur_pression", "bar"), ("co", "detecteur_co", "ppm"),
            ("fumee", "detecteur_fumee", "%/m")],
    "POM": [("temperature_thermique", "camera_thermique", "°C"),
            ("temperature_palier", "pt100", "°C"), ("courant", "pince_courant", "A"),
            ("vibration_rms", "accelerometre", "mm/s"), ("pression", "capteur_pression", "bar"),
            ("gaz", "detecteur_gaz", "%LIE")],
    "RES": [("temperature_thermique", "camera_thermique", "°C"), ("courant", "pince_courant", "A"),
            ("fumee", "detecteur_fumee", "%/m")],
}


def retard(x, tau_s, pas_s=PAS_S, initial=None):
    """Système du premier ordre (inertie thermique) : y' = (x - y) / tau."""
    x = np.asarray(x, dtype=float)
    a = math.exp(-pas_s / max(tau_s, pas_s))
    y0 = x[0] if initial is None else initial
    y, _ = lfilter([1 - a], [1, -a], x, zi=[a * y0])
    return y


def nominal(fiche):
    return {**NOMINAL[fiche["famille"]], **fiche.get("nominal", {})}


def seuil_feu(fiche):
    """Critère d'inflammation (°C) : déclaré dans la fiche, sinon déduit de la plage."""
    critere = fiche.get("critere_feu", {})
    if "seuil" in critere:
        return float(critere["seuil"])
    haute, bande = fiche["plage_haute"], fiche["plage_haute"] - fiche["plage_basse"]
    return float(max(fiche.get("seuil_urgence") or haute, haute) + max(40.0, bande))


def ambiance_zone(site, fiche, t_amb):
    """Ambiance de la zone de l'équipement, avec les zones particulières du site
    (même règle que le simulateur : base propre ou décalage)."""
    climat = site.climat
    particulier = climat.get("zones_particulieres", {}).get(str(fiche.get("zone")), {})
    t_amb = np.asarray(t_amb, dtype=float)
    if "base" in particulier:
        base, amplitude = climat.get("base", 28.0), climat.get("amplitude", 4.0) or 1.0
        t_amb = particulier["base"] + (t_amb - base) * particulier.get("amplitude", amplitude) / amplitude
    return t_amb + particulier.get("decalage", 0.0)


def temperature_attendue(site, fiche, marche, charge, t_amb_zone, initial=None):
    """Température normale de l'équipement, selon la règle du simulateur thermique."""
    marche = np.asarray(marche, dtype=float)
    charge = np.asarray(charge, dtype=float)
    basse, haute = fiche["plage_basse"], fiche["plage_haute"]
    cible = basse + (haute - basse) * (0.1 + 0.8 * charge / 100.0)
    particulier = site.climat.get("zones_particulieres", {}).get(str(fiche.get("zone")), {})
    if not particulier.get("base"):
        cible = cible + (t_amb_zone - 28.0) * 0.5
    if haute > float(np.mean(t_amb_zone)):
        cible = np.maximum(cible, t_amb_zone + 1.0)
    cible = np.where(marche > 0, cible, t_amb_zone)
    tau = fiche["temps_montee_min"] * 60 / 3.0
    return retard(cible, tau, initial=cible[0] if initial is None else initial)


def _amplitude(fiche, vers_feu):
    """Chaleur maximale d'un défaut : atteint le critère d'inflammation s'il va vers le feu."""
    ecart = seuil_feu(fiche) - fiche["plage_haute"]
    return ecart * (1.15 if vers_feu else 0.55)


def simuler(site, fiche, t, marche, charge, t_amb, hum_amb, defauts, perturbations, alea,
            ambiance_de_zone=False):
    """Grandeurs d'un équipement : (mesures, point chaud, charge effective).

    Chaque défaut porte sa sévérité s(t) (méthode s du Scenario du jumeau).
    « ambiance_de_zone » : t_amb est déjà l'ambiance de la zone (mesure en service).
    """
    famille = fiche["famille"]
    nom = nominal(fiche)
    n = len(t)
    t_amb_z = np.asarray(t_amb, dtype=float) if ambiance_de_zone else ambiance_zone(site, fiche, t_amb)
    marche = np.asarray(marche, dtype=float).copy()
    charge = np.asarray(charge, dtype=float) * (1 + retard(alea.normal(0, 0.05, n), 600))
    for p in perturbations:
        if p.type == "maintenance":
            marche = np.where(p.actif(t), 0.0, marche)
        if p.type == "variation_charge":
            charge = np.where(p.actif(t), charge * 1.3, charge)
    charge = np.clip(charge * marche, 0, 130)
    normale = temperature_attendue(site, fiche, marche, charge, t_amb_z)

    chaleur = np.zeros(n)
    effets = {"courant": np.ones(n), "vibration": np.zeros((4, n)), "pression": np.zeros(n),
              "co": np.zeros(n), "gaz": np.zeros(n), "tension": np.ones(n), "vitesse": np.ones(n)}
    for d in defauts:
        s = d.s(t)
        tau = TAU_DEFAUT_MIN.get(d.type, fiche["temps_montee_min"] / 3.0) * 60
        # au-delà de 2, l'équipement est en feu puis à l'arrêt : la valeur n'a plus de sens
        chaleur = chaleur + retard(_amplitude(fiche, d.vers_feu) * np.minimum(s, 2.0), tau)
        if d.type in ("defaut_roulement",):
            effets["vibration"][3] += 3.0 * np.sqrt(s)
            effets["vibration"][2] += 6.0 * s ** 2
            effets["courant"] *= 1 + 0.03 * s
        elif d.type == "desalignement":
            effets["vibration"][0] += 4.0 * s
            effets["vibration"][1] += 1.0 * s
            effets["courant"] *= 1 + 0.05 * s
        elif d.type == "frottement":
            effets["vibration"][1] += 3.0 * s
            effets["courant"] *= 1 + 0.25 * s
            effets["vitesse"] *= 1 - 0.04 * s
        elif d.type in ("surcharge_moteur", "surcharge"):
            effets["courant"] *= 1 + 0.7 * s
        elif d.type == "mauvais_contact":
            effets["tension"] *= 1 - 0.02 * s
            effets["courant"] *= 1 + 0.05 * s
        elif d.type == "desequilibre_phase":
            effets["courant"] *= 1 + 0.45 * s
            effets["tension"] *= 1 - 0.03 * s
        elif d.type == "surchauffe_bruleur":
            effets["pression"] += 2.5 * s
        elif d.type == "colmatage_filtre":
            effets["co"] += 120 * s ** 1.5
        elif d.type == "rupture_calorifuge":
            effets["co"] += 15 * s
        elif d.type == "chauffe_a_vide":
            effets["pression"] -= 1.5 * np.minimum(s, 1)
        elif d.type == "defaut_refroidissement":
            effets["courant"] *= 1 + 0.15 * s
            effets["pression"] += 1.5 * s
        elif d.type == "fuite_fluide":
            effets["gaz"] += 35 * np.minimum(s, 1.2)
            effets["pression"] -= 2.0 * np.minimum(s, 1)
        elif d.type == "marche_a_sec":
            effets["pression"] -= 3.0 * np.minimum(s, 1)
            effets["courant"] *= 1 - 0.3 * np.minimum(s, 1)
            effets["vibration"][2] += 3.0 * s
        elif d.type == "emballement_resistance":
            effets["courant"] *= 1 + 0.3 * s
    point_chaud = normale + chaleur

    camera = point_chaud.copy()
    for p in perturbations:
        actif = p.actif(t)
        if p.type == "vapeur":
            camera = np.where(actif, camera + 20, camera)
        if p.type == "nettoyage":
            camera = np.where(actif, camera + 12, camera)
            effets["pression"] = np.where(actif, effets["pression"] + 0.8, effets["pression"])
    mesures = {"temperature_thermique": camera + alea.normal(0, 0.6, n)}

    regime = charge / 100.0
    if famille in ("MOT", "POM", "RES", "ARM"):
        i_nom = nom["courant_a"]
        base = (0.35 + 0.65 * regime) if famille in ("MOT", "POM") else regime
        courant = i_nom * base * marche * effets["courant"]
        for p in perturbations:
            if p.type == "demarrages":
                cycle = ((t - p.debut_s) % 600) < 20
                courant = np.where(p.actif(t) & cycle & (marche > 0), courant + 5 * i_nom, courant)
        mesures["courant"] = np.maximum(courant * (1 + alea.normal(0, 0.01, n)), 0)
    if famille in ("MOT", "POM"):
        bandes = np.array([0.7, 0.8, 0.4, 0.15])[:, None] * nom["vibration_mm_s"] * marche
        bandes = bandes + effets["vibration"] * marche
        for p in perturbations:
            if p.type == "poussiere":
                bandes = np.where(p.actif(t), bandes * (1 + alea.uniform(0, 0.6, n)), bandes)
        bandes = np.abs(bandes * (1 + alea.normal(0, 0.05, n)))
        mesures["vibration_rms"] = np.sqrt((bandes ** 2).sum(axis=0))
        for k in range(4):
            mesures[f"vib_bande_{k + 1}"] = bandes[k]
        # le palier suit la chaleur du défaut, l'équipement en marche le réchauffe
        mesures["temperature_palier"] = (t_amb_z + 0.6 * (point_chaud - t_amb_z)
                                         + alea.normal(0, 0.1, n))
    if famille == "MOT":
        mesures["vitesse"] = (nom["vitesse_tr_min"] * marche * (1 - 0.02 * regime) * effets["vitesse"]
                              + alea.normal(0, 2.0, n) * marche)
    if famille == "ARM":
        mesures["tension"] = nom["tension_v"] * effets["tension"] + alea.normal(0, 0.6, n)
    if famille == "CHD":
        mesures["temperature"] = retard(point_chaud, 120) + alea.normal(0, 0.1, n)
        pression = nom["pression_bar"] * marche * (0.6 + 0.4 * regime) + effets["pression"] * marche
        mesures["pression"] = np.maximum(pression + alea.normal(0, 0.03, n), 0)
        mesures["co"] = np.maximum(nom["co_ppm"] * marche + effets["co"] + alea.normal(0, 0.8, n), 0)
    if famille == "POM":
        pression = nom["pression_bar"] * marche * (0.5 + 0.5 * regime) + effets["pression"] * marche
        mesures["pression"] = np.maximum(pression + alea.normal(0, 0.03, n), 0)
        mesures["gaz"] = np.maximum(nom["gaz_lie"] + effets["gaz"] + alea.normal(0, 0.2, n), 0)
    if famille in ("ARM", "CHD", "RES"):
        mesures["fumee"] = np.zeros(n)
    return mesures, point_chaud, charge


def capteurs(fiche):
    """Liste des capteurs (format des fiches de site) d'un équipement, selon sa famille."""
    return [{"id": f"{fiche['id']}-{i + 1:02d}", "grandeur": g, "unite": u, "type": ty,
             "protocole": "mqtt", "frequence_hz": 0.1}
            for i, (g, ty, u) in enumerate(CAPTEURS[fiche["famille"]])]
