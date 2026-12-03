"""Tests du jumeau numérique multigrandeurs SFPP (niveau 0) et de l'import Simulink."""

import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ia.site import Site
from sfpp import jumeau, simulink
from sfpp.grandeurs import grandeurs_de

SITE = Site.charger("sfpp_pilote")
_CACHE = {}


def campagne(graine=3, jours=30):
    if (graine, jours) not in _CACHE:
        plan = jumeau.planifier(SITE, f"essai-{graine}", jours=jours, graine=graine)
        _CACHE[(graine, jours)] = (plan, jumeau.simuler(SITE, plan))
    return _CACHE[(graine, jours)]


def test_site_pilote_conforme_au_document():
    assert SITE.liste() == ["Z1-TGBT-01", "Z2-MOT-01", "Z3-SIL-01"]
    protocoles = {c["protocole"] for e in SITE.liste() for c in SITE.equipements[e]["capteurs"]}
    assert {"mqtt", "modbus_tcp", "modbus_rtu", "opcua", "adam"} <= protocoles
    assert "vib_bande_4" in grandeurs_de(SITE.equipements["Z2-MOT-01"])


def test_simulation_reproductible():
    plan = jumeau.planifier(SITE, "r", jours=3, graine=11)
    a = jumeau.simuler(SITE, plan)["Z2-MOT-01"]
    b = jumeau.simuler(SITE, jumeau.planifier(SITE, "r", jours=3, graine=11))["Z2-MOT-01"]
    pd.testing.assert_frame_equal(a, b)


def test_toutes_les_inflammations_prevues_se_produisent():
    for graine in (3, 7):
        plan, resultats = campagne(graine)
        for e, tableau in resultats.items():
            prevus = sum(1 for s in plan.scenarios if s.equipement == e and s.vers_feu)
            assert len(tableau.attrs["instants_feu"]) == prevus, (graine, e)


def test_progression_c1_c2_puis_c3_et_exclusion():
    _, resultats = campagne(3)
    tableau = resultats["Z1-TGBT-01"]
    for instant in tableau.attrs["instants_feu"]:
        avant = tableau.loc[instant - 6 * 3600:instant - 10, "classe"]
        assert "C2" in set(avant), "un précurseur précède toujours l'inflammation"
        assert tableau.loc[instant, "classe"] == "C3"
        apres = tableau.loc[instant + jumeau.DUREE_EVENEMENT_MIN * 60 + 10:
                            instant + jumeau.EXCLUSION_H * 3600 - 10]
        assert apres["exclu"].all() and (apres["etat"] == 0).all()
        assert tableau.loc[instant:instant + 600, "fumee"].max() > 5, "le détecteur confirme"


def test_cibles_y5_y15_y30():
    _, resultats = campagne(3)
    tableau = resultats["Z2-MOT-01"]
    nb = len(tableau.attrs["instants_feu"])
    assert nb >= 1
    for h in (5, 15, 30):
        assert tableau[f"y{h}"].sum() == nb * h * 60 // jumeau.PAS_S
    instant = tableau.attrs["instants_feu"][0]
    assert tableau.loc[instant - 10, "y5"] == 1 and tableau.loc[instant, "y5"] == 0


def test_perturbations_etiquetees_c4_sans_incendie():
    plan, resultats = campagne(3)
    for p in [s for s in plan.scenarios if s.perturbation and s.type == "vapeur"]:
        tableau = resultats[p.equipement]
        milieu = tableau.index[np.searchsorted(tableau.index, p.debut_s + p.duree_s / 2)]
        assert tableau.loc[milieu, "classe"] == "C4"
        assert tableau.loc[milieu, "y30"] == 0


def test_silo_auto_echauffement_produit_du_co():
    plan = jumeau.Campagne("silo", SITE.identifiant, "2026-06-01T00:00:00", 10, 5, [
        jumeau.Scenario("Z3-SIL-01", "auto_echauffement", 1780300800.0 + 86400, 5 * 86400,
                        vers_feu=True)])
    tableau = jumeau.simuler(SITE, plan)["Z3-SIL-01"]
    instant = tableau.attrs["instants_feu"][0]
    veille = tableau.loc[instant - 86400:instant - 3600]
    assert veille["temperature_milieu"].max() > veille["temperature_haut"].max()
    assert veille["co"].iloc[-1] > 10 * tableau["co"].iloc[:1000].median()


def test_enregistrer_et_relire():
    plan = jumeau.planifier(SITE, "aller-retour", jours=2, graine=4)
    resultats = jumeau.simuler(SITE, plan)
    with tempfile.TemporaryDirectory() as dossier:
        jumeau.enregistrer(plan, resultats, dossier)
        relu, tableaux = jumeau.charger(dossier)
    assert len(relu.scenarios) == len(plan.scenarios)
    assert list(tableaux) == SITE.liste()
    assert np.allclose(tableaux["Z1-TGBT-01"]["courant_l1"],
                       resultats["Z1-TGBT-01"]["courant_l1"], atol=1e-3)


def test_signal_vibratoire_respecte_les_bandes():
    signal = jumeau.signal_vibratoire([1.0, 2.0, 0.5, 3.0])
    assert abs(np.sqrt(np.mean(signal ** 2)) - np.sqrt(1 + 4 + 0.25 + 9)) < 0.2


def test_import_simulink_csv_et_mat():
    from scipy.io import savemat
    with tempfile.TemporaryDirectory() as dossier:
        csv = Path(dossier) / "tgbt.csv"
        pd.DataFrame({"time": [0, 10, 20], "Iph1": [300, 310, 320],
                      "temperature": [40, 41, 42]}).to_csv(csv, index=False)
        tableau = simulink.importer(csv, {"Iph1": "courant_l1"}, "2026-06-01T00:00:00")
        assert list(tableau.columns) == ["courant_l1", "temperature"]
        assert tableau.index[0] == 1780272000.0
        mat = Path(dossier) / "moteur.mat"
        savemat(mat, {"tout": np.array([0.0, 1.0, 2.0]), "courant": np.array([25.0, 26, 27])})
        assert simulink.importer(mat)["courant"].tolist() == [25, 26, 27]
        try:
            simulink.importer(csv)
            raise AssertionError("un signal inconnu doit être refusé")
        except simulink.ErreurImport as souci:
            assert "Iph1" in str(souci)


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
