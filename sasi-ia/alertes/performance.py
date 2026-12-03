"""Performance du système d'alerte, selon ISA-18.2 et EEMUA 191 (A-01).

Les responsables sécurité jugent un système d'alarme sur quelques indicateurs
reconnus. Ce fichier les calcule à partir de l'historique des alertes et des
suspensions, et les compare aux cibles publiées :

  - alertes par heure et par opérateur : au plus 6 (cible), 12 (limite) ;
  - inondations : plus de 10 alertes nouvelles en 10 minutes ; moins de 1 %
    du temps en inondation ;
  - alertes oscillantes : même équipement, 3 alertes ou plus en une heure ;
    cible zéro ;
  - répartition des priorités : environ 80 % basse, 15 % moyenne, 5 % haute ;
  - mises en sommeil : nombre et durée, car un recours massif masque les
    défauts au lieu de les corriger.

Ces cibles viennent de synthèses secondaires d'ISA-18.2 (Emerson, ABB) ; elles
sont à confirmer dans le texte de la norme. Ce fichier n'utilise que Python.
"""

from statistics import median

CIBLE_PAR_HEURE = 6
LIMITE_PAR_HEURE = 12
FENETRE_INONDATION_S = 600
SEUIL_INONDATION = 10
SEUIL_FIN_INONDATION = 5
CIBLE_PART_INONDATION = 0.01
FENETRE_OSCILLATION_S = 3600
SEUIL_OSCILLATION = 3
REPARTITION_CIBLE = {"basse": 0.80, "moyenne": 0.15, "haute": 0.05}
PRIORITE = {"information": "basse", "surveillance": "basse",
            "inspection": "moyenne", "urgence": "haute"}


def _statut(valeur, cible, limite):
    if valeur is None:
        return "sans donnée"
    if valeur <= cible:
        return "conforme"
    if valeur <= limite:
        return "à surveiller"
    return "hors cible"


def inondations(debuts):
    """Périodes d'inondation à partir des instants de création (EEMUA 191).

    Début : 10 minutes à partir d'une création contiennent plus de 10 créations.
    Prolongation : tant que les 10 minutes qui suivent la dernière création de
    l'inondation en contiennent au moins 5. Fin : la dernière de ces créations.
    """
    t = sorted(debuts)
    n, i, periodes = len(t), 0, []
    while i < n:
        j = i
        while j < n and t[j] - t[i] <= FENETRE_INONDATION_S:
            j += 1
        if j - i <= SEUIL_INONDATION:
            i += 1
            continue
        k = j - 1
        while True:
            m = k + 1
            while m < n and t[m] - t[k] <= FENETRE_INONDATION_S:
                m += 1
            if m - (k + 1) < SEUIL_FIN_INONDATION:
                break
            k = m - 1
        periodes.append({"debut": t[i], "fin": t[k], "alertes": k - i + 1})
        i = k + 1
    return periodes


def oscillantes(alertes):
    """Équipements qui ont ouvert 3 alertes ou plus en moins d'une heure."""
    par_equipement = {}
    for alerte in alertes:
        par_equipement.setdefault(alerte["equipement"], []).append(alerte["debut"])
    resultat = []
    for equipement, instants in par_equipement.items():
        instants.sort()
        pire = 0
        for i, t in enumerate(instants):
            pire = max(pire, sum(1 for u in instants[i:] if u - t <= FENETRE_OSCILLATION_S))
        if pire >= SEUIL_OSCILLATION:
            resultat.append({"equipement": equipement, "alertes_en_une_heure": pire})
    return sorted(resultat, key=lambda r: -r["alertes_en_une_heure"])


def _delai_acquittement(alerte):
    for evenement in alerte.get("evenements") or []:
        if evenement.get("type") == "acquittement":
            instant = evenement.get("secondes") or evenement.get("t")
            if instant is not None:
                return instant - alerte["debut"]
    return None


