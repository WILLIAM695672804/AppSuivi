"""Traitement des données (niveau 3) : nettoyage, synchronisation, variables
dérivées, normalisation.

Variables dérivées demandées par le document SFPP (« À cette table, il faut
ajouter les variables dérivées ») :

  - température moyenne sur 1, 5 et 15 minutes ;
  - vitesse de variation de la température (°C/min) ;
  - variation du courant électrique (et déséquilibre entre phases) ;
  - énergie vibratoire dans différentes bandes de fréquence ;
  - écart par rapport au comportement normal de l'équipement ;
  - historique des alarmes ;
  - charge et régime de fonctionnement de la machine.

L'écart au comportement normal vient d'un modèle linéaire appris sur les seules
périodes normales (C0) : température attendue en fonction de l'ambiance, de la
charge au carré (effet Joule) et de l'état de marche. Il est appris sur
l'ensemble d'entraînement, jamais sur les données de test.
"""

import json

import numpy as np
import pandas as pd

from sfpp.grandeurs import CONTEXTE

# Bornes de plausibilité physique : au-delà, la valeur est une erreur de capteur.
BORNES = {
    "temperature": (-20, 400), "temperature_palier": (-20, 400),
    "temperature_thermique": (-20, 1200), "temperature_haut": (-20, 300),
    "temperature_milieu": (-20, 300), "temperature_bas": (-20, 300),
    "courant": (0, 5000), "courant_l1": (0, 5000), "courant_l2": (0, 5000),
    "courant_l3": (0, 5000), "tension_l1": (0, 1000), "tension_l2": (0, 1000),
    "tension_l3": (0, 1000), "vibration_rms": (0, 200), "vitesse": (0, 10000),
    "co": (0, 5000), "humidite": (0, 100), "fumee": (0, 100),
    "tension": (0, 1000), "pression": (0, 100), "gaz": (0, 100),
}
TROU_MAX_POINTS = 3            # au-delà, on ne bouche pas les trous : la donnée manque
FENETRES_MIN = (1, 5, 15)


def est_temperature(grandeur):
    return grandeur.startswith("temperature")


# ---------------------------------------------------------------- nettoyage
def nettoyer(tableau, grandeurs):
    """Valeurs hors bornes → manquantes ; petits trous comblés ; compte des corrections."""
    propre = tableau.copy()
    corrections = {}
    for g in grandeurs:
        if g not in propre:
            continue
        bas, haut = BORNES.get(g, (-np.inf, np.inf))
        hors = (propre[g] < bas) | (propre[g] > haut)
        corrections[g] = int(hors.sum())
        propre.loc[hors, g] = np.nan
        manque = propre[g].isna()
        runs = (manque != manque.shift()).cumsum()
        longueur = manque.groupby(runs).transform("sum")
        comble = propre[g].interpolate(limit_area="inside")
        court = manque & (longueur <= TROU_MAX_POINTS)
        propre.loc[court, g] = comble[court]
    propre.attrs.update(tableau.attrs)
    propre.attrs["corrections"] = corrections
    return propre


