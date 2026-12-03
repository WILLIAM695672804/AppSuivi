"""Surveillance de la dérive du modèle (I-04).

Le piège est documenté : un équipement qui s'encrasse chauffe un peu plus
chaque semaine. Si l'on réentraîne sans regarder, le modèle apprend cette
chaleur comme normale, et la dégradation devient invisible.

Le suivi porte sur l'écart entre mesure et prédiction (le « résidu »), par
équipement. Deux tests complémentaires, en Python pur :

  - Page-Hinkley : cumule les écarts du résidu à sa moyenne ; une dérive lente
    et régulière finit par faire franchir le seuil λ, même quand chaque
    mesure prise seule reste banale ;
  - fenêtres adaptatives (dans l'esprit d'ADWIN) : compare la moyenne
    récente à la moyenne de référence ; un saut franc et durable est signalé
    sans attendre que le cumul ait grandi.

Les résidus sont agrégés en moyennes horaires avant d'entrer dans les tests :
le bruit de mesure s'efface et deux valeurs successives sont moins liées.

Une dérive n'est pas une alerte incendie : elle ouvre une alerte technique
« modèle à revoir », et la période est exclue de l'apprentissage suivant
(genre « derive » du registre des retours).
"""

import math
from collections import deque

PAS_S = 3600                    # agrégation horaire
REFERENCE_H = 72                # 3 jours pour établir la référence
# Page-Hinkley en unités d'écart-type de référence : chaque équipement a sa
# propre dispersion horaire, et un seuil en °C ne vaudrait pas pour tous.
# Avec δ = 0,25 et λ = 15, la probabilité de franchir λ par simple bruit est
# de l'ordre de exp(−2·δ·λ) ≈ 5·10⁻⁴ par excursion ; une dérive de 0,1 °C/h
# sur une dispersion horaire de 0,3 °C le franchit en une dizaine d'heures.
DELTA = 0.25
LAMBDA = 15.0
FENETRE_RECENTE_H = 12
SAUT_SIGMAS = 5.0               # écart des moyennes, en erreurs-types


class SuiviDerive:
    """État de dérive d'un équipement. Une instance par équipement."""

    def __init__(self, equipement, pas_s=PAS_S, reference_h=REFERENCE_H, delta=DELTA,
                 lambda_=LAMBDA, fenetre_recente_h=FENETRE_RECENTE_H):
        self.equipement = equipement
        self.pas_s = pas_s
        self.reference_h = reference_h
        self.delta = delta
        self.lambda_ = lambda_
        self.fenetre_recente_h = fenetre_recente_h
        self.reinitialiser()

    def reinitialiser(self):
        self.case = None                # (début de l'heure, somme, nombre)
        self.reference = []             # moyennes horaires de référence
        self.recentes = deque(maxlen=self.fenetre_recente_h)
        self.cumul = 0.0
        self.minimum = 0.0
        self.derive = None              # fiche de la dérive en cours

    # ---------- entrée ----------
    def ajouter(self, secondes, residu):
        """Ajoute un résidu. Renvoie la fiche de dérive si elle vient d'être décelée."""
        debut = secondes - secondes % self.pas_s
        if self.case is None:
            self.case = [debut, 0.0, 0]
        if debut != self.case[0]:
            moyenne = self.case[1] / self.case[2] if self.case[2] else None
            heure = self.case[0]
            self.case = [debut, 0.0, 0]
            if moyenne is not None:
                return self._heure_close(heure, moyenne)
        self.case[1] += residu
        self.case[2] += 1
        return None

    def _heure_close(self, heure, moyenne):
        if len(self.reference) < self.reference_h:
            self.reference.append(moyenne)
            return None
        mu = sum(self.reference) / len(self.reference)
        sigma = math.sqrt(sum((v - mu) ** 2 for v in self.reference)
                          / max(len(self.reference) - 1, 1))
        sigma = max(sigma, 0.1)         # plancher : 0,1 °C de bruit horaire au moins

        # Page-Hinkley, sens croissant : l'équipement chauffe plus que prévu.
        self.cumul += (moyenne - mu) / sigma - self.delta
        self.minimum = min(self.minimum, self.cumul)
        page_hinkley = self.cumul - self.minimum

        self.recentes.append(moyenne)
        saut = None
        if len(self.recentes) == self.recentes.maxlen:
            moyenne_recente = sum(self.recentes) / len(self.recentes)
            erreur_type = sigma * math.sqrt(1 / len(self.recentes) + 1 / len(self.reference))
            saut = (moyenne_recente - mu) / erreur_type

        if self.derive is None and (page_hinkley > self.lambda_
                                    or (saut is not None and saut > SAUT_SIGMAS)):
            self.derive = {
                "equipement": self.equipement,
                "debut": heure - (len(self.recentes) - 1) * self.pas_s,
                "detectee": heure + self.pas_s,
                "test": "page_hinkley" if page_hinkley > self.lambda_ else "fenetres",
                "page_hinkley": round(page_hinkley, 2),
                "ecart_moyen": round(moyenne - mu, 2),
            }
            return self.derive
        return None

    def etat(self):
        return {"equipement": self.equipement,
                "reference_complete": len(self.reference) >= self.reference_h,
                "derive": self.derive}


def suivre_serie(equipement, secondes, residus, **reglages):
    """Parcourt une série entière ; renvoie la première dérive décelée, ou None."""
    suivi = SuiviDerive(equipement, **reglages)
    for t, r in zip(secondes, residus):
        derive = suivi.ajouter(t, r)
        if derive:
            return derive
    return None
