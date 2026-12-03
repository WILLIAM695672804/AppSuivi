"""Module de fusion et évaluation du risque incendie (niveau 5).

Entrées (document SFPP, « Fonctionnement du module de fusion ») :
  - A(t) : score d'anomalie de l'autoencodeur ;
  - C(t) : probabilité de classe à risque (C2 + C3) de la forêt adaptative ;
  - T(t) : indicateur de dérive temporelle tiré des prévisions du LSTM ;
  - le contexte de fonctionnement : charge, température ambiante, régime.

Sorties :
  - le score R(t) = w₁A(t) + w₂C(t) + w₃T(t), poids calibrés sur les données
    de validation (coefficients d'une régression logistique, ramenés à une
    somme de 1). R est un indicateur interne, pas une probabilité ;
  - les probabilités P5, P15, P30 d'un départ de feu dans les 5, 15 et 30
    minutes : régression logistique monotone par horizon (coefficients de A, C
    et T positifs), puis calibration de Platt ;
  - l'incertitude (dispersion entre arbres de la forêt, et éloignement des
    données d'apprentissage) et un niveau de confiance ;
  - le scénario probable et l'action recommandée.
"""

import pickle

import numpy as np

from sfpp.grandeurs import HORIZONS_MIN

ACTIONS = {
    "surcharge": "Délester le départ concerné, vérifier le calibre des protections et la "
                 "répartition des charges.",
    "mauvais_contact": "Consigner le départ, resserrer ou remplacer la connexion échauffée "
                       "(contrôle au couple), vérifier les cosses.",
    "desequilibre_phase": "Rééquilibrer les charges entre phases, contrôler les connexions de la "
                          "phase la plus chargée.",
    "defaut_roulement": "Planifier le remplacement du roulement, contrôler la lubrification ; "
                        "arrêter si la température du palier continue de monter.",
    "desalignement": "Contrôler l'alignement moteur–transmission et les fixations.",
    "frottement": "Arrêter la transmission, contrôler tension et état de la courroie, "
                  "rechercher le point de frottement.",
    "surcharge_moteur": "Réduire la charge entraînée, contrôler le couple résistant et la "
                        "protection thermique du moteur.",
    "auto_echauffement": "Ventiler ou transiler la masse, surveiller le CO, prévenir le "
                         "responsable sécurité.",
    "fermentation": "Abaisser l'humidité (ventilation, séchage), contrôler le CO, isoler le lot.",
}
ACTION_GENERALE = "Inspecter l'équipement et confirmer ou infirmer l'alerte."
NIVEAUX_CONFIANCE = ((0.08, "élevée"), (0.2, "moyenne"))


class LogistiqueMonotone:
    """Régression logistique dont les coefficients de A, C et T sont positifs.

    Contrainte physique : plus d'anomalie, de risque de classe ou de dérive ne
    peut pas diminuer le risque. Sans elle, une régression libre apprise sur
    une ou deux inflammations peut attribuer un poids négatif à un signal
    pourtant discriminant, et apprendre « à l'envers ». Le contexte garde des
    coefficients libres, fortement régularisés.

    Deux étages : (1) ajustement pondéré (classes équilibrées) pour le
    classement ; (2) calibration de Platt du score obtenu, sans pondération,
    pour des probabilités fidèles au taux réel d'événements.
    """

    def __init__(self, monotones=3, penalite=1.0):
        self.monotones = monotones
        self.penalite = penalite
        self.coef = None
        self.ordonnee = 0.0
        self.platt = (1.0, 0.0)
        self.centre = self.echelle = None

    def fit(self, x, y):
        from scipy.optimize import minimize
        x = np.asarray(x, dtype=float)
        y = np.asarray(y, dtype=float)
        self.centre = x.mean(axis=0)
        self.echelle = np.where(x.std(axis=0) > 1e-9, x.std(axis=0), 1.0)
        z = (x - self.centre) / self.echelle
        positifs = max(y.sum(), 1.0)
        poids = np.where(y > 0, len(y) / (2 * positifs), len(y) / (2 * max(len(y) - positifs, 1)))
        n_var = z.shape[1]

        def perte(theta):
            w, b = theta[:-1], theta[-1]
            marge = z @ w + b
            vraisemblance = np.sum(poids * (np.logaddexp(0, marge) - y * marge))
            regul = self.penalite * (np.sum(w[:self.monotones] ** 2)
                                     + 10 * np.sum(w[self.monotones:] ** 2))
            gradient_marge = poids * (1 / (1 + np.exp(-marge)) - y)
            gw = z.T @ gradient_marge + 2 * self.penalite * np.r_[
                w[:self.monotones], 10 * w[self.monotones:]]
            return vraisemblance + regul, np.r_[gw, gradient_marge.sum()]

        bornes = [(0, None)] * self.monotones + [(None, None)] * (n_var - self.monotones) + [(None, None)]
        resultat = minimize(perte, np.zeros(n_var + 1), jac=True, method="L-BFGS-B", bounds=bornes)
        self.coef, self.ordonnee = resultat.x[:-1], resultat.x[-1]
        score = z @ self.coef + self.ordonnee
        from sklearn.linear_model import LogisticRegression
        platt = LogisticRegression(C=1e4, max_iter=1000).fit(score[:, None], y.astype(int))
        self.platt = (float(platt.coef_[0][0]), float(platt.intercept_[0]))
        return self

    def score(self, x):
        return ((np.asarray(x, dtype=float) - self.centre) / self.echelle) @ self.coef + self.ordonnee

    def predict_proba(self, x):
        a, b = self.platt
        p = 1 / (1 + np.exp(-(a * self.score(x) + b)))
        return np.column_stack([1 - p, p])


