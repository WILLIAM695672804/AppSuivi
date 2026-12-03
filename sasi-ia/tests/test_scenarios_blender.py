"""Tests des scénarios du jumeau Blender (jumeau_blender/scenarios).

Python seul : ni Blender, ni serveur de messages. Un scénario qui ne respecte
pas le contrat, ou dont la solution de référence annonce un niveau que la
physique n'atteint pas, fausserait la comparaison avec l'IA.
"""

import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ia.site import Site
from integration import contrat, referentiel
from integration.verificateur import Verificateur
from jumeau_blender import scenarios

SITE = Site.charger("brasserie")
OBJETS = scenarios.objets_maquette()


def messages(fiche):
    deroulement = scenarios.Deroulement(fiche, SITE)
    sortie = [deroulement.horloge()]
    while not deroulement.fini:
        sortie.extend(deroulement.messages(deroulement.avancer()))
    return sortie


def test_tous_les_scenarios_sont_valides():
    assert scenarios.chemins(), "aucun scénario dans jumeau_blender/scenarios"
    for chemin in scenarios.chemins():
        erreurs, _ = scenarios.controler(scenarios.charger(chemin), SITE, OBJETS)
        assert not erreurs, f"{chemin.stem} : {erreurs}"


def test_le_niveau_attendu_est_celui_qu_atteint_la_panne():
    for chemin in scenarios.chemins():
        fiche = scenarios.charger(chemin)
        releve = scenarios.chronologie(fiche, SITE)
        atteint = "normal"
        for panne in fiche["pannes"]:
            r = releve[panne["equipement"]]
            niveau = "urgence" if r["urgence"] is not None else \
                "inspection" if r["inspection"] is not None else "normal"
            if contrat.NIVEAUX.index(niveau) > contrat.NIVEAUX.index(atteint):
                atteint = niveau
        assert fiche["solution"]["niveau_attendu"] == atteint, \
            f"{fiche['id']} : attendu {fiche['solution']['niveau_attendu']}, atteint {atteint}"


def test_le_flux_respecte_le_contrat():
    verificateur = Verificateur(SITE.identifiant, referentiel.depuis_site(SITE))
    for sujet, charge in messages(scenarios.charger("S6-NEP-marche-a-sec")):
        verificateur.examiner(sujet, json.dumps(charge))
    assert not verificateur.defauts, verificateur.rapport()


def test_un_scenario_rejoue_donne_les_memes_donnees():
    fiche = scenarios.charger("S5-CNV-bourrage")
    assert messages(fiche) == messages(fiche)


def test_chaque_panne_est_annoncee_au_debut_et_a_la_fin():
    fiche = scenarios.charger("S6-NEP-marche-a-sec")
    journal = [c for s, c in messages(fiche) if s.endswith("/jumeau/pannes")]
    for panne in fiche["pannes"]:
        evenements = [c["evenement"] for c in journal if c["id_panne"] == panne["id_panne"]]
        assert evenements == ["debut", "fin"], f"{panne['id_panne']} : {evenements}"


def test_les_horodatages_portent_l_heure_simulee():
    fiche = scenarios.charger("S5-CNV-bourrage")
    premier = next(c for s, c in messages(fiche) if s.endswith("/mesures"))
    assert premier["horodatage"] == fiche["debut"]


def test_un_scenario_mal_ecrit_est_refuse():
    fiche = scenarios.charger("S5-CNV-bourrage")
    mauvais = copy.deepcopy(fiche)
    mauvais["pannes"][0]["equipement"] = "Z9-XXX-01"
    mauvais["animations"].append({"type": "explosion", "objet": "Z5-CNV-01",
                                  "debut_min": 0, "fin_min": 1})
    mauvais["solution"]["niveau_attendu"] = "catastrophe"
    erreurs, _ = scenarios.controler(mauvais, SITE, OBJETS)
    texte = " ".join(erreurs)
    assert "Z9-XXX-01" in texte and "explosion" in texte and "catastrophe" in texte, erreurs


