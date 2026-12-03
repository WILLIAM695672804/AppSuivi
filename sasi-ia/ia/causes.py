"""Cause probable d'un échauffement, par rapprochement de signatures (I-02).

« Anomalie » ne dit pas au technicien quoi chercher. Ici, la forme de la
montée est rapprochée d'une bibliothèque de signatures de défaillance, à la
manière des systèmes de surveillance par similarité (SmartSignal) : une
friction de roulement accélère, une rupture de calorifuge bondit puis se
stabilise, un point chaud de phase s'installe en quelques heures.

Pour chaque signature plausible pour la famille de l'équipement :
  1. sa forme théorique est retardée par l'inertie thermique de l'équipement
     (premier ordre, constante = temps de montée / 3) ;
  2. son intensité est ajustée par moindres carrés sur l'écart observé
     (mesure − température attendue), pour plusieurs dates de début possibles,
     car le début réel précède toujours le moment où l'écart devient visible ;
  3. l'erreur résiduelle, rapportée à l'amplitude, mesure la ressemblance ;
     une intensité invraisemblable pour ce type (une « dérive lente » de 100 °C
     par heure) est pénalisée.
Les ressemblances deviennent des probabilités ; sous 40 %, la cause est dite
« indéterminée » plutôt qu'affirmée.

Limite, à ne pas taire : la bibliothèque reprend les signatures du simulateur.
Juger la classification sur des données simulées mesure donc sa cohérence, pas
sa justesse sur le terrain. Les causes confirmées par les techniciens à la
clôture (« cause constatée ») sont conservées pour la recalibrer.

Python pur : tourne aussi sur le boîtier.
"""

import math

SEUIL_INDETERMINE = 0.40
# Deux signatures dont l'erreur de forme diffère de moins de 1 % de l'amplitude
# sont indiscernables : la vraisemblance de l'intensité seule les départagerait.
# C'est le cas d'une surchauffe de brûleur (montée en 20 min) et d'une rupture de
# calorifuge (2 min) vues à travers 17 min d'inertie de chaudière : on le dit.
ECART_INDISCERNABLE = 0.01
TEMPERATURE_SOFTMAX = 0.06      # écart d'erreur relative qui divise la vraisemblance par e
DISPERSION_INTENSITE = 0.8      # tolérance sur l'intensité, en logarithme népérien
FENETRE_MAX_S = 12 * 3600
TEMPERATURE_FROID = 10.0

# ---------------------------------------------------------------- bibliothèque
# forme(heures, intensité) en °C ; « typique » = intensité attendue, en fonction
# de l'amplitude de la plage normale (même règle que outils/scenarios.py).
BIBLIOTHEQUE = {
    "derive_lente": {
        "libelle": "Dérive lente : usure, encrassement ou surcharge progressive",
        "forme": lambda h: h,
        "action": "Contrôler la charge, la lubrification et la propreté des surfaces d'échange.",
    },
    "montee_brutale": {
        "libelle": "Montée brutale : blocage, surcharge soudaine ou défaut électrique",
        "forme": lambda h: 60.0 * h,
        "action": "Arrêter et rechercher un blocage ou un court-circuit ; ne pas redémarrer sans contrôle.",
    },
    "point_chaud_phase": {
        "libelle": "Point chaud sur une phase : connexion desserrée ou déséquilibre",
        "forme": lambda h: min(h / 6.0, 1.0),
        "action": "Resserrer les connexions de la phase concernée et contrôler l'équilibre des charges.",
    },
    "chauffe_a_vide": {
        "libelle": "Chauffe à vide : résistance sans liquide à refroidir",
        "forme": lambda h: 60.0 * h, "emballement": True,
        "action": "Couper la chauffe immédiatement et vérifier le niveau de liquide.",
    },
    "defaut_refroidissement": {
        "libelle": "Défaut de refroidissement : ventilation, circulation ou échangeur",
        "forme": lambda h: 1.0,
        "action": "Vérifier la ventilation, la circulation du fluide et l'état de l'échangeur.",
    },
    "derive_froid": {
        "libelle": "Perte de froid : le groupe ne tient plus sa consigne",
        "forme": lambda h: h,
        "action": "Contrôler le compresseur, la charge en fluide et le circuit de glycol.",
    },
    "colmatage_filtre": {
        "libelle": "Colmatage de filtre : moins d'air, moins de refroidissement",
        "forme": lambda h: h ** 1.6,
        "action": "Contrôler et remplacer le filtre d'air comburant.",
    },
    "surchauffe_bruleur": {
        "libelle": "Surchauffe du brûleur : régulation bloquée en position haute",
        "forme": lambda h: min(h * 60.0 / 20.0, 1.0),
        "action": "Vérifier la régulation du brûleur ; couper si la montée se poursuit.",
    },
    "rupture_calorifuge": {
        "libelle": "Rupture du calorifuge ou d'un joint : la paroi perd son isolation",
        "forme": lambda h: 1.0 if h * 60.0 > 2 else h * 30.0,
        "action": "Inspecter la paroi et les joints ; rechercher une fuite ou de la fumée.",
    },
    "friction_roulement": {
        "libelle": "Friction de roulement : la chaleur aggrave l'usure qui la produit",
        "forme": lambda h: h ** 2.2,
        "action": "Contrôler les roulements et la lubrification ; prévoir le remplacement.",
    },
}

