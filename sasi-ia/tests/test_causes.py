"""Tests de la cause probable (I-02). N'utilise que Python.

Les courbes d'essai sont produites par la formule du simulateur lui-même
(outils/simulateur.py), avec un tirage d'intensité, de date de détection et de
bruit indépendant de la bibliothèque : le test mesure la cohérence de la
méthode, pas sa justesse sur un site réel.
"""

import math
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ia import causes
from outils import scenarios, simulateur


def fiche(famille, basse=40.0, haute=70.0):
    return {"famille": famille, "plage_basse": basse, "plage_haute": haute}


def courbe(type_panne, fiche_eq, temps_montee_min, alea, minutes_detection):
    """Écart observé, une mesure par minute, depuis 2 h avant la panne."""
    intensite = causes.intensite_typique(type_panne, fiche_eq) * alea.uniform(0.85, 1.15)
    debut = datetime(2026, 1, 1, 12, 0, 0)
    panne = ("P", "X", type_panne, debut, debut + timedelta(hours=24), intensite)
    tau = temps_montee_min * 60 / 3.0
    courant, instants, ecarts = 0.0, [], []
    for minute in range(-120, minutes_detection + 1):
        instant = debut + timedelta(minutes=minute)
        supplement, emballement = simulateur.supplement_panne(panne, instant)
        tau_effectif = 60.0 if emballement else tau
        courant += (supplement - courant) * (1 - math.exp(-60 / tau_effectif))
        instants.append(minute * 60.0)
        ecarts.append(courant + alea.gauss(0, 0.3))
    return instants, ecarts


def test_contrat_avec_le_catalogue_de_scenarios():
    references = dict(scenarios.REPERTOIRE, FROID=scenarios.FROID)
    bibliotheque = dict(causes.PAR_FAMILLE, FROID=causes.FROID)
    for famille, repertoire in references.items():
        attendus = {t[0]: (t[1], t[2]) for t in repertoire}
        assert bibliotheque[famille] == attendus, famille


def test_contrat_avec_les_formes_du_simulateur():
    debut = datetime(2026, 1, 1)
    for type_panne, entree in causes.BIBLIOTHEQUE.items():
        panne = ("P", "X", type_panne, debut, debut + timedelta(hours=48), 2.0)
        for heures in (0.01, 0.5, 1.0, 3.0, 8.0):
            attendu, _ = simulateur.supplement_panne(panne, debut + timedelta(hours=heures))
            assert abs(attendu - 2.0 * entree["forme"](heures)) < 1e-6, (type_panne, heures)


def test_classement_coherent_sur_tirages_independants():
    alea = random.Random(20261123)
    justes = total = indeterminees = 0
    for famille in ("MOT", "CHD", "POM"):
        for type_panne in causes.PAR_FAMILLE[famille]:
            for _ in range(6):
                detection = alea.randint(20, 150)
                instants, ecarts = courbe(type_panne, fiche(famille), 30, alea, detection)
                resultat = causes.classer(instants, ecarts, fiche(famille), 30)
                total += 1
                if resultat["type"] == "indeterminee":
                    indeterminees += 1
                elif resultat["type"] == type_panne:
                    justes += 1
    determinees = total - indeterminees
    assert determinees and justes / determinees >= 0.7, (justes, determinees, total)


def test_famille_a_une_seule_signature():
    alea = random.Random(4)
    instants, ecarts = courbe("point_chaud_phase", fiche("ARM", 30, 50), 30, alea, 120)
    resultat = causes.classer(instants, ecarts, fiche("ARM", 30, 50), 30)
    assert resultat["type"] == "point_chaud_phase" and resultat["probabilite"] == 1.0


def test_equipement_froid():
    assert causes.candidats({"famille": "POM", "plage_haute": -2}) == ("derive_froid",)


def test_indeterminee_sous_40_pour_cent():
    resultat = {"type": "indeterminee", "libelle": "Cause indéterminée : plusieurs "
                "signatures se ressemblent", "probabilite": 0.35}
    assert causes.phrase(resultat).startswith("Cause indéterminée")
    assert causes.phrase({"type": "friction_roulement", "probabilite": 0.72,
                          "libelle": causes.BIBLIOTHEQUE["friction_roulement"]["libelle"]}) \
        == "Friction de roulement probable (72 %)."


def test_trop_peu_de_points():
    assert causes.classer([0, 60], [0.1, 0.2], fiche("MOT")) is None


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
