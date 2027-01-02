"""Banc de non-régression du moteur prédictif : rejouer une version sur des campagnes d'examen.

Les campagnes ne sont pas archivées (plusieurs gigaoctets) : elles sont
régénérées par le jumeau à partir de leur graine, puis leur empreinte est
comparée à celle inscrite au registre. Si le jumeau a changé depuis, les
empreintes diffèrent et l'examen est déclaré non reproductible, au lieu de
comparer deux versions sur des données différentes.
"""

import numpy as np

from ia import generations
from sfpp import validation


def generer(site, premiere, nombre, jours, graine, journal=print):
    """Campagnes C<premiere+1>… ; graine = graine de la campagne C<premiere+1>."""
    import lancer_sfpp
    return lancer_sfpp.campagnes(site, nombre, jours, graine, journal, premiere=premiere)


def empreinte(campagnes):
    return generations.empreinte_tableaux(
        {f"{plan.nom}/{e}": t for plan, minutes in campagnes for e, t in minutes.items()})


def evenements_version(moteur, campagnes):
    """Résumé feu par feu : anticipé ou non, délai d'anticipation, fausses alertes."""
    evenements, fausses, par_equipement = [], 0, {}
    for plan, minutes in campagnes:
        for e, modele in sorted(moteur.modeles.items()):
            m = minutes[e]
            s = modele.predire(m)
            alerte = (s["p30"].to_numpy() >= modele.seuils["p30"]) & ~m["exclu"].astype(bool).to_numpy()
            instants = m.index.to_numpy(dtype=float)
            eps = validation.episodes(instants, alerte)
            feux = sorted(set(m["t_feu"].dropna().tolist()))
            r = validation.evenements(instants, alerte, feux)
            fausses += r["faux_positifs"]
            par_equipement[e] = par_equipement.get(e, 0) + int(r["faux_positifs"])
            for feu in feux:
                avant = [d for d, f in eps if d < feu and f >= feu - 86400]
                evenements.append({
                    "id": f"{plan.nom}/{e}/{int(feu)}", "equipement": e,
                    "detecte": bool(avant),
                    "delai_s": float(feu - min(avant)) if avant else None,
                    "niveau": None, "cause": None})
    return {"version": moteur.version, "evenements": evenements, "fausses_alertes": int(fausses),
            "fausses_par_equipement": {e: n for e, n in par_equipement.items() if n}}


def entrainer(site, app, val, journal=print):
    """Entraîne un moteur sur des campagnes (cumulatives) ; renvoie le moteur, non enregistré."""
    from lancer_sfpp import choisir_seuils
    from sfpp.moteur import ModeleEquipement, MoteurPredictif
    moteur = MoteurPredictif(site)
    for e in site.liste():
        journal(f"  équipement {e}")
        modele = ModeleEquipement(site, e).apprendre([m[e] for _, m in app], [m[e] for _, m in val])
        choisir_seuils(modele, [m[e] for _, m in val])
        moteur.modeles[e] = modele
    return moteur


def resume_examen(resume):
    """Chiffres lisibles d'un résumé (pour le registre)."""
    ev = resume["evenements"]
    delais = [x["delai_s"] for x in ev if x["detecte"]]
    return {"evenements": len(ev), "detectes": sum(x["detecte"] for x in ev),
            "delai_median_min": float(np.median(delais)) / 60 if delais else None,
            "fausses_alertes": resume["fausses_alertes"]}
