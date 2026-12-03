"""Protocole expérimental de validation (phases 4 et 5 du document SFPP).

Découpage : par campagne d'essais, dans l'ordre chronologique — 60 %
entraînement, 20 % validation, 20 % test indépendant. Les observations d'un
même incident ne sont jamais réparties entre deux ensembles (fuite de données).

Indicateurs (tableau « Phase 5 ») :
  - sensibilité (recall), précision, F1 ;
  - faux positifs par période (par équipement et par semaine) ;
  - délai d'anticipation (lead time) : entre la première alerte et l'événement ;
  - PR-AUC : qualité de classification, classes déséquilibrées ;
  - score de Brier : qualité des probabilités ;
  - disponibilité : part du temps où le système produit une prédiction.

Objectifs de recherche proposés par le document (ce ne sont pas des seuils
normatifs) : sensibilité ≥ 95 %, précision ≥ 85 %, F1 ≥ 90 %, disponibilité
≥ 99 %.
"""

import numpy as np

OBJECTIFS = {"sensibilite": 0.95, "precision": 0.85, "f1": 0.90, "disponibilite": 0.99}
PARTS = (0.6, 0.2, 0.2)


def decouper(campagnes, parts=PARTS):
    """Campagnes (triées par date) → (entraînement, validation, test)."""
    campagnes = list(campagnes)
    n = len(campagnes)
    if n < 3:
        raise ValueError("Au moins trois campagnes : une par ensemble.")
    n_val = max(1, round(n * parts[1]))
    n_test = max(1, round(n * parts[2]))
    n_train = n - n_val - n_test
    if n_train < 1:
        raise ValueError("Pas assez de campagnes pour l'entraînement.")
    return campagnes[:n_train], campagnes[n_train:n_train + n_val], campagnes[n_train + n_val:]


def classification(y, score, seuil):
    """Sensibilité, précision, F1 au seuil donné."""
    y = np.asarray(y).astype(bool)
    alerte = np.asarray(score) >= seuil
    vp = int((alerte & y).sum())
    fp = int((alerte & ~y).sum())
    fn = int((~alerte & y).sum())
    sensibilite = vp / (vp + fn) if vp + fn else 0.0
    precision = vp / (vp + fp) if vp + fp else 0.0
    f1 = 2 * sensibilite * precision / (sensibilite + precision) if sensibilite + precision else 0.0
    return {"sensibilite": sensibilite, "precision": precision, "f1": f1,
            "vrais_positifs": vp, "faux_positifs": fp, "faux_negatifs": fn}


def pr_auc(y, score):
    from sklearn.metrics import average_precision_score
    y = np.asarray(y)
    return float(average_precision_score(y, score)) if y.any() else float("nan")


def brier(y, probabilite):
    return float(np.mean((np.asarray(probabilite) - np.asarray(y)) ** 2))


def choisir_seuil(y, score, sensibilite_visee=OBJECTIFS["sensibilite"]):
    """Seuil le plus haut qui tient la sensibilité visée (choisi sur la validation)."""
    y = np.asarray(y).astype(bool)
    positifs = np.sort(np.asarray(score)[y])
    if not len(positifs):
        return 0.5
    rang = int(np.floor((1 - sensibilite_visee) * len(positifs)))
    return float(positifs[min(rang, len(positifs) - 1)])


def choisir_seuil_evenements(series, horizon_s, sensibilite_visee=OBJECTIFS["sensibilite"],
                             marge=0.9):
    """Seuil le plus haut qui anticipe la part visée des événements de validation.

    series : [(instants, probabilités, instants_feu)] par campagne. Pour chaque
    inflammation, on retient la probabilité la plus haute atteinte dans
    l'horizon qui la précède ; le seuil est le quantile (1 − sensibilité) de
    ces maxima, réduit d'une marge. Avec peu d'événements, c'est le plus faible
    d'entre eux : aucun n'est manqué sur la validation.
    """
    maxima = []
    for instants, probas, feux in series:
        instants, probas = np.asarray(instants), np.asarray(probas)
        for feu in feux:
            fenetre = (instants >= feu - horizon_s) & (instants < feu)
            if fenetre.any():
                maxima.append(float(probas[fenetre].max()))
    if not maxima:
        return None
    return float(np.quantile(maxima, 1 - sensibilite_visee, method="lower")) * marge


def episodes(instants, alerte, ecart_max_s=300):
    """Regroupe les minutes en alerte en épisodes : [(début, fin)]."""
    t = np.asarray(instants)[np.asarray(alerte)]
    if not len(t):
        return []
    coupures = np.nonzero(np.diff(t) > ecart_max_s)[0]
    debuts = np.r_[t[0], t[coupures + 1]]
    fins = np.r_[t[coupures], t[-1]]
    return list(zip(debuts.tolist(), fins.tolist()))


def evenements(instants, alerte, instants_feu, horizon_s=1800, recherche_s=24 * 3600):
    """Indicateurs par événement : détection, délai d'anticipation, faux positifs.

    Un événement est anticipé si une alerte précède l'inflammation (dans les 24 h).
    Le délai d'anticipation va du début de l'épisode d'alerte qui précède
    l'événement jusqu'à l'événement. Un épisode d'alerte qu'aucune inflammation
    ne suit dans l'horizon est un faux positif.
    """
    eps = episodes(instants, alerte)
    feux = sorted(instants_feu)
    delais, anticipes = [], 0
    for feu in feux:
        avant = [d for d, f in eps if d < feu and f >= feu - recherche_s]
        if avant:
            anticipes += 1
            delais.append((feu - min(avant)) / 60.0)
    faux = sum(1 for d, f in eps if not any(d <= feu <= f + horizon_s for feu in feux))
    return {"evenements": len(feux), "anticipes": anticipes,
            "sensibilite_evenements": anticipes / len(feux) if feux else float("nan"),
            "delai_median_min": float(np.median(delais)) if delais else float("nan"),
            "delai_min_min": float(np.min(delais)) if delais else float("nan"),
            "episodes": len(eps), "faux_positifs": faux}


def disponibilite(valides):
    valides = np.asarray(valides)
    return float(valides.mean()) if len(valides) else 0.0


def conforme(resultat):
    """Comparaison aux objectifs de recherche du document."""
    return {cle: (resultat.get(cle) is not None and resultat[cle] >= cible)
            for cle, cible in OBJECTIFS.items() if cle in resultat}
