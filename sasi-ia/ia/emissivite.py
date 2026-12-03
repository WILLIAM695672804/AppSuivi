"""Émissivité des surfaces et fiabilité de la mesure thermique (I-06).

Une caméra thermique mesure un rayonnement, pas une température. Sur une
surface mate (peinture, ruban), presque tout ce rayonnement vient de l'objet :
la mesure est bonne. Sur de l'inox brillant, l'essentiel est le reflet de ce
qui entoure l'objet : la caméra « voit » le mur d'en face. Fluke le résume :
la plupart des métaux nus ne se mesurent pas correctement, quelle que soit la
caméra ; un ruban mat (émissivité 0,95) ramène la précision à ±2 °C.

Correction appliquée (loi de Stefan-Boltzmann, températures en kelvins) :

    rayonnement reçu  W = ε_cam·T_cam⁴ + (1 − ε_cam)·T_refl⁴
    température vraie T = ((W − (1 − ε)·T_refl⁴) / ε)^¼

T_cam est la température donnée par la caméra réglée sur ε_cam (1 par
défaut), ε l'émissivité de la surface, T_refl la température réfléchie
(l'ambiance de la zone, à défaut). C'est une approximation : la correction
exacte dépend de la bande spectrale de la caméra (8–14 µm le plus souvent).

En dessous d'une émissivité de 0,6, même corrigée, la mesure reste peu fiable :
l'alerte est plafonnée à « surveillance », sauf seuil fixe d'urgence.

Champs facultatifs d'un équipement dans sites/<site>.json :
    "surface": "inox_brillant" | "metal_oxyde" | "peint" | "ruban_mat" | …
    "emissivite": 0.95            (prioritaire sur la valeur type de la surface)
    "emissivite_camera": 1.0      (réglage de la caméra pour cette zone)
Sans ces champs, rien n'est corrigé : la mesure est prise telle quelle.
"""

KELVIN = 273.15
SEUIL_FIABILITE = 0.6

# Valeurs types (ordre de grandeur, à remplacer par une mesure sur site).
EMISSIVITES_TYPES = {
    "inox_brillant": 0.15,
    "aluminium_poli": 0.05,
    "metal_oxyde": 0.80,
    "fonte": 0.80,
    "peint": 0.93,
    "ruban_mat": 0.95,
    "plastique": 0.93,
    "beton": 0.92,
    "calorifuge_toile": 0.90,
}


def emissivite_de(fiche):
    """Émissivité d'un équipement : valeur déclarée, sinon valeur type, sinon None."""
    if fiche.get("emissivite") is not None:
        return float(fiche["emissivite"])
    surface = fiche.get("surface")
    return EMISSIVITES_TYPES.get(surface) if surface else None


def corriger(t_mesuree, emissivite, t_reflechie, emissivite_camera=1.0):
    """Température corrigée, en °C. Renvoie la mesure telle quelle si rien n'est connu."""
    if emissivite is None or t_mesuree is None:
        return t_mesuree
    if not 0.0 < emissivite <= 1.0:
        raise ValueError(f"Émissivité hors de ]0 ; 1] : {emissivite}")
    t_refl = (t_reflechie if t_reflechie is not None else 25.0) + KELVIN
    t_cam = t_mesuree + KELVIN
    rayonnement = emissivite_camera * t_cam ** 4 + (1 - emissivite_camera) * t_refl ** 4
    propre = (rayonnement - (1 - emissivite) * t_refl ** 4) / emissivite
    if propre <= 0:
        return t_mesuree             # reflet plus chaud que l'objet : on ne corrige pas
    return propre ** 0.25 - KELVIN


def fiabilite(fiche):
    """Qualifie la mesure d'un équipement : {fiable, emissivite, motif}."""
    emissivite = emissivite_de(fiche)
    if emissivite is None:
        return {"fiable": True, "emissivite": None, "motif": None}
    if emissivite < SEUIL_FIABILITE:
        surface = fiche.get("surface") or "surface"
        return {"fiable": False, "emissivite": emissivite,
                "motif": (f"Mesure peu fiable : {surface.replace('_', ' ')} "
                          f"(émissivité {emissivite:.2f}). Coller une pastille mate "
                          "ou un ruban sur la zone visée.")}
    return {"fiable": True, "emissivite": emissivite, "motif": None}


def corriger_mesure(fiche, t_mesuree, t_ambiante=None):
    """Raccourci : (température corrigée, fiabilité) pour un équipement du site."""
    qualite = fiabilite(fiche)
    t = corriger(t_mesuree, qualite["emissivite"],
                 fiche.get("t_reflechie", t_ambiante),
                 float(fiche.get("emissivite_camera", 1.0)))
    return t, qualite
