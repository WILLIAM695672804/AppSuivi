"""Modèles de référence du tableau comparatif : Isolation Forest et XGBoost.

Ils ne servent pas en production : ils mesurent ce que l'architecture hybride
apporte. Isolation Forest est simple à mettre en œuvre mais peu adapté à la
modélisation temporelle ; XGBoost est très performant sur données tabulaires
mais n'apprend pas en continu.
"""

import numpy as np

from sfpp.modeles.foret import CLASSES, VERS_RISQUE


class ReferenceIsolationForest:
    def __init__(self, graine=0):
        from sklearn.ensemble import IsolationForest
        self.modele = IsolationForest(n_estimators=200, contamination="auto", random_state=graine)
        self.seuil = None

    def apprendre(self, x_normal):
        self.modele.fit(x_normal)
        scores = -self.modele.score_samples(x_normal)
        self.seuil = float(np.quantile(scores, 0.995))
        return self

    def score(self, x):
        """Même convention que l'autoencodeur : 1 = limite haute du normal."""
        return -self.modele.score_samples(x) / self.seuil


class ReferenceXGBoost:
    def __init__(self, graine=0):
        from xgboost import XGBClassifier
        self.modele = XGBClassifier(n_estimators=200, max_depth=5, learning_rate=0.1,
                                    subsample=0.8, objective="multi:softprob",
                                    num_class=len(CLASSES), random_state=graine,
                                    tree_method="hist", n_jobs=4)

    def apprendre(self, x, etiquettes):
        y = np.array([CLASSES.index(VERS_RISQUE.get(e, e)) for e in etiquettes])
        poids = np.ones(len(y))
        for k in range(len(CLASSES)):
            if (y == k).any():
                poids[y == k] = len(y) / (len(CLASSES) * (y == k).sum())
        self.modele.fit(x, y, sample_weight=poids)
        return self

    def probabilites(self, x):
        p = self.modele.predict_proba(x)
        if p.shape[1] < len(CLASSES):
            p = np.pad(p, ((0, 0), (0, len(CLASSES) - p.shape[1])))
        return p
