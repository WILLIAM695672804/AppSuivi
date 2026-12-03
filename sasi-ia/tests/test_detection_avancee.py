"""Tests des seuils conformes (I-01), de NETA (I-03), de la dérive (I-04) et de
l'émissivité (I-06). N'utilise que Python.
"""

import math
import random
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ia import emissivite, seuils
from ia.derive import SuiviDerive, suivre_serie
from ia.detection import DetecteurEquipement
from ia.retours import DERIVE, Registre

SEMAINE = 7 * 86400


# ---------------------------------------------------------------- I-01
def test_score_confirme_exige_la_duree():
    secondes = list(range(0, 300, 10))
    scores = [5.0 if 100 <= t <= 140 else 0.5 for t in secondes]      # 40 s seulement
    assert max(seuils.scores_confirmes(secondes, scores, 60)) < 1.0
    scores = [5.0 if 100 <= t <= 200 else 0.5 for t in secondes]      # 100 s
    assert max(seuils.scores_confirmes(secondes, scores, 60)) == 5.0


def test_episodes_proches_fusionnes():
    secondes = list(range(0, 3000, 10))
    confirmes = [2.0 if (500 <= t < 600 or 700 <= t < 800 or 2500 <= t < 2600) else 0.0
                 for t in secondes]
    episodes = seuils.pics(secondes, confirmes, fusion_s=300)
    assert len(episodes) == 2, episodes


def test_seuil_conforme_tient_l_objectif():
    random.seed(1)
    duree = 4 * SEMAINE
    pics = [(random.uniform(0, duree), random.uniform(1.0, 3.0)) for _ in range(40)]
    seuil, taux = seuils.seuil_conforme(pics, duree, duree, objectif_semaine=1.0,
                                        demi_vie_s=1e12)
    au_dessus = sum(1 for _, v in pics if v > seuil)
    assert (au_dessus + 1) / 4 <= 1.0 + 1e-9, (seuil, au_dessus)
    plus_bas, _ = seuils.seuil_conforme(pics, duree, duree, objectif_semaine=5.0,
                                        demi_vie_s=1e12)
    assert plus_bas < seuil, "un objectif plus tolérant donne un seuil plus bas"


def test_correction_plus_un_prudente():
    # 2 semaines, 1 seul pic : (1 + 1) / 2 = 1 → tenu ; avec objectif 0,9 → au-dessus du pic
    pics = [(SEMAINE, 2.5)]
    seuil, _ = seuils.seuil_conforme(pics, 2 * SEMAINE, 2 * SEMAINE, 0.9, demi_vie_s=1e12)
    assert seuil >= 2.5


def test_calibrage_insuffisant_declare():
    series = {"A": ([0, 10, 20], [0.1, 0.1, 0.1])}
    resultat = seuils.calibrer_zones(series, lambda e: 1, duree_s=3600, objectif_semaine=1.0)
    assert resultat["1"]["statut"] == "calibrage_insuffisant"
    assert resultat["1"]["facteur"] == 1.0, "seuils d'origine conservés"


def test_plancher_respecte():
    secondes = list(range(0, 14 * 86400, 600))
    series = {"A": (secondes, [0.2] * len(secondes))}
    resultat = seuils.calibrer_zones(series, lambda e: 2, duree_s=14 * 86400,
                                     objectif_semaine=1.0)
    assert resultat["2"]["surveillance"] == seuils.PLANCHER
    assert seuils.facteur_de(resultat, 2) == round(seuils.PLANCHER / 3.0, 4)
    assert seuils.facteur_de(resultat, 9) == 1.0


def _montee(detecteur, ecart, minutes=10):
    etat = None
    for i in range(minutes * 6):
        etat = detecteur.traiter(i * 10, 50 + ecart, 50)
    return etat


def test_facteur_relève_les_seuils():
    assert _montee(DetecteurEquipement("X", dispersion=1.0), 3.5)["niveau"] == "surveillance"
    releve = DetecteurEquipement("X", dispersion=1.0, facteur_seuils=1.5)
    assert _montee(releve, 3.5)["niveau"] == "information"


# ---------------------------------------------------------------- I-03
def _neta(ecart, charge=80.0, minutes=5):
    detecteur = DetecteurEquipement("Z4-ARM-01", dispersion=1.0, neta=True)
    etat = None
    for i in range(minutes * 6):
        etat = detecteur.traiter(i * 10, 40 + ecart, 40.0, mediane_jumeaux=40.0,
                                 charge_pct=charge)
    return etat


def test_neta_bornes():
    attendus = {0.9: "normal", 1.0: "information", 3.5: "information", 4.0: "inspection",
                15.0: "inspection", 15.1: "urgence"}
    for ecart, classe in attendus.items():
        etat = _neta(ecart)
        assert etat["neta"]["classe"] == classe, (ecart, etat["neta"])


def test_neta_regle_des_40_pour_cent():
    assert _neta(20.0, charge=39.0)["neta"]["classe"] == "information"
    assert not _neta(20.0, charge=39.0)["neta"]["charge_suffisante"]
    assert _neta(20.0, charge=40.0)["neta"]["classe"] == "urgence"