# ---------------------------------------------------------------- synchronisation
def synchroniser(mesures_longues, pas_s=10, debut=None, fin=None):
    """Mesures en format long (horodatage, grandeur, valeur), fréquences quelconques
    → tableau large sur une grille commune au pas donné (moyenne par case)."""
    if mesures_longues.empty:
        return pd.DataFrame()
    cases = (mesures_longues["horodatage"] // pas_s) * pas_s
    large = (mesures_longues.assign(case=cases)
             .pivot_table(index="case", columns="grandeur", values="valeur", aggfunc="mean"))
    debut = large.index.min() if debut is None else (debut // pas_s) * pas_s
    fin = large.index.max() if fin is None else fin
    grille = np.arange(debut, fin + pas_s / 2, pas_s, dtype=float)
    large = large.reindex(grille).ffill(limit=TROU_MAX_POINTS)
    large.index.name = "horodatage"
    large.columns.name = None
    return large


# ---------------------------------------------------------------- comportement normal
class ModeleNormal:
    """Température attendue = a + b·T_ambiante + c·charge² + d·état, par grandeur."""

    def __init__(self, coefficients=None):
        self.coefficients = coefficients or {}

    @staticmethod
    def _explicatives(tableau):
        charge = tableau.get("charge", pd.Series(0.0, index=tableau.index)).fillna(0) / 100
        return np.column_stack([np.ones(len(tableau)),
                                tableau.get("t_ambiante", pd.Series(28.0, index=tableau.index)),
                                charge ** 2,
                                tableau.get("etat", pd.Series(1.0, index=tableau.index))])

    def apprendre(self, tableau, grandeurs):
        normal = tableau
        if "classe" in tableau:
            normal = tableau[(tableau["classe"] == "C0") & ~tableau.get("exclu", False)]
        x = self._explicatives(normal)
        for g in grandeurs:
            if not est_temperature(g) or g not in normal:
                continue
            y = normal[g].to_numpy(dtype=float)
            ok = np.isfinite(y) & np.isfinite(x).all(axis=1)
            if ok.sum() < 50:
                continue
            coef, *_ = np.linalg.lstsq(x[ok], y[ok], rcond=None)
            residu = y[ok] - x[ok] @ coef
            self.coefficients[g] = {"coef": coef.tolist(),
                                    "ecart_type": float(max(np.std(residu), 0.1))}
        return self

    def ecarts(self, tableau):
        x = self._explicatives(tableau)
        resultat = {}
        for g, modele in self.coefficients.items():
            if g in tableau:
                attendu = x @ np.array(modele["coef"])
                resultat[f"ecart_{g}"] = (tableau[g] - attendu) / modele["ecart_type"]
        return pd.DataFrame(resultat, index=tableau.index)

    def vers_json(self):
        return json.dumps(self.coefficients)

    @classmethod
    def depuis_json(cls, texte):
        return cls(json.loads(texte))


# ---------------------------------------------------------------- variables dérivées
def variables_derivees(tableau, grandeurs, pas_s=10, modele_normal=None, alarmes=None):
    """Tableau des variables d'entrée du moteur prédictif, aligné sur « tableau »."""
    sortie = {}
    points = {m: max(1, int(m * 60 / pas_s)) for m in FENETRES_MIN}
    for g in grandeurs:
        if g not in tableau:
            continue
        serie = tableau[g].astype(float)
        sortie[g] = serie
        if est_temperature(g):
            for minutes, n in points.items():
                sortie[f"{g}_moy_{minutes}min"] = serie.rolling(n, min_periods=1).mean()
            n5 = points[5]
            sortie[f"{g}_pente"] = (serie - serie.shift(n5)) / 5.0          # °C/min
    phases = [g for g in ("courant_l1", "courant_l2", "courant_l3") if g in tableau]
    courants = phases or [g for g in ("courant",) if g in tableau]
    if courants:
        total = tableau[courants].sum(axis=1)
        sortie["courant_variation"] = total.pct_change(points[1], fill_method=None) \
            .replace([np.inf, -np.inf], np.nan) * 100
    if len(phases) == 3:
        valeurs = tableau[phases]
        moyenne = valeurs.mean(axis=1).replace(0, np.nan)
        sortie["desequilibre_courant"] = (valeurs.max(axis=1) - valeurs.min(axis=1)) / moyenne * 100
    for rang in range(1, 5):
        if f"vib_bande_{rang}" in tableau:
            sortie[f"energie_bande_{rang}"] = tableau[f"vib_bande_{rang}"] ** 2
    if modele_normal is not None:
        for nom, serie in modele_normal.ecarts(tableau).items():
            sortie[nom] = serie
    if alarmes is not None and len(alarmes):
        instants = np.sort(np.asarray(alarmes, dtype=float))
        t = tableau.index.to_numpy(dtype=float)
        sortie["alarmes_24h"] = (np.searchsorted(instants, t, side="right")
                                 - np.searchsorted(instants, t - 86400, side="left"))
    else:
        sortie["alarmes_24h"] = 0
    for c in CONTEXTE:
        if c in tableau:
            sortie[c] = tableau[c]
    if "etat" in tableau:
        changements = tableau["etat"].diff().abs().fillna(0)
        sortie["regime_transitoire"] = changements.rolling(points[15], min_periods=1).max()
    variables = pd.DataFrame(sortie, index=tableau.index)
    return variables.replace([np.inf, -np.inf], np.nan).ffill().fillna(0.0)


# ---------------------------------------------------------------- normalisation
class Normaliseur:
    """Centrage-réduction appris sur l'entraînement ; colonnes figées."""

    def __init__(self, colonnes=None, moyennes=None, ecarts=None):
        self.colonnes = colonnes or []
        self.moyennes = np.asarray(moyennes if moyennes is not None else [], dtype=float)
        self.ecarts = np.asarray(ecarts if ecarts is not None else [], dtype=float)

    def apprendre(self, variables):
        self.colonnes = list(variables.columns)
        self.moyennes = variables.mean().to_numpy(dtype=float)
        self.ecarts = np.where(variables.std().to_numpy(dtype=float) > 1e-9,
                               variables.std().to_numpy(dtype=float), 1.0)
        return self

    def transformer(self, variables):
        x = variables.reindex(columns=self.colonnes).fillna(0.0).to_numpy(dtype=float)
        return (x - self.moyennes) / self.ecarts

    def vers_dict(self):
        return {"colonnes": self.colonnes, "moyennes": self.moyennes.tolist(),
                "ecarts": self.ecarts.tolist()}

    @classmethod
    def depuis_dict(cls, d):
        return cls(d["colonnes"], d["moyennes"], d["ecarts"])
