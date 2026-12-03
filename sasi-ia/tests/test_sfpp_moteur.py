"""Tests du moteur prédictif SFPP (niveaux 4 et 5) et du protocole de validation.

Un protocole réduit (4 campagnes de 10 jours) suffit à vérifier la chaîne :
apprentissage des trois modules, fusion monotone, probabilités par horizon,
persistance, apprentissage en ligne contrôlé.
"""

import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ia.site import Site
from sfpp import jumeau, validation
from sfpp.fusion import ACTIONS, Fusion, LogistiqueMonotone
from sfpp.modeles.autoencodeur import AutoencodeurEnLigne
from sfpp.modeles.derive import SurveillanceDerive
from sfpp.modeles.foret import ForetAdaptative, echantillon_equilibre
from sfpp.modeles.lstm import PrevisionLSTM, derive_temporelle, sequences
from sfpp.moteur import ModeleEquipement, MoteurPredictif, a_la_minute

SITE = Site.charger("sfpp_pilote")
_MODELE = {}


def campagnes():
    if "c" not in _MODELE:
        produites = []
        for k in range(4):
            plan = jumeau.planifier(SITE, f"T{k}", jours=10, graine=900 + k,
                                    defauts_par_equipement=3, part_vers_feu=0.7, feux_min=1)
            produites.append({e: a_la_minute(t) for e, t in jumeau.simuler(SITE, plan).items()})
        _MODELE["c"] = produites
    return _MODELE["c"]


def modele_moteur():
    if "m" not in _MODELE:
        c = campagnes()
        _MODELE["m"] = ModeleEquipement(SITE, "Z2-MOT-01").apprendre(
            [c[0]["Z2-MOT-01"], c[1]["Z2-MOT-01"]], [c[2]["Z2-MOT-01"]], journal=lambda m: None)
    return _MODELE["m"]


def test_a_la_minute_garde_la_classe_la_plus_grave_et_les_cibles():
    tableau = campagnes()[0]["Z1-TGBT-01"]
    assert (np.diff(tableau.index) == 60).all()
    assert set(tableau["classe"]) <= {"C0", "C1", "C2", "C3", "C4"}
    assert tableau["y30"].sum() >= 30 * tableau["t_feu"].dropna().nunique() - 1


def test_autoencodeur_reconnait_une_rupture_de_correlation():
    alea = np.random.default_rng(0)
    base = alea.normal(size=(4000, 3))
    x = np.column_stack([base, base @ np.array([[1, 0.5], [0.5, 1], [0.2, -0.3]])]).astype(np.float32)
    ae = AutoencodeurEnLigne(5, goulot=3).apprendre(x, epoques=30).calibrer(x[:1000])
    anormal = x[:200].copy()
    anormal[:, 3] += 4
    assert np.median(ae.score(anormal)) > 3 * np.median(ae.score(x[:200]))
    etat = AutoencodeurEnLigne.depuis_etat(ae.etat())
    assert np.allclose(etat.score(x[:10]), ae.score(x[:10]))


def test_foret_adaptative_apprend_des_classes_par_blocs():
    alea = np.random.default_rng(1)
    x = np.r_[alea.normal(0, 1, (600, 2)), alea.normal(4, 1, (300, 2)), alea.normal(8, 1, (300, 2))]
    y = np.array(["C0"] * 600 + ["C1"] * 300 + ["C2"] * 300)
    foret = ForetAdaptative(["a", "b"], arbres=5).apprendre(x, y, ordre=echantillon_equilibre(y, 1.0))
    probas, incertitude = foret.probabilites(np.array([[0, 0], [8, 8]]))
    assert probas[0].argmax() == 0 and probas[1].argmax() == 2, probas
    assert incertitude.shape == (2,)


def test_lstm_prevoit_une_montee():
    t = np.arange(3000)
    serie = np.where(t % 300 < 150, 40 + 0.2 * (t % 300), 40).astype(np.float32)
    f, y, _ = sequences(np.c_[(serie - 50) / 10, np.gradient(serie) * 5], serie)
    lstm = PrevisionLSTM(2).apprendre(f, y, epoques=5)
    variations = lstm.prevoir(f)
    montee = np.nonzero((t[29:29 + len(f)] % 300 > 40) & (t[29:29 + len(f)] % 300 < 100))[0]
    assert variations[montee, 2].mean() > 3, "la montée en cours est prolongée"
    assert derive_temporelle([90.0], [[10, 30, 60]], 55, 160)[0] == (150 - 55) / 105


