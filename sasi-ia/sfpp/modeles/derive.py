"""Surveillance des dérives statistiques des données (apprentissage en ligne).

Les outils de détection de dérive de River (ADWIN, Page-Hinkley) suivent le
score d'anomalie de chaque équipement. Une dérive détectée ne déclenche pas de
réapprentissage automatique : elle demande une vérification (vieillissement,
remplacement de composant, changement de régime) avant toute mise à jour
contrôlée du modèle, conformément au cycle d'apprentissage du document.
"""


class SurveillanceDerive:
    def __init__(self, methode="adwin"):
        from river import drift
        self.methode = methode
        self.detecteur = drift.ADWIN() if methode == "adwin" else drift.PageHinkley()
        self.derives = []
        self.vus = 0

    def ajouter(self, valeur, instant=None):
        """Ajoute une observation ; renvoie True si une dérive vient d'être détectée."""
        self.detecteur.update(float(valeur))
        self.vus += 1
        if self.detecteur.drift_detected:
            self.derives.append(instant if instant is not None else self.vus)
            return True
        return False