class Fusion:
    def __init__(self):
        self.tetes = {}            # horizon -> classifieur calibré
        self.poids = (1 / 3, 1 / 3, 1 / 3)
        self.domaine = None        # bornes des entrées vues à l'apprentissage

    @staticmethod
    def entrees(a, c, t, contexte):
        return np.column_stack([np.log1p(np.maximum(a, 0)), c, t, contexte])

    def apprendre(self, a, c, t, contexte, cibles, graine=0):
        """cibles : {horizon: y (0/1)} sur l'ensemble de validation."""
        x = self.entrees(a, c, t, contexte)
        self.domaine = (np.percentile(x, 0.5, axis=0), np.percentile(x, 99.5, axis=0))
        for h in HORIZONS_MIN:
            y = np.asarray(cibles[h])
            if y.sum() < 3:
                raise ValueError(f"Trop peu d'événements pour l'horizon {h} min : {int(y.sum())}.")
            self.tetes[h] = LogistiqueMonotone().fit(x, y)
        # poids de R(t) : coefficients de A, C, T (horizon 15 min), ramenés à une somme de 1
        w = self.tetes[15].coef[:3] / self.tetes[15].echelle[:3]
        self.poids = tuple((w / w.sum()).tolist()) if w.sum() > 0 else self.poids
        return self

    def score(self, a, c, t):
        """R(t) = w₁A + w₂C + w₃T (A ramené à [0, 1] par A/(1+A))."""
        w1, w2, w3 = self.poids
        a = np.maximum(a, 0)
        return w1 * a / (1 + a) + w2 * np.asarray(c) + w3 * np.asarray(t)

    def probabilites(self, a, c, t, contexte):
        x = self.entrees(a, c, t, contexte)
        return {h: self.tetes[h].predict_proba(x)[:, 1] for h in HORIZONS_MIN}

    def hors_domaine(self, a, c, t, contexte):
        """Part des entrées hors de ce qui a été vu à l'apprentissage (0 à 1)."""
        x = self.entrees(a, c, t, contexte)
        bas, haut = self.domaine
        return ((x < bas) | (x > haut)).mean(axis=1)

    def evaluer(self, a, c, t, contexte, incertitude_foret, scenarios=None):
        """Prédiction finale, ligne par ligne."""
        probas = self.probabilites(a, c, t, contexte)
        risque = self.score(a, c, t)
        incertitude = np.clip(np.asarray(incertitude_foret)
                              + 0.2 * self.hors_domaine(a, c, t, contexte), 0, 1)
        resultats = []
        for i in range(len(risque)):
            confiance = next((nom for borne, nom in NIVEAUX_CONFIANCE
                              if incertitude[i] < borne), "faible")
            scenario = scenarios[i] if scenarios is not None else None
            resultats.append({
                "risque": float(risque[i]),
                **{f"p{h}": float(probas[h][i]) for h in HORIZONS_MIN},
                "incertitude": float(incertitude[i]), "confiance": confiance,
                "scenario": scenario,
                "action": ACTIONS.get(scenario, ACTION_GENERALE),
            })
        return resultats

    def etat(self):
        return pickle.dumps({"tetes": self.tetes, "poids": self.poids, "domaine": self.domaine})

    @classmethod
    def depuis_etat(cls, octets):
        objet = cls()
        donnees = pickle.loads(octets)
        objet.tetes, objet.poids, objet.domaine = donnees["tetes"], donnees["poids"], donnees["domaine"]
        return objet