# Signatures plausibles par famille, avec leur intensité type : part de la
# plage normale et plancher physique en °C (même règle que outils/scenarios.py,
# vérifiée par un test de contrat). Un défaut de refroidissement n'a pas la
# même ampleur sur une chaudière et sur une pompe.
PAR_FAMILLE = {
    "MOT": {"derive_lente": (0.20, 6.0), "friction_roulement": (0.08, 2.5),
            "montee_brutale": (0.06, 1.5)},
    "CHD": {"colmatage_filtre": (0.02, 1.5), "surchauffe_bruleur": (0.45, 25.0),
            "rupture_calorifuge": (0.25, 15.0), "defaut_refroidissement": (0.15, 10.0)},
    "ARM": {"point_chaud_phase": (0.70, 12.0)},
    "POM": {"defaut_refroidissement": (0.40, 10.0), "friction_roulement": (0.10, 2.5),
            "derive_lente": (0.25, 6.0)},
    "RES": {"chauffe_a_vide": (0.40, 20.0)},
}
FROID = {"derive_froid": (0.02, 1.5)}


def _repertoire(fiche):
    if fiche.get("plage_haute", 100) < TEMPERATURE_FROID:
        return FROID
    return PAR_FAMILLE.get(fiche.get("famille")) or {t: (0.2, 5.0) for t in BIBLIOTHEQUE}


def candidats(fiche):
    """Signatures plausibles pour un équipement du site."""
    return tuple(_repertoire(fiche))


def intensite_typique(type_panne, fiche):
    part, plancher = _repertoire(fiche).get(type_panne, (0.2, 5.0))
    amplitude = max(fiche.get("plage_haute", 50) - fiche.get("plage_basse", 20), 5)
    return max(amplitude * part, plancher)


# ---------------------------------------------------------------- ajustement
def _gabarit(type_panne, instants, debut, tau_s):
    """Forme du type, à intensité 1, retardée par l'inertie thermique."""
    forme = BIBLIOTHEQUE[type_panne]["forme"]
    if BIBLIOTHEQUE[type_panne].get("emballement"):
        tau_s = 60.0
    valeurs, courant, precedent = [], 0.0, None
    for t in instants:
        cible = forme(max(t - debut, 0.0) / 3600.0) if t >= debut else 0.0
        if precedent is not None:
            courant += (cible - courant) * (1 - math.exp(-max(t - precedent, 0.0) / tau_s))
        precedent = t
        valeurs.append(courant)
    return valeurs


def _ajuster(type_panne, instants, ecarts, debut, tau_s):
    gabarit = _gabarit(type_panne, instants, debut, tau_s)
    norme = sum(g * g for g in gabarit)
    if norme <= 0:
        return None, math.inf
    intensite = sum(g * e for g, e in zip(gabarit, ecarts)) / norme
    if intensite <= 0:
        return None, math.inf
    residu = math.sqrt(sum((e - intensite * g) ** 2 for g, e in zip(gabarit, ecarts))
                       / len(ecarts))
    return intensite, residu


