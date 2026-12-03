"""Seuils d'alerte déduits d'un objectif de fausses alertes (I-01).

Aujourd'hui, un score de 3 ouvre une surveillance, partout et toujours. Ce
nombre ne dit rien à un responsable sécurité. Ici, il fixe l'objectif dans sa
langue — « au plus une fausse alerte par semaine et par zone » — et les seuils
en découlent, zone par zone.

Méthode : un quantile conforme pondéré, calculé sur des épisodes.

  1. Le détecteur parcourt une période saine jamais vue à l'apprentissage (la
     fin du lot A). On en tire le score « confirmé » : le minimum du score sur
     la durée de confirmation, car une alerte n'existe que si le score tient.
  2. Les dépassements proches (moins de 5 min d'écart, l'hystérésis) forment
     un seul épisode, résumé par son pic. Compter des épisodes, et non des
     mesures, répond à la réserve principale : deux mesures successives ne
     sont pas indépendantes, deux épisodes séparés le sont bien davantage.
  3. Chaque pic reçoit un poids qui décroît avec son ancienneté (demi-vie de
     30 jours) : la variante adaptative des méthodes conformes, qui suit un
     équipement dont le comportement évolue. Une demi-vie plus courte que la
     période de calibrage réduirait la « durée utile » sous la semaine, et
     l'objectif deviendrait inatteignable par construction.
  4. Le seuil est le plus petit pic q tel que le taux estimé de dépassement,
     (somme des poids des pics > q + 1) / durée pondérée en semaines, reste
     sous l'objectif. Le « + 1 » est la correction des méthodes conformes :
     il compte la prochaine période, encore inconnue, comme un dépassement
     possible, ce qui rend l'estimation prudente sur un petit échantillon.

Garde-fous : jamais sous 1,5 (le bruit ordinaire déclencherait), jamais
au-dessus de 4,5 pour la surveillance (on perdrait la détection) ; dans ce
dernier cas l'objectif est déclaré inatteignable plutôt que tenu en silence.
Si la période de calibrage est trop courte pour juger l'objectif, les seuils
d'origine sont conservés et la zone est signalée « calibrage insuffisant » :
mieux vaut un seuil connu qu'un seuil tiré de rien.

Bibliothèque standard seulement : le calcul tourne aussi sur le boîtier.
"""

import math
from collections import deque

from ia.detection import CONFIRMATION_S, DUREE_SORTIE_S, SEUILS_ENTREE

OBJECTIF_PAR_DEFAUT = 1.0          # fausses alertes par semaine et par zone
DEMI_VIE_S = 30 * 86400
BASE_EPISODE = 1.0                 # un score de 1 = l'écart sain le plus fort
PLANCHER = 1.5
PLAFOND = 4.5
SEMAINE_S = 7 * 86400
REFERENCE = SEUILS_ENTREE["surveillance"]


def scores_confirmes(secondes, scores, confirmation_s=CONFIRMATION_S["surveillance"]):
    """Minimum glissant du score sur la durée de confirmation.

    Une alerte de surveillance n'existe que si le score reste au-dessus du seuil
    pendant toute cette durée : c'est donc ce minimum qu'il faut comparer au seuil.
    """
    resultat, fenetre = [], deque()          # (secondes, score), scores croissants
    for t, s in zip(secondes, scores):
        while fenetre and fenetre[-1][1] >= s:
            fenetre.pop()
        fenetre.append((t, s))
        while fenetre[0][0] < t - confirmation_s:
            fenetre.popleft()
        # tant que la fenêtre ne couvre pas toute la durée, rien n'est confirmé
        couvert = t - confirmation_s >= (secondes[0] if secondes else t)
        resultat.append(fenetre[0][1] if couvert else 0.0)
    return resultat


def pics(secondes, confirmes, base=BASE_EPISODE, fusion_s=DUREE_SORTIE_S):
    """Épisodes où le score confirmé dépasse la base ; renvoie [(début, pic)]."""
    episodes = []
    debut = pic = fin = None
    for t, s in zip(secondes, confirmes):
        if s >= base:
            if debut is not None and t - fin <= fusion_s:
                pic, fin = max(pic, s), t
            else:
                if debut is not None:
                    episodes.append((debut, pic))
                debut, pic, fin = t, s, t
    if debut is not None:
        episodes.append((debut, pic))
    return episodes