def test_fusion_monotone_ne_peut_pas_apprendre_a_l_envers():
    alea = np.random.default_rng(2)
    x = alea.random((3000, 4))
    y = (alea.random(3000) < 0.02).astype(int)
    y[:5] = 1
    x[:5, :3] = 0.0                    # quelques positifs aux signaux faibles : piège classique
    modele = LogistiqueMonotone().fit(x, y)
    assert (modele.coef[:3] >= 0).all()
    p = modele.predict_proba(x)[:, 1]
    assert 0 < p.mean() < 0.2


def test_moteur_complet_sur_le_jumeau():
    modele = modele_moteur()
    test = campagnes()[3]["Z2-MOT-01"]
    sortie = modele.predire(test)
    for colonne in ("score_anomalie", "classe", "risque", "p5", "p15", "p30", "incertitude",
                    "confiance", "scenario", "action", "prevision_30min"):
        assert colonne in sortie, colonne
    probas = sortie[["p5", "p15", "p30"]]
    assert ((probas >= 0) & (probas <= 1)).all().all()
    assert np.isclose(sum(modele.fusion.poids), 1.0) and min(modele.fusion.poids) >= 0
    garde = ~test["exclu"].astype(bool)
    pr = validation.pr_auc(test["y30"][garde], sortie["p30"][garde])
    base = test["y30"][garde].mean()
    assert pr > 10 * base, f"la fusion classe mieux que le hasard ({pr:.3f} contre {base:.4f})"
    defaut = sortie[sortie["scenario"].notna()]
    assert set(defaut["scenario"]) <= set(ACTIONS)
    assert modele.expliquer(test)[0][1] > 0


def test_moteur_enregistre_et_recharge():
    modele = modele_moteur()
    with tempfile.TemporaryDirectory() as dossier:
        moteur = MoteurPredictif(SITE, {"Z2-MOT-01": modele}, racine=dossier)
        assert moteur.enregistrer({"essai": True}) == "v1"
        assert MoteurPredictif.charger(SITE, racine=dossier) is None, "rien en service"
        moteur.mettre_en_service("v1")
        relu = MoteurPredictif.charger(SITE, racine=dossier)
        assert [v["en_service"] for v in relu.versions()] == [True]
    test = campagnes()[3]["Z2-MOT-01"].iloc[:500]
    assert relu.version == "v1"
    assert np.allclose(relu.modeles["Z2-MOT-01"].predire(test)["p30"], modele.predire(test)["p30"])


def test_apprentissage_en_ligne_seulement_sur_etiquettes_humaines():
    modele = modele_moteur()
    test = campagnes()[3]["Z2-MOT-01"].iloc[:200]
    vus_avant = modele.ae.vus
    classes = [None] * 200
    classes[10:20] = ["C0"] * 10
    classes[50] = "C4"
    assert modele.apprendre_en_ligne(test, classes) == 11
    assert modele.ae.vus == vus_avant + 10, "seules les minutes validées normales (C0) entrent"


def test_derive_detectee_par_adwin():
    suivi = SurveillanceDerive()
    alea = np.random.default_rng(3)
    for k, v in enumerate(np.r_[alea.normal(0, 1, 1500), alea.normal(3, 1, 500)]):
        suivi.ajouter(v, k)
    assert suivi.derives and min(suivi.derives) >= 1500


def test_validation_decoupage_et_indicateurs():
    app, val, test = validation.decouper(list(range(10)))
    assert (app, val, test) == (list(range(6)), [6, 7], [8, 9])
    r = validation.classification([1, 1, 0, 0], [0.9, 0.2, 0.8, 0.1], 0.5)
    assert r["sensibilite"] == 0.5 and r["precision"] == 0.5
    instants = np.arange(0, 7200, 60.0)
    alerte = (instants >= 3000) & (instants < 3600)
    ev = validation.evenements(instants, alerte, [3600.0])
    assert ev["anticipes"] == 1 and ev["delai_median_min"] == 10 and ev["faux_positifs"] == 0
    seuil = validation.choisir_seuil_evenements([(instants, instants / 7200, [3600.0])], 1800)
    assert 0 < seuil < 3600 / 7200


def test_fusion_refuse_de_s_apprendre_sans_evenement():
    fusion = Fusion()
    zeros = np.zeros(100)
    try:
        fusion.apprendre(zeros, zeros, zeros, np.zeros((100, 3)), {5: zeros, 15: zeros, 30: zeros})
        raise AssertionError("une fusion sans événement doit être refusée")
    except ValueError as souci:
        assert "Trop peu" in str(souci)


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