def test_les_cibles_des_animations_existent_dans_la_maquette():
    if OBJETS is None:
        return                       # maquette non construite : contrôle sans objet
    mauvais = copy.deepcopy(scenarios.charger("S5-CNV-bourrage"))
    mauvais["animations"][0]["objet"] = "OBJET-FANTOME"
    erreurs, _ = scenarios.controler(mauvais, SITE, OBJETS)
    assert any("OBJET-FANTOME" in e for e in erreurs), erreurs


# ------------------------------------------------- comparaison avec SASI
def _alerte(identifiant, equipement, niveau, minute, fiche):
    debut = scenarios.lire_instant(fiche["debut"]).timestamp() + minute * 60
    return {"id": identifiant, "equipement": equipement, "niveau": niveau,
            "etat": "ouverte", "debut": debut, "cause": "Montée brutale : blocage"}


def test_une_panne_detectee_a_temps_donne_un_succes():
    fiche = scenarios.charger("S5-CNV-bourrage")         # panne à +30 min, 15 min visées
    comparaison = scenarios.Comparaison(fiche)
    comparaison.noter_alerte(_alerte("A-1", "Z5-CNV-01", "urgence", 38, fiche), 40)
    bilan = comparaison.bilan()
    assert bilan["verdict"] == "réussi", bilan
    assert bilan["pannes"][0]["delai_min"] == 8.0
    assert bilan["pannes"][0]["cause_ia"] == "Montée brutale : blocage"


def test_une_detection_tardive_ou_absente_est_signalee():
    fiche = scenarios.charger("S5-CNV-bourrage")
    tardive = scenarios.Comparaison(fiche)
    tardive.noter_alerte(_alerte("A-1", "Z5-CNV-01", "urgence", 50, fiche), 50)
    assert tardive.bilan()["verdict"] == "partiel"
    assert scenarios.Comparaison(fiche).bilan()["verdict"] == "échec"


def test_une_alerte_hors_panne_est_une_fausse_alerte():
    fiche = scenarios.charger("S0-journee-normale")
    comparaison = scenarios.Comparaison(fiche)
    comparaison.noter_alerte(_alerte("A-1", "Z1-MOU-01", "inspection", 600, fiche), 600)
    comparaison.noter_alerte(_alerte("A-2", "Z1-ELV-01", "surveillance", 610, fiche), 610)
    bilan = comparaison.bilan()
    assert bilan["verdict"] == "échec"
    assert [f["equipement"] for f in bilan["fausses_alertes"]] == ["Z1-MOU-01"], \
        "un simple signalement de surveillance n'est pas une fausse alerte"


def test_une_alerte_heritee_du_scenario_precedent_est_ignoree():
    fiche = scenarios.charger("S0-journee-normale")
    comparaison = scenarios.Comparaison(fiche)
    comparaison.noter_alerte(_alerte("A-9", "Z5-CNV-01", "urgence", -600, fiche), 0)
    comparaison.noter_niveaux({"Z5-CNV-01": "urgence"}, 0)
    bilan = comparaison.bilan()
    assert bilan["verdict"] == "réussi" and bilan["alertes_recues"] == 0, bilan
    assert comparaison.niveaux["Z5-CNV-01"] == "urgence", "la maquette montre l'état réel de SASI"


def test_le_scenario_part_du_regime_etabli():
    """Lancé en plein poste, un équipement en marche est déjà chaud à la minute 0."""
    fiche = scenarios.charger("S5-CNV-bourrage")         # 07:30, conditionnement depuis 6 h
    premier = scenarios.Deroulement(fiche, SITE).avancer()
    plage_basse = SITE.equipements["Z5-PAS-01"]["plage_basse"]
    assert premier["minute"] == 0.0
    assert premier["temperatures"]["Z5-PAS-01"] >= plage_basse - 2, premier["temperatures"]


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
