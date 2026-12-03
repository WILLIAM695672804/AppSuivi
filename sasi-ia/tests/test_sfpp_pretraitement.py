"""Tests du prétraitement SFPP (niveau 3)."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ia.site import Site
from sfpp import jumeau, pretraitement
from sfpp.grandeurs import grandeurs_de

SITE = Site.charger("sfpp_pilote")
PLAN = jumeau.planifier(SITE, "pre", jours=12, graine=21)
RESULTATS = jumeau.simuler(SITE, PLAN)


def test_nettoyage_retire_les_valeurs_impossibles_et_bouche_les_petits_trous():
    tableau = RESULTATS["Z1-TGBT-01"].iloc[:100].copy()
    tableau.iloc[10, tableau.columns.get_loc("temperature")] = -999
    tableau.iloc[50:60, tableau.columns.get_loc("courant_l1")] = 99999
    propre = pretraitement.nettoyer(tableau, ["temperature", "courant_l1"])
    assert np.isfinite(propre["temperature"].iloc[10])
    assert propre["courant_l1"].iloc[50:60].isna().all(), "un long trou n'est pas inventé"
    assert propre.attrs["corrections"] == {"temperature": 1, "courant_l1": 10}


def test_synchronisation_de_frequences_differentes():
    lignes = [(1000 + k * 0.2, "courant", 10 + k % 5) for k in range(250)]     # 5 Hz
    lignes += [(1000 + k * 10.0, "co", 2.0) for k in range(5)]                 # 0,1 Hz
    longues = pd.DataFrame(lignes, columns=["horodatage", "grandeur", "valeur"])
    large = pretraitement.synchroniser(longues, pas_s=10)
    assert list(large.index[:3]) == [1000.0, 1010.0, 1020.0]
    assert large["courant"].iloc[0] == 12.0 and large["co"].notna().all()


def test_variables_derivees_du_document():
    tableau = RESULTATS["Z1-TGBT-01"]
    grandeurs = grandeurs_de(SITE.equipements["Z1-TGBT-01"])
    normal = pretraitement.ModeleNormal().apprendre(tableau, grandeurs)
    variables = pretraitement.variables_derivees(tableau, grandeurs, modele_normal=normal,
                                                 alarmes=[tableau.index[100]])
    for nom in ("temperature_moy_1min", "temperature_moy_5min", "temperature_moy_15min",
                "temperature_pente", "courant_variation", "desequilibre_courant",
                "ecart_temperature_thermique", "alarmes_24h", "charge", "regime_transitoire"):
        assert nom in variables, nom
    assert not variables.isna().any().any()
    assert variables["alarmes_24h"].iloc[101] == 1 and variables["alarmes_24h"].iloc[0] == 0
    c0 = variables["ecart_temperature_thermique"][tableau["classe"] == "C0"]
    c2 = variables["ecart_temperature_thermique"][tableau["classe"] == "C2"]
    assert abs(c0.mean()) < 0.5 and c2.mean() > 3, "l'écart au normal sépare les dérives"


def test_energie_vibratoire_par_bande():
    tableau = RESULTATS["Z2-MOT-01"]
    variables = pretraitement.variables_derivees(tableau, grandeurs_de(SITE.equipements["Z2-MOT-01"]))
    assert np.allclose(variables["energie_bande_3"], tableau["vib_bande_3"] ** 2)


def test_normaliseur_et_modele_normal_serialisables():
    tableau = RESULTATS["Z3-SIL-01"]
    grandeurs = grandeurs_de(SITE.equipements["Z3-SIL-01"])
    modele = pretraitement.ModeleNormal().apprendre(tableau, grandeurs)
    relu = pretraitement.ModeleNormal.depuis_json(modele.vers_json())
    pd.testing.assert_frame_equal(modele.ecarts(tableau), relu.ecarts(tableau))
    variables = pretraitement.variables_derivees(tableau, grandeurs, modele_normal=modele)
    norme = pretraitement.Normaliseur().apprendre(variables)
    x = pretraitement.Normaliseur.depuis_dict(norme.vers_dict()).transformer(variables)
    assert x.shape == variables.shape and abs(x.mean()) < 1e-6


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    echecs = 0
    for t in tests:
        try:
            t()
            print(f"  OK   {t.__name__}")
        except Exception as e:
            echecs += 1
            print(f"  ECHEC {t.__name__} : {type(e).__name__} {e}")
    print(f"\n{len(tests) - echecs}/{len(tests)} tests réussis")
    sys.exit(1 if echecs else 0)
