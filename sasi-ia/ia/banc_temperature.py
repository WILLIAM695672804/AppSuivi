"""Banc de non-régression de l'IA de température : rejouer une version sur un lot d'examen.

Une version archivée (modeles/<site>/versions/vN) est rechargée telle quelle,
avec ses calibrages et ses seuils, puis passée sur un lot d'examen. Le résumé
garde chaque décision, panne par panne : détectée ou non, délai, niveau
atteint, cause proposée. C'est ce qui permet de comparer le raisonnement de
deux versions, et pas seulement leurs scores.
"""

from collections import Counter
import pandas as pd

from ia import chaine, evaluation, modeles_en_service


def preparer(nom_lot, pas_secondes=10):
    lot, _ = chaine.controler_lot(chaine.charger_lot(nom_lot, pas_secondes=pas_secondes))
    return chaine.ajouter_entrees(lot)


def evaluer_version(site, version, nom_lot, lot=None):
    """Résumé d'une version sur un lot d'examen (journal des pannes obligatoire)."""
    modeles, calibrages = modeles_en_service.charger(site, version)
    seuils = modeles_en_service.charger_seuils(site, version)
    lot = preparer(nom_lot) if lot is None else lot
    episodes, depart, etats = chaine.detecter(lot, modeles, calibrages,
                                              facteurs=chaine.facteurs_par_equipement(seuils))
    episodes = chaine.expliquer_episodes(episodes, etats, lot, modeles)
    resultat = evaluation.evaluer_episodes(episodes, chaine.fenetres_journal(depart, nom_lot))
    return {
        "version": version, "lot": nom_lot,
        "evenements": [{"id": f["id"], "equipement": f["equipement"], "type": f["type"],
                        "detecte": bool(f["detectee"]),
                        "delai_s": None if f["delai_s"] is None else float(f["delai_s"]),
                        "niveau": f["niveau"], "cause": f["cause_type"]}
                       for f in resultat["detail"]],
        "fausses_alertes": int(resultat["fausses_alertes"]),
        "fausses_par_equipement": dict(Counter(str(e["equipement"])
                                               for e in resultat["detail_fausses"])),
        "delai_median_s": resultat["delai_median_s"],
        "causes": resultat["causes"],
    }


def entrainer_cumulatif(site, lots_sains, journal=print):
    """Entraîne une version sur plusieurs lots sains (génération 0, puis lots neufs).

    Les entrées calculées (minutes depuis le démarrage…) le sont lot par lot,
    puis les lots sont réunis : leurs périodes ne se recouvrent pas. Les
    retours du terrain s'appliquent comme pour un entraînement ordinaire. La
    version est enregistrée sans être mise en service.
    """
    from ia import retours
    parties = []
    for nom in lots_sains:
        lot = preparer(nom, pas_secondes=60)
        journal(f"    lot {nom} : {len(lot):,} mesures".replace(",", " "))
        if len(lots_sains) > 1:
            lot[chaine.COLONNE_LOT] = nom          # calibrage lot par lot
        parties.append(lot)
    lot_a = pd.concat(parties, ignore_index=True).sort_values(["equipement", "horodatage"])
    registre = retours.Registre(site)
    lot_a, _ = retours.mesures_apprenables(lot_a, registre)
    modeles, erreurs = chaine.entrainer_par_famille(lot_a)
    calibrages = chaine.calibrer_par_equipement(lot_a, modeles)
    seuils = chaine.calibrer_seuils(lot_a, modeles, calibrages)
    periode = f"{lot_a['horodatage'].min():%d/%m/%Y} au {lot_a['horodatage'].max():%d/%m/%Y}"
    cible = modeles_en_service.enregistrer(
        site, modeles, calibrages, chaine.ENTREES, erreurs, en_service=False,
        periode=periode, mesures=len(lot_a), retours=registre.resume()["total"], seuils=seuils)
    return cible.name, erreurs
