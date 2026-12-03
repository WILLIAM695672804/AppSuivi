"""Tests du service de l'IA en continu (ia/service.py).

Ils portent sur l'accord entre ce que le modèle a vu à l'entraînement
(ia/chaine.py) et ce que le service lui donne en production : un modèle juste
nourri d'entrées calculées autrement produit des alertes fausses.
"""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd

from ia import chaine
from ia.service import ServiceIA
from ia.site import Site

SITE = Site.charger("brasserie")
DEPART = datetime(2026, 9, 21, 21, 0, tzinfo=timezone.utc)


def iso(instant):
    return instant.strftime("%Y-%m-%dT%H:%M:%SZ")


def contexte(instant, etat, charge, equipement="Z5-ETQ-01"):
    return {"site": "SIM01", "horodatage": iso(instant),
            "equipements": [{"equipement": equipement, "etat": etat, "charge_pct": charge}]}


def service_avec(historique, equipement="Z5-ETQ-01"):
    """Service nourri d'un contexte par minute : [(minute, etat, charge), …]."""
    service = ServiceIA(SITE)
    for minute, etat, charge in historique:
        service.majorer_contexte(contexte(DEPART + timedelta(minutes=minute), etat, charge,
                                          equipement))
    return service


def secondes(minute):
    return (DEPART + timedelta(minutes=minute)).timestamp()


# ------------------------------------------------- charge moyenne sur 30 min
def test_juste_apres_un_arret_la_charge_moyenne_reste_celle_du_poste():
    """Le défaut d'origine : la charge instantanée (0) tenait lieu de moyenne,
    et l'IA attendait la température ambiante une minute après l'arrêt."""
    historique = [(m, "marche", 80) for m in range(0, 60)] + [(60, "arret", 0)]
    service = service_avec(historique)
    entrees = service._entrees("Z5-ETQ-01", secondes(61))
    assert entrees["etat_marche"] == 0
    assert 75 <= entrees["charge_moy_30min"] <= 80, entrees["charge_moy_30min"]


def test_la_moyenne_est_celle_de_l_entrainement():
    """Même calcul que ia/chaine.py (rolling « 30min » sur les mesures, la charge
    étant reportée sur chacune), comparé instant par instant."""
    historique = ([(m, "marche", 60 + (m % 7) * 5) for m in range(0, 90)]
                  + [(m, "arret", 0) for m in range(90, 130)])
    controles = (20, 45, 89, 91, 95, 110, 125)
    # Comme en production : le service ne connaît que le contexte déjà reçu.
    service, obtenus = ServiceIA(SITE), {}
    for minute, etat, charge in historique:
        service.majorer_contexte(contexte(DEPART + timedelta(minutes=minute), etat, charge))
        if minute in controles:
            obtenus[minute] = service._entrees("Z5-ETQ-01", secondes(minute))["charge_moy_30min"]

    lignes = []
    for pas in range(0, 130 * 6):                       # une mesure toutes les 10 s
        minute = pas / 6.0
        etat, charge = next((e, c) for m, e, c in reversed(historique) if m <= minute)
        lignes.append({"equipement": "Z5-ETQ-01",
                       "horodatage": pd.Timestamp(DEPART + timedelta(minutes=minute)),
                       "etat": etat, "charge_pct": float(charge), "t_max": 40.0})
    chaine.definir_site("brasserie")
    entrainement = chaine.ajouter_entrees(pd.DataFrame(lignes)).set_index("horodatage")

    for minute, obtenu in obtenus.items():
        instant = pd.Timestamp(DEPART + timedelta(minutes=minute))
        attendu = entrainement.loc[instant, "charge_moy_30min"]
        # contexte à la minute, mesures toutes les 10 s : écart d'échantillonnage
        assert abs(obtenu - attendu) < 1.5, f"minute {minute} : {obtenu:.1f} au lieu de {attendu:.1f}"


def test_sans_contexte_la_charge_courante_sert_de_moyenne():
    service = ServiceIA(SITE)
    assert service._entrees("Z5-ETQ-01", secondes(0))["charge_moy_30min"] == 0.0


def test_une_horloge_qui_recule_repart_de_zero():
    """Un rejeu ou un nouveau scénario peut revenir en arrière dans le temps :
    l'historique d'une autre journée ne doit pas fausser la moyenne."""
    service = service_avec([(m, "marche", 90) for m in range(0, 40)])
    service.majorer_contexte(contexte(DEPART - timedelta(hours=5), "marche", 20))
    entrees = service._entrees("Z5-ETQ-01", (DEPART - timedelta(hours=5)).timestamp())
    assert entrees["charge_moy_30min"] == 20


# ------------------------------------------------- de bout en bout, sans réseau
def test_un_arret_de_poste_ne_declenche_pas_d_alerte():
    """Scénario S6 rejoué dans le service : à 22 h, la chaufferie et la ligne de
    conditionnement s'arrêtent normalement. Aucune n'est en panne."""
    from ia.modeles_en_service import charger
    from jumeau_blender import scenarios

    modeles, calibrages = charger(SITE)
    service = ServiceIA(SITE, modeles, calibrages)
    deroulement = scenarios.Deroulement(scenarios.charger("S6-NEP-marche-a-sec"), SITE,
                                        prechauffer=False)
    niveaux = {}
    for instantane in list(deroulement.prechauffage()) + \
            [deroulement.avancer() for _ in range(40 * 6)]:     # jusqu'à 22 h 20
        for sujet, charge in deroulement.messages(instantane):
            if sujet.endswith("/contexte"):
                service.majorer_contexte(charge)
            elif sujet.endswith("/mesures") and instantane["minute"] >= 0:
                for zone in charge["zones"]:
                    etat = service.traiter({**zone, "horodatage": charge["horodatage"]})
                    if etat:
                        niveaux[zone["equipement"]] = max(
                            niveaux.get(zone["equipement"], 0),
                            ["normal", "information", "surveillance", "inspection",
                             "urgence"].index(etat["niveau"]))
    arretes = ["Z4-CHV-01", "Z5-ETQ-01", "Z5-PAS-01", "Z5-CNV-01"]
    fausses = {e: niveaux.get(e) for e in arretes if niveaux.get(e, 0) >= 3}
    assert not fausses, f"alerte d'inspection ou d'urgence à l'arrêt : {fausses}"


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
