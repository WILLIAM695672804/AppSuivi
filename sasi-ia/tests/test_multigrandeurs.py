"""Brasserie multigrandeurs : une seule usine pour les deux moteurs d'IA.

Vérifie que les 17 équipements sont instrumentés, que le jumeau SFPP les simule
(campagnes d'entraînement) et que les capteurs virtuels déduisent, en service,
les mêmes grandeurs des trames thermiques que reçoit l'IA de température."""

import json
import sys
from pathlib import Path

import numpy as np

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RACINE / "jumeau_blender"))

from ia.site import Site                                  # noqa: E402
from sfpp import jumeau, physique_plage                   # noqa: E402
from sfpp.capteurs_virtuels import CapteursVirtuels, defaut_de  # noqa: E402
from sfpp.grandeurs import GRANDEURS, grandeurs_de        # noqa: E402

SITE = Site.charger("brasserie")


def test_tous_les_equipements_sont_instrumentes():
    assert SITE.donnees.get("physique") == "plage"
    for ident, fiche in SITE.equipements.items():
        grandeurs = grandeurs_de(fiche)
        assert "temperature_thermique" in grandeurs, ident
        assert len(grandeurs) >= 3, (ident, grandeurs)
        assert all(g in GRANDEURS for g in grandeurs), (ident, grandeurs)
        assert physique_plage.seuil_feu(fiche) > fiche["plage_haute"], ident


def test_campagne_courte_de_la_brasserie():
    plan = jumeau.planifier(SITE, "T", jours=4, graine=3, defauts_par_equipement=2,
                            part_vers_feu=1.0, feux_min=1)
    resultats = jumeau.simuler(SITE, plan)
    assert set(resultats) == set(SITE.liste())
    feux = 0
    for ident, tableau in resultats.items():
        for g in grandeurs_de(SITE.equipements[ident]):
            assert g in tableau, (ident, g)
        assert {"classe", "y5", "y15", "y30", "exclu"} <= set(tableau.columns)
        feux += len(tableau.attrs["instants_feu"])
    assert feux >= 5, feux


def test_temperature_normale_identique_au_simulateur():
    """Hors panne, la caméra du scénario S0 suit la température attendue : pas de faux défaut."""
    import scenarios as sc
    fiche = json.loads((RACINE / "jumeau_blender/scenarios/S0-journee-normale.json").read_text("utf-8"))
    deroulement = sc.Deroulement(fiche, SITE)
    virtuels = CapteursVirtuels(SITE)
    actives = total = 0
    while (instant := deroulement.avancer()) is not None and deroulement.ecoule_s <= deroulement.fin_s:
        for sujet, message in deroulement.messages(instant):
            virtuels.recevoir(sujet, message)
        if deroulement.ecoule_s > 0 and deroulement.ecoule_s % 600 == 0:
            for ident in SITE.liste():
                if len(virtuels.tampons[ident]) < 30:
                    continue
                t, camera, marche, charge, t_amb, _ = np.array(virtuels.tampons[ident]).T
                f = SITE.equipements[ident]
                normale = physique_plage.temperature_attendue(SITE, f, marche, charge, t_amb,
                                                               initial=camera[0])
                chaleur = 1.15 * (physique_plage.seuil_feu(f) - f["plage_haute"])
                total += 1
                actives += (camera[-1] - normale[-1]) / chaleur >= 0.08
    assert total > 100, total
    assert actives / total < 0.05, (actives, total)


def test_capteurs_virtuels_suivent_un_roulement():
    """S1 : la vibration haute fréquence de l'élévateur monte avec l'échauffement."""
    import scenarios as sc
    fiche = json.loads((RACINE / "jumeau_blender/scenarios/S1-ELV-roulement.json").read_text("utf-8"))
    deroulement = sc.Deroulement(fiche, SITE)
    virtuels = CapteursVirtuels(SITE)
    suivi = []
    while (instant := deroulement.avancer()) is not None and deroulement.ecoule_s <= deroulement.fin_s:
        for sujet, message in deroulement.messages(instant):
            for sujet_g, grandeurs in virtuels.recevoir(sujet, message):
                assert sujet_g.endswith("/grandeurs")
                if grandeurs["equipement"] == "Z1-ELV-01":
                    suivi.append(grandeurs["valeurs"])
    assert len(suivi) > 100
    en_marche = [v for v in suivi if v.get("courant", 0) > 5]
    froids = [v["vib_bande_4"] for v in en_marche if v["temperature_thermique"] < 65]
    chauds = [v["vib_bande_4"] for v in en_marche if v["temperature_thermique"] > 85]
    assert froids and chauds
    assert np.median(chauds) > 3 * np.median(froids), (np.median(froids), np.median(chauds))


def test_correspondance_des_pannes():
    assert defaut_de("friction_roulement", "MOT") == "defaut_roulement"
    assert defaut_de("derive_froid", "POM") == "fuite_fluide"
    assert defaut_de("chauffe_a_vide", "RES") == "emballement_resistance"
    for famille, defauts in physique_plage.DEFAUTS.items():
        assert all(d in jumeau.DUREES_DEFAUT_H for d in defauts), famille


def test_le_site_pilote_reste_inchange():
    pilote = Site.charger("sfpp_pilote")
    assert not jumeau.par_plage(pilote)
    assert jumeau.defauts_de(pilote, "SIL") == jumeau.DEFAUTS["SIL"]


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
