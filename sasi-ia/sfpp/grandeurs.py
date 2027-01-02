"""Catalogue des grandeurs physiques mesurées (niveau 1) et classes d'étiquetage.

Chaque grandeur a une unité et une fréquence d'acquisition indicative, tirées du
tableau « Fréquences d'acquisition initiales proposées » du document SFPP. Ce
sont des paramètres de conception, à ajuster après les essais.
"""

GRANDEURS = {
    # grandeur: (libellé, unité, fréquence indicative en Hz (min, max))
    "temperature": ("Température (PT100)", "°C", (1, 5)),
    "temperature_palier": ("Température de palier (PT100)", "°C", (1, 5)),
    "temperature_thermique": ("Température maximale (caméra thermique)", "°C", (1, 10)),
    "temperature_haut": ("Température interne, haut du silo", "°C", (0.1, 1)),
    "temperature_milieu": ("Température interne, milieu du silo", "°C", (0.1, 1)),
    "temperature_bas": ("Température interne, bas du silo", "°C", (0.1, 1)),
    "courant": ("Courant", "A", (1, 10)),
    "courant_l1": ("Courant phase 1", "A", (1, 10)),
    "courant_l2": ("Courant phase 2", "A", (1, 10)),
    "courant_l3": ("Courant phase 3", "A", (1, 10)),
    "tension_l1": ("Tension phase 1", "V", (1, 10)),
    "tension_l2": ("Tension phase 2", "V", (1, 10)),
    "tension_l3": ("Tension phase 3", "V", (1, 10)),
    "tension": ("Tension", "V", (1, 10)),
    "vibration_rms": ("Vibration, valeur efficace", "mm/s", (1000, 25600)),
    "vib_bande_1": ("Vibration 10–30 Hz (balourd, désalignement)", "mm/s", (1000, 25600)),
    "vib_bande_2": ("Vibration 30–200 Hz (transmission, frottement)", "mm/s", (1000, 25600)),
    "vib_bande_3": ("Vibration 200–2 000 Hz (roulement)", "mm/s", (1000, 25600)),
    "vib_bande_4": ("Vibration 2–10 kHz (chocs de roulement)", "mm/s", (1000, 25600)),
    "vitesse": ("Vitesse de rotation", "tr/min", (1, 10)),
    "co": ("Monoxyde de carbone", "ppm", (0.1, 1)),
    "gaz": ("Gaz combustible", "%LIE", (0.1, 1)),
    "humidite": ("Humidité", "%", (0.1, 1)),
    "pression": ("Pression", "bar", (1, 10)),
    "fumee": ("Fumée (détecteur certifié)", "%/m", (0.1, 1)),
}

CONTEXTE = ("charge", "etat", "t_ambiante", "humidite_ambiante")

# Classes d'étiquetage (tableau « Étiquetage des événements »).
CLASSES = {
    "C0": ("Normal", "Aucun signe anormal"),
    "C1": ("Anomalie", "Dérive physique détectée"),
    "C2": ("Précurseur potentiel",
           "Combinaison de dérives susceptible de conduire à un départ de feu"),
    "C3": ("Événement confirmé", "Départ de feu ou inflammation documentée"),
    "C4": ("Non-incendie / perturbation", "Vapeur, poussière, charge variable, maintenance, etc."),
}

# Classes du classifieur de risque (tableau du modèle Adaptive Random Forest).
CLASSES_RISQUE = {
    "C0": "Fonctionnement normal",
    "C1": "Dérive anormale",
    "C2": "Risque précurseur élevé",
    "C3": "Situation dangereuse nécessitant une intervention",
}

HORIZONS_MIN = (5, 15, 30)


def unite(grandeur):
    return GRANDEURS.get(grandeur, ("", "", None))[1]


def grandeurs_de(fiche):
    """Grandeurs mesurées sur un équipement, d'après ses capteurs déclarés."""
    vues = [c["grandeur"] for c in fiche.get("capteurs", [])]
    if "vibration_rms" in vues:
        vues += ["vib_bande_1", "vib_bande_2", "vib_bande_3", "vib_bande_4"]
    return list(dict.fromkeys(vues))
