"""Module B — Adaptive Random Forest : classe de risque C0–C3 (River).

La forêt distingue le fonctionnement normal (C0), la dérive anormale (C1), le
risque précurseur élevé (C2) et la situation dangereuse (C3). Elle s'actualise
par apprentissage incrémental (learn_one) : chaque arbre a son détecteur de
dérive et se remplace s'il se dégrade.

Correspondance avec l'étiquetage C0–C4 du jeu de données : une perturbation
sans incendie (C4) est, pour le risque, un fonctionnement normal (C0). C'est
précisément ce que le modèle doit apprendre : vapeur, poussière ou démarrage
ne sont pas des précurseurs.

C(t) = P(C2) + P(C3) : probabilité d'un risque précurseur ou d'une situation
dangereuse. L'incertitude est la dispersion de cette probabilité entre les
arbres de la forêt.

Variante du tableau comparatif : Hoeffding Adaptive Tree (un seul arbre
adaptatif), disponible par modele="hat".
"""

import pickle

import numpy as np

CLASSES = ("C0", "C1", "C2", "C3")
VERS_RISQUE = {"C0": "C0", "C1": "C1", "C2": "C2", "C3": "C3", "C4": "C0"}


def _ligne(colonnes, valeurs):
    return {c: float(v) for c, v in zip(colonnes, valeurs)}


class ForetAdaptative:
    def __init__(self, colonnes, modele="arf", arbres=10, graine=42):
        from river import forest, tree
        self.colonnes = list(colonnes)
        self.type = modele
        if modele == "hat":
            self.modele = tree.HoeffdingAdaptiveTreeClassifier(seed=graine)
        else:
            self.modele = forest.ARFClassifier(n_models=arbres, seed=graine)
        self.vus = {c: 0 for c in CLASSES}

    def apprendre_un(self, valeurs, etiquette):
        classe = VERS_RISQUE.get(etiquette, etiquette)
        self.modele.learn_one(_ligne(self.colonnes, valeurs), classe)
        self.vus[classe] = self.vus.get(classe, 0) + 1

    def apprendre(self, x, etiquettes, ordre=None):
        """Flux d'apprentissage, dans l'ordre chronologique (ou celui donné)."""
        indices = range(len(x)) if ordre is None else ordre
        for i in indices:
            self.apprendre_un(x[i], etiquettes[i])
        return self

    def _membres(self):
        return list(getattr(self.modele, "models", None) or getattr(self.modele, "data", None) or [])

    def probabilites(self, x):
        """(N, 4) probabilités des classes C0–C3, et (N,) incertitude entre arbres."""
        probas = np.zeros((len(x), len(CLASSES)))
        incertitude = np.zeros(len(x))
        membres = self._membres() if self.type == "arf" else []
        for i, valeurs in enumerate(x):
            ligne = _ligne(self.colonnes, valeurs)
            p = self.modele.predict_proba_one(ligne)
            total = sum(p.values()) or 1.0
            probas[i] = [p.get(c, 0.0) / total for c in CLASSES]
            if membres:
                risques = []
                for arbre in membres:
                    q = arbre.predict_proba_one(ligne)
                    s = sum(q.values()) or 1.0
                    risques.append((q.get("C2", 0.0) + q.get("C3", 0.0)) / s)
                incertitude[i] = float(np.std(risques))
        return probas, incertitude

    @staticmethod
    def risque(probas):
        """C(t) = P(C2) + P(C3)."""
        return probas[:, 2] + probas[:, 3]

    def etat(self):
        return {"colonnes": self.colonnes, "type": self.type, "vus": self.vus,
                "modele": pickle.dumps(self.modele)}

    @classmethod
    def depuis_etat(cls, etat):
        objet = cls.__new__(cls)
        objet.colonnes, objet.type, objet.vus = etat["colonnes"], etat["type"], etat["vus"]
        objet.modele = pickle.loads(etat["modele"])
        return objet


def echantillon_equilibre(etiquettes, part_normal=0.15, graine=0, passes=3):
    """Indices de l'apprentissage initial : toutes les lignes anormales, une part
    des normales, MÉLANGÉES, en plusieurs passes.

    Dans l'ordre chronologique, les classes arrivent par longs blocs : chaque
    passage d'un bloc à l'autre ressemble à une dérive, les détecteurs des
    arbres les réinitialisent, et la forêt ne retient que la dernière classe
    vue. Le mélange réserve la détection de dérive aux vrais changements de
    comportement, en exploitation (apprentissage en ligne, dans l'ordre du
    temps)."""
    alea = np.random.default_rng(graine)
    etiquettes = np.asarray(etiquettes)
    normales = np.isin(etiquettes, ("C0",))
    garde = np.nonzero(~normales | (alea.random(len(etiquettes)) < part_normal))[0]
    return np.concatenate([alea.permutation(garde) for _ in range(passes)])