def calculer(alertes, debut, fin, operateurs=1, suspensions=None):
    """Indicateurs sur la période [debut, fin], en secondes.

    alertes      : résumés d'alertes (moteur.resume() ou API), « debut » en secondes
    operateurs   : nombre de postes qui reçoivent les alertes
    suspensions  : journal des suspensions (moteur.journal_suspensions)
    """
    operateurs = max(int(operateurs or 1), 1)
    duree_h = max((fin - debut) / 3600.0, 1e-9)
    retenues = [a for a in alertes if a.get("debut") is not None and debut <= a["debut"] <= fin]
    debuts = [a["debut"] for a in retenues]

    par_heure = len(retenues) / duree_h / operateurs
    pire_10_min = 0
    triees = sorted(debuts)
    for i, t in enumerate(triees):
        pire_10_min = max(pire_10_min, sum(
            1 for u in triees[i:] if u - t <= FENETRE_INONDATION_S))

    periodes = inondations(debuts)
    temps_inondation = sum(p["fin"] - p["debut"] + FENETRE_INONDATION_S for p in periodes)
    part_inondation = min(temps_inondation / (fin - debut), 1.0) if fin > debut else 0.0

    repartition = {"basse": 0, "moyenne": 0, "haute": 0}
    for alerte in retenues:
        repartition[PRIORITE.get(alerte.get("niveau"), "basse")] += 1
    total = len(retenues) or 1
    parts = {clef: valeur / total for clef, valeur in repartition.items()}
    ecart_repartition = max(abs(parts[c] - REPARTITION_CIBLE[c]) for c in parts) if retenues else None

    compte = {}
    for alerte in retenues:
        compte[alerte["equipement"]] = compte.get(alerte["equipement"], 0) + 1
    dix_premiers = sorted(compte.items(), key=lambda e: -e[1])[:10]
    part_dix_premiers = (sum(n for _, n in dix_premiers) / len(retenues)) if retenues else None

    delais = [d for d in (_delai_acquittement(a) for a in retenues) if d is not None]
    jugees = [a for a in retenues if a.get("justifiee") is not None]
    justifiees = sum(1 for a in jugees if a.get("justifiee"))

    sommeils = []
    for fiche in suspensions or []:
        if fiche.get("debut") is None or fiche["debut"] > fin:
            continue
        fin_effective = fiche.get("fin") or min(fiche.get("fin_prevue") or fin, fin)
        if fin_effective < debut:
            continue
        sommeils.append({**fiche, "duree_s": max(fin_effective - max(fiche["debut"], debut), 0)})
    par_type = {}
    for fiche in sommeils:
        ligne = par_type.setdefault(fiche["type"], {"nombre": 0, "duree_h": 0.0})
        ligne["nombre"] += 1
        ligne["duree_h"] += fiche["duree_s"] / 3600.0

    liste_oscillantes = oscillantes(retenues)
    return {
        "periode": {"debut": debut, "fin": fin, "heures": round(duree_h, 2),
                    "operateurs": operateurs},
        "alertes": len(retenues),
        "indicateurs": [
            {"clef": "par_heure", "libelle": "Alertes par heure et par opérateur",
             "valeur": round(par_heure, 2), "cible": f"≤ {CIBLE_PAR_HEURE}",
             "statut": _statut(par_heure, CIBLE_PAR_HEURE, LIMITE_PAR_HEURE)},
            {"clef": "pire_10_min", "libelle": "Pire rafale sur 10 minutes",
             "valeur": pire_10_min, "cible": f"≤ {SEUIL_INONDATION}",
             "statut": _statut(pire_10_min, SEUIL_INONDATION, 2 * SEUIL_INONDATION)},
            {"clef": "part_inondation", "libelle": "Part du temps en inondation",
             "valeur": round(100 * part_inondation, 2), "unite": "%",
             "cible": f"< {int(100 * CIBLE_PART_INONDATION)} %",
             "statut": _statut(part_inondation, CIBLE_PART_INONDATION, 5 * CIBLE_PART_INONDATION)},
            {"clef": "oscillantes", "libelle": "Équipements à alertes oscillantes",
             "valeur": len(liste_oscillantes), "cible": "0",
             "statut": _statut(len(liste_oscillantes), 0, 5)},
            {"clef": "repartition", "libelle": "Écart à la répartition 80 / 15 / 5",
             "valeur": None if ecart_repartition is None else round(100 * ecart_repartition, 1),
             "unite": "points", "cible": "≤ 10 points",
             "statut": _statut(ecart_repartition, 0.10, 0.25)},
            {"clef": "dix_premiers", "libelle": "Part des 10 équipements les plus bavards",
             "valeur": None if part_dix_premiers is None else round(100 * part_dix_premiers, 1),
             "unite": "%", "cible": "information", "statut": "information"},
        ],
        "repartition": {c: {"nombre": repartition[c], "part": round(100 * parts[c], 1),
                            "cible": int(100 * REPARTITION_CIBLE[c])} for c in repartition},
        "inondations": periodes,
        "oscillantes": liste_oscillantes,
        "plus_bavards": [{"equipement": e, "alertes": n} for e, n in dix_premiers],
        "acquittement": {"median_s": median(delais) if delais else None,
                         "mesures": len(delais)},
        "justification": {"jugees": len(jugees), "justifiees": justifiees,
                          "part_fausses": round(100 * (1 - justifiees / len(jugees)), 1)
                          if jugees else None},
        "suspensions": par_type,
    }
