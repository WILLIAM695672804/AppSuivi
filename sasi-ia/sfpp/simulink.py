"""Import des résultats de Matlab Simulink dans le format du jumeau (niveau 0).

Le document confie le jumeau numérique à Matlab Simulink. Ses résultats
entrent ici, au même format que le jumeau Python : un tableau par équipement,
indexé par l'horodatage, une colonne par grandeur du catalogue.

Formats acceptés :
  - CSV exporté (« writetable ») : une colonne de temps (time, temps, t),
    puis une colonne par signal ;
  - fichier .mat d'un bloc « To Workspace » : variables séparées (tout + une
    variable par signal), ou structure « Structure With Time » (time,
    signals.values, signals.label).

Le temps Simulink est relatif : on lui ajoute l'origine de la campagne.
"""

from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from sfpp.grandeurs import CONTEXTE, GRANDEURS

NOMS_TEMPS = ("time", "temps", "t", "tout")


class ErreurImport(ValueError):
    pass


def _origine(origine):
    if origine is None:
        return 0.0
    if isinstance(origine, (int, float)):
        return float(origine)
    return datetime.fromisoformat(origine).replace(tzinfo=timezone.utc).timestamp()


def _verifier(tableau, correspondance):
    tableau = tableau.rename(columns=correspondance or {})
    connues = set(GRANDEURS) | set(CONTEXTE)
    inconnues = [c for c in tableau.columns if c not in connues]
    if inconnues:
        raise ErreurImport(f"Signaux sans grandeur correspondante : {', '.join(inconnues)}. "
                           "Donnez la correspondance signal → grandeur.")
    if not tableau.index.is_monotonic_increasing:
        raise ErreurImport("Le temps Simulink n'est pas croissant.")
    if tableau.index.has_duplicates:
        tableau = tableau[~tableau.index.duplicated(keep="last")]
    return tableau.astype(float)


def lire_csv(chemin, correspondance=None, origine=None):
    brut = pd.read_csv(chemin)
    colonne = next((c for c in brut.columns if c.strip().lower() in NOMS_TEMPS), None)
    if colonne is None:
        raise ErreurImport(f"Aucune colonne de temps ({', '.join(NOMS_TEMPS)}).")
    brut.index = pd.Index(brut.pop(colonne).astype(float) + _origine(origine), name="horodatage")
    return _verifier(brut, correspondance)


def lire_mat(chemin, correspondance=None, origine=None):
    from scipy.io import loadmat
    contenu = {k: v for k, v in loadmat(chemin, squeeze_me=True, struct_as_record=False).items()
               if not k.startswith("__")}
    colonnes, temps = {}, None
    for nom, valeur in contenu.items():
        if nom.lower() in NOMS_TEMPS:
            temps = np.ravel(valeur).astype(float)
        elif hasattr(valeur, "time") and hasattr(valeur, "signals"):
            temps = np.ravel(valeur.time).astype(float)
            signaux = np.atleast_1d(valeur.signals)
            for rang, signal in enumerate(signaux):
                etiquette = getattr(signal, "label", "") or f"{nom}_{rang}"
                valeurs = np.asarray(signal.values, dtype=float)
                if valeurs.ndim == 1:
                    colonnes[etiquette] = valeurs
                else:
                    for k in range(valeurs.shape[1]):
                        colonnes[f"{etiquette}_{k + 1}"] = valeurs[:, k]
        else:
            colonnes[nom] = np.ravel(valeur).astype(float)
    if temps is None:
        raise ErreurImport("Aucune variable de temps (tout, time) dans le fichier .mat.")
    tableau = pd.DataFrame({k: v for k, v in colonnes.items() if len(v) == len(temps)},
                           index=pd.Index(temps + _origine(origine), name="horodatage"))
    return _verifier(tableau, correspondance)


def importer(chemin, correspondance=None, origine=None):
    """Lit un résultat Simulink (.csv ou .mat). Renvoie un DataFrame de grandeurs."""
    chemin = Path(chemin)
    if chemin.suffix.lower() == ".mat":
        return lire_mat(chemin, correspondance, origine)
    if chemin.suffix.lower() == ".csv":
        return lire_csv(chemin, correspondance, origine)
    raise ErreurImport(f"Format non pris en charge : {chemin.suffix}")