def debut_visible(instants, ecarts, part=0.15):
    """Dernier instant où l'écart était encore sous 15 % de sa valeur actuelle."""
    pic = max(ecarts)
    for t, e in zip(reversed(instants), reversed(ecarts)):
        if e < part * pic:
            return t
    return instants[0]


def classer(instants, ecarts, fiche, temps_montee_min=30):
    """Cause probable d'un échauffement en cours.

    instants : secondes croissantes ; ecarts : mesure − attendue (biais retiré)
    fiche    : fiche de l'équipement (famille, plage)
    Renvoie {"type", "libelle", "probabilite", "action", "causes": [...]} ou None.
    """
    points = [(t, e) for t, e in zip(instants, ecarts) if instants[-1] - t <= FENETRE_MAX_S]
    if len(points) < 5:
        return None
    instants = [t for t, _ in points]
    ecarts = [e for _, e in points]
    amplitude = max(ecarts)
    if amplitude <= 0:
        return None
    tau_s = max(temps_montee_min * 60.0 / 3.0, 60.0)
    visible = debut_visible(instants, ecarts)
    duree_visible = max(instants[-1] - visible, 60.0)
    debuts = [visible - k * duree_visible for k in (0.0, 0.25, 0.5, 1.0, 2.0)]

    scores = []
    for type_panne in candidats(fiche):
        meilleur = None
        for debut in debuts:
            intensite, residu = _ajuster(type_panne, instants, ecarts, debut, tau_s)
            if intensite is None:
                continue
            relatif = residu / amplitude
            ecart_log = math.log(intensite / intensite_typique(type_panne, fiche))
            penalite = (ecart_log / DISPERSION_INTENSITE) ** 2 / 2.0
            note = -relatif / TEMPERATURE_SOFTMAX - penalite
            if meilleur is None or note > meilleur[0]:
                meilleur = (note, relatif, intensite)
        if meilleur is not None:
            scores.append((type_panne, *meilleur))
    if not scores:
        return None

    plus_haut = max(s[1] for s in scores)
    poids = {t: math.exp(note - plus_haut) for t, note, _, _ in scores}
    total = sum(poids.values())
    classement = sorted(((t, poids[t] / total, relatif, intensite)
                         for t, _, relatif, intensite in scores), key=lambda x: -x[1])
    premier, probabilite, erreur_premier = classement[0][0], classement[0][1], classement[0][2]
    detail = [{"type": t, "libelle": BIBLIOTHEQUE[t]["libelle"],
               "probabilite": round(p, 3), "erreur_relative": round(r, 3)}
              for t, p, r, _ in classement]
    rivaux = [t for t, _, r, _ in classement[1:]
              if abs(r - erreur_premier) < ECART_INDISCERNABLE]
    if rivaux:
        groupe = [premier] + rivaux
        noms = [BIBLIOTHEQUE[t]["libelle"].split(" :")[0].lower() for t in groupe]
        actions = list(dict.fromkeys(BIBLIOTHEQUE[t]["action"] for t in groupe))
        return {
            "type": "ambigue", "candidats": groupe,
            "libelle": "Causes indiscernables à ce stade : " + " ou ".join(noms),
            "probabilite": round(sum(poids[t] for t in groupe) / total, 3),
            "action": " Sinon : ".join(actions),
            "causes": detail,
        }
    determine = probabilite >= SEUIL_INDETERMINE
    return {
        "type": premier if determine else "indeterminee",
        "libelle": (BIBLIOTHEQUE[premier]["libelle"] if determine
                    else "Cause indéterminée : plusieurs signatures se ressemblent"),
        "probabilite": round(probabilite, 3),
        "action": BIBLIOTHEQUE[premier]["action"] if determine else None,
        "causes": detail,
    }


def phrase(resultat):
    """« Friction de roulement probable (72 %). » pour la raison de l'alerte."""
    if not resultat:
        return None
    if resultat["type"] in ("indeterminee", "ambigue"):
        return resultat["libelle"] + "."
    nom = resultat["libelle"].split(" :")[0]
    return f"{nom} probable ({round(100 * resultat['probabilite'])} %)."