def test_neta_confirme_dans_la_duree():
    detecteur = DetecteurEquipement("Z4-ARM-01", dispersion=10.0, neta=True)
    etat = detecteur.traiter(0, 60, 40.0, mediane_jumeaux=40.0, charge_pct=80)
    assert etat["niveau"] == "normal", "un instant isolé ne suffit pas"


def test_neta_a_charge_egale():
    """Une phase plus chaude parce que plus chargée n'est pas un défaut NETA."""
    detecteur = DetecteurEquipement("Z4-ARM-01-B", dispersion=1.0, neta=True)
    etat = None
    for i in range(30):
        # 8 °C de plus que les jumelles, mais le modèle l'attendait (charge plus forte)
        etat = detecteur.traiter(i * 10, 48.0, 47.8, mediane_jumeaux=40.0, charge_pct=90,
                                 mediane_ecarts_jumeaux=0.1)
    assert etat["neta"]["classe"] == "normal", etat["neta"]
    defaut = DetecteurEquipement("Z4-ARM-01-B", dispersion=1.0, neta=True)
    for i in range(30):
        etat = defaut.traiter(i * 10, 48.0, 41.0, mediane_jumeaux=40.0, charge_pct=90,
                              mediane_ecarts_jumeaux=0.0)
    assert etat["neta"]["classe"] == "inspection", etat["neta"]


# ---------------------------------------------------------------- I-06
def test_emissivite_identite_et_correction():
    assert abs(emissivite.corriger(80.0, 1.0, 25.0) - 80.0) < 1e-9
    # surface peu émissive devant un décor plus froid : l'objet est plus chaud qu'il ne paraît
    assert emissivite.corriger(40.0, 0.5, 25.0) > 50.0
    assert emissivite.corriger(40.0, None, 25.0) == 40.0


def test_fiabilite_inox():
    assert not emissivite.fiabilite({"surface": "inox_brillant"})["fiable"]
    assert emissivite.fiabilite({"surface": "ruban_mat"})["fiable"]
    assert emissivite.fiabilite({})["fiable"]
    assert emissivite.fiabilite({"surface": "inox_brillant", "emissivite": 0.95})["fiable"]


def test_mesure_peu_fiable_plafonnee_sauf_seuil_fixe():
    detecteur = DetecteurEquipement("X", dispersion=1.0, seuil_fixe_urgence=200)
    etat = None
    for i in range(60):
        etat = detecteur.traiter(i * 10, 70, 50, mesure_fiable=False)
    assert etat["niveau"] == "surveillance" and etat["plafonne_fiabilite"], etat["niveau"]
    etat = detecteur.traiter(700, 210, 50, mesure_fiable=False)
    assert etat["niveau"] == "urgence", "le seuil fixe d'urgence passe toujours"


# ---------------------------------------------------------------- I-04
def _serie(jours, pente_par_heure=0.0, debut_derive_h=None, graine=3):
    random.seed(graine)
    secondes, residus = [], []
    for k in range(int(jours * 24 * 60)):         # une mesure par minute
        t = k * 60
        heures = t / 3600
        decalage = 0.0
        if debut_derive_h is not None and heures > debut_derive_h:
            decalage = pente_par_heure * (heures - debut_derive_h)
        cycle = 0.3 * math.sin(2 * math.pi * heures / 24)
        secondes.append(t)
        residus.append(random.gauss(0, 0.8) + cycle + decalage)
    return secondes, residus


def test_aucune_derive_sur_30_jours_sains():
    for graine in (3, 5, 8):
        secondes, residus = _serie(30, graine=graine)
        assert suivre_serie("X", secondes, residus) is None, graine


def test_derive_lente_decelee_en_moins_de_48_h():
    secondes, residus = _serie(20, pente_par_heure=0.1, debut_derive_h=5 * 24)
    derive = suivre_serie("X", secondes, residus)
    assert derive is not None
    retard_h = (derive["detectee"] - 5 * 86400) / 3600
    assert retard_h < 48, retard_h


def test_derive_consignee_hors_apprentissage():
    with tempfile.TemporaryDirectory() as dossier:
        registre = Registre("SIM01", dossier=dossier)
        registre.ajouter_derive("Z1-ELV-01", 1000, 5000, "Encrassement probable")
        assert registre.resume()["derives"] == 1
        assert registre.par_genre(DERIVE)[0]["par"] == "systeme"


def test_suivi_ignore_avant_reference():
    suivi = SuiviDerive("X")
    for k in range(48 * 60):
        assert suivi.ajouter(k * 60, 5.0) is None, "pas de jugement sans référence"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    echecs = 0
    for t in tests:
        try:
            t()
            print(f"  OK   {t.__name__}")
        except AssertionError as e:
            echecs += 1
            print(f"  ECHEC {t.__name__} : {e}")
    print(f"\n{len(tests) - echecs}/{len(tests)} tests réussis")
    sys.exit(1 if echecs else 0)
