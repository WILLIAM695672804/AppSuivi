"""Rapport périodique de thermographie (A-07).

Depuis 2023, la norme américaine NFPA 70B rend obligatoire une inspection
thermographique au moins annuelle des équipements électriques ; d'après Eaton,
l'édition 2026 reconnaît la surveillance continue comme une façon d'y
satisfaire. La norme ne s'impose pas au Cameroun, mais un assureur ou un
auditeur en comprend le format : pour chaque équipement, la température la
plus haute de la période, la part du temps hors de la plage normale, l'écart
électrique selon NETA, les alertes et les interventions.

Le calcul est séparé de l'affichage : il prend des séries de mesures, quelle
qu'en soit la source (base de données ou mémoire du serveur).
"""

from statistics import mean

from ia.detection import NETA_PALIERS


ORDRE_ETATS = {"critique": 0, "à inspecter": 1, "à surveiller": 2, "conforme": 3,
               "sans mesure": 4}


def classe_neta(ecart):
    if ecart is None:
        return None
    for palier, niveau in NETA_PALIERS:
        if (ecart > palier) if niveau == "urgence" else (ecart >= palier):
            return niveau
    return "normal"


def calculer(site, series, alertes=(), interventions=(), suspensions=(), debut=None, fin=None):
    """series : {equipement: [(secondes, t_max)]} ; renvoie le rapport en dictionnaire."""
    lignes, couverture = [], []
    for identifiant in site.liste():
        points = [(t, v) for t, v in series.get(identifiant, []) if v is not None
                  and (debut is None or t >= debut) and (fin is None or t <= fin)]
        basse, haute = site.plage(identifiant)
        inspection, urgence = site.seuils_fixes(identifiant)
        valeurs = [v for _, v in points]
        if points:
            couverture.append((points[0][0], points[-1][0]))
        au_dessus = sum(1 for v in valeurs if v > haute)
        ecart_neta = None
        jumeaux = site.jumeaux(identifiant)
        if jumeaux and points:
            autres = {j: dict(series.get(j, [])) for j in jumeaux}
            ecarts = []
            for t, v in points:
                voisins = sorted(a[t] for a in autres.values() if t in a)
                if len(voisins) >= 2:
                    milieu = len(voisins) // 2
                    mediane = (voisins[milieu] if len(voisins) % 2
                               else (voisins[milieu - 1] + voisins[milieu]) / 2)
                    ecarts.append(v - mediane)
            ecart_neta = max(ecarts) if ecarts else None
        siennes = [a for a in alertes if a.get("equipement") == identifiant]
        bons = [b for b in interventions if b.get("equipement") == identifiant]
        t_max = max(valeurs) if valeurs else None
        etat, motif = "sans mesure", "Aucune mesure sur la période."
        if valeurs:
            etat, motif = "conforme", f"Maximum dans la plage normale ({basse} à {haute} °C)."
            if t_max > haute:
                etat, motif = "à surveiller", f"Maximum au-dessus de la plage normale ({haute} °C)."
            # Une température « dans la plage » peut être anormale pour le moment
            # où elle est mesurée : l'IA l'a vu (écart à l'attendu). Une alerte
            # d'inspection ou d'urgence justifiée, ou pas encore jugée, compte donc.
            graves = [a for a in siennes if a.get("niveau") in ("inspection", "urgence")
                      and a.get("justifiee") is not False]
            if graves and ORDRE_ETATS[etat] > ORDRE_ETATS["à inspecter"]:
                pire = max(graves, key=lambda a: a.get("niveau") == "urgence")
                etat = "à inspecter"
                motif = (f"Alerte {pire.get('niveau')} {pire.get('id', '')} sur la période"
                         f"{', justifiée' if pire.get('justifiee') else ', non encore jugée'} : "
                         "la température était anormale pour le moment, même dans la plage.")
            if (inspection is not None and t_max >= inspection) or classe_neta(ecart_neta) in (
                    "inspection", "urgence"):
                etat = "à inspecter"
                motif = (f"Seuil d'inspection atteint ({inspection} °C)."
                         if inspection is not None and t_max >= inspection
                         else f"Écart NETA de {ecart_neta:.1f} °C avec les composants semblables.")
            if (urgence is not None and t_max >= urgence) or classe_neta(ecart_neta) == "urgence":
                etat = "critique"
                motif = (f"Seuil d'urgence atteint ({urgence} °C)."
                         if urgence is not None and t_max >= urgence
                         else f"Écart NETA de {ecart_neta:.1f} °C : anomalie majeure.")
        lignes.append({
            "equipement": identifiant, "nom": site.nom_equipement(identifiant),
            "zone": site.zone(identifiant), "famille": site.famille(identifiant),
            "plage": [basse, haute], "seuil_inspection": inspection, "seuil_urgence": urgence,
            "mesures": len(valeurs),
            "t_max": None if t_max is None else round(t_max, 1),
            "t_moyenne": round(mean(valeurs), 1) if valeurs else None,
            "part_hors_plage": round(100 * au_dessus / len(valeurs), 2) if valeurs else None,
            "ecart_neta_max": None if ecart_neta is None else round(ecart_neta, 1),
            "classe_neta": classe_neta(ecart_neta),
            "alertes": len(siennes),
            "alertes_justifiees": sum(1 for a in siennes if a.get("justifiee")),
            "interventions": len(bons),
            "suspensions": sum(1 for s in suspensions if identifiant in s.get("equipements", [])),
            "etat": etat,
            "motif": motif,
        })
    ordre = ORDRE_ETATS
    lignes.sort(key=lambda l: (ordre[l["etat"]], l["zone"], l["equipement"]))
    periode_reelle = ((min(c[0] for c in couverture), max(c[1] for c in couverture))
                      if couverture else (None, None))
    return {
        "site": {"id": site.identifiant, "nom": site.nom},
        "periode_demandee": [debut, fin],
        "periode_couverte": list(periode_reelle),
        "equipements": lignes,
        "synthese": {etat: sum(1 for l in lignes if l["etat"] == etat) for etat in ordre},
        "reference": ("Format inspiré de NFPA 70B (inspection thermographique périodique) ; "
                      "gravité électrique selon ANSI/NETA MTS, tableau 100.18."),
    }