def duree_ponderee_s(duree_s, demi_vie_s=DEMI_VIE_S):
    """Intégrale des poids exp(-a·âge) sur la période : la « durée utile »."""
    a = math.log(2) / demi_vie_s
    return (1 - math.exp(-a * duree_s)) / a


def seuil_conforme(pics_dates, fin_s, duree_s, objectif_semaine=OBJECTIF_PAR_DEFAUT,
                   demi_vie_s=DEMI_VIE_S):
    """Plus petit seuil dont le taux de dépassement estimé tient l'objectif.

    pics_dates : [(instant du pic en secondes, valeur du pic)]
    fin_s      : fin de la période de calibrage (l'âge se mesure depuis elle)
    Renvoie (seuil, taux estimé par semaine).
    """
    a = math.log(2) / demi_vie_s
    semaines = duree_ponderee_s(duree_s, demi_vie_s) / SEMAINE_S
    if semaines <= 0:
        return math.inf, math.inf
    ponderes = sorted(((v, math.exp(-a * max(fin_s - t, 0.0))) for t, v in pics_dates),
                      reverse=True)
    # candidats : la base, puis chaque pic (un seuil juste au-dessus du pic l'exclut)
    au_dessus = 0.0
    candidats = [(BASE_EPISODE, sum(w for _, w in ponderes))]
    for valeur, poids in ponderes:
        candidats.append((valeur, au_dessus))
        au_dessus += poids
    # du plus bas au plus haut : le premier qui tient l'objectif
    for seuil, poids_au_dessus in sorted(candidats):
        taux = (poids_au_dessus + 1.0) / semaines
        if taux <= objectif_semaine:
            return seuil, taux
    return math.inf, 1.0 / semaines


def calibrer_zones(series, zone_de, duree_s, objectif_semaine=OBJECTIF_PAR_DEFAUT,
                   demi_vie_s=DEMI_VIE_S):
    """Seuils par zone.

    series   : {equipement: (secondes, scores)} sur la période saine de calibrage,
               secondes croissantes, même origine pour tous les équipements
    zone_de  : fonction équipement -> zone
    duree_s  : durée de la période de calibrage
    """
    par_zone = {}
    fin = max((s[-1] for s, _ in series.values() if len(s)), default=0.0)
    for equipement, (secondes, scores) in series.items():
        secondes, scores = list(secondes), list(scores)
        if not secondes:
            continue
        zone = zone_de(equipement)
        fiche = par_zone.setdefault(zone, {"pics": [], "equipements": []})
        fiche["equipements"].append(equipement)
        fiche["pics"] += pics(secondes, scores_confirmes(secondes, scores))

    resultat = {}
    for zone, fiche in par_zone.items():
        brut, taux = seuil_conforme(fiche["pics"], fin, duree_s, objectif_semaine, demi_vie_s)
        statut = "tenu"
        if brut is math.inf:
            statut, retenu = "calibrage_insuffisant", REFERENCE
        elif brut > PLAFOND:
            statut, retenu = "inatteignable", PLAFOND
        else:
            # un peu au-dessus du pic exclu : le pic lui-même ne doit plus déclencher
            retenu = max(brut * 1.02, PLANCHER)
        resultat[str(zone)] = {
            "surveillance": round(retenu, 3),
            "facteur": round(retenu / REFERENCE, 4),
            "objectif_semaine": objectif_semaine,
            "taux_estime_semaine": None if math.isinf(taux) else round(taux, 3),
            "episodes_calibrage": len(fiche["pics"]),
            "equipements": sorted(fiche["equipements"]),
            "duree_jours": round(duree_s / 86400, 2),
            "statut": statut,
        }
    return resultat


def facteur_de(seuils, zone):
    """Facteur appliqué à tous les seuils d'une zone (1 si non calibrée)."""
    fiche = (seuils or {}).get(str(zone))
    return float(fiche["facteur"]) if fiche else 1.0
