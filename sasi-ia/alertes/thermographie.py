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
        etat = "sans mesure"
        if valeurs:
            etat = "conforme"
            if t_max > haute:
                etat = "à surveiller"
            if (inspection is not None and t_max >= inspection) or classe_neta(ecart_neta) in (
                    "inspection", "urgence"):
                etat = "à inspecter"
            if (urgence is not None and t_max >= urgence) or classe_neta(ecart_neta) == "urgence":
                etat = "critique"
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
        })
    ordre = {"critique": 0, "à inspecter": 1, "à surveiller": 2, "conforme": 3, "sans mesure": 4}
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
