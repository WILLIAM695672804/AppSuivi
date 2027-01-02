"""Générations d'entraînement et banc de non-régression (méthode validée le 30/12/2026).

Principe (rapport « SASI - L'entraînement des IA ») :
  - la génération 0 est l'entraînement de référence, figé : graines, empreintes
    SHA-256 des données, versions des modèles, résultats sur ses examens ;
  - chaque génération suivante apprend sur toutes les données d'entraînement
    précédentes, plus des lots neufs tirés avec une graine nouvelle (cumulatif) ;
  - elle est jugée sur les examens figés de toutes les générations précédentes,
    puis sur un examen neuf, utilisé une seule fois, qui rejoint ensuite les
    examens figés ;
  - la comparaison porte sur les scores et sur chaque décision (panne par
    panne, feu par feu) ; la mise en service reste manuelle.

Ce module ne charge aucune bibliothèque lourde : registre, empreintes, tests
statistiques et verdicts. Les évaluations vivent dans ia/banc_temperature.py
et sfpp/banc.py.
"""

import hashlib
import json
import math
import secrets
import subprocess
from datetime import datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]

# Décisions du 30/12/2026 (partie 7 du rapport)
TOLERANCES = {
    "pannes_manquees_en_plus": 0,      # aucune panne manquée de plus
    "delai_median_allonge_s": 120,     # délai médian allongé de 2 min au plus
}
SEUIL_SIGNIFICATIF = 0.05              # gain retenu si p < 5 %
MOTEURS = ("temperature", "sfpp")


# ------------------------------------------------------------------ registre
def chemin_registre(site, racine=None):
    return Path(racine or RACINE) / "modeles" / f"{site.identifiant.lower()}_generations.json"


def lire(site, racine=None):
    chemin = chemin_registre(site, racine)
    if not chemin.exists():
        return {"site": site.identifiant, "tolerances": dict(TOLERANCES),
                "generations": [], "examens": {}}
    return json.loads(chemin.read_text("utf-8"))


def ecrire(site, registre, racine=None):
    chemin = chemin_registre(site, racine)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    temporaire = chemin.with_suffix(".tmp")
    temporaire.write_text(json.dumps(registre, ensure_ascii=False, indent=2, default=str), "utf-8")
    temporaire.replace(chemin)        # écriture atomique


def derniere(registre):
    return registre["generations"][-1] if registre["generations"] else None


def nouvelle_graine():
    """Graine imprévisible, inscrite ensuite dans la fiche de la génération."""
    return secrets.randbelow(2**31 - 2) + 1


def commit_git():
    """Version du code : « abc1234 » ou « abc1234+modifié » si l'arbre n'est pas propre."""
    try:
        court = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=RACINE,
                               capture_output=True, text=True, timeout=10).stdout.strip()
        sale = subprocess.run(["git", "status", "--porcelain", "--", "."], cwd=RACINE,
                              capture_output=True, text=True, timeout=10).stdout.strip()
        return f"{court}+modifié" if sale else (court or "inconnu")
    except (OSError, subprocess.SubprocessError):
        return "inconnu"


def maintenant():
    return datetime.now().isoformat(timespec="seconds")


# ------------------------------------------------------------------ empreintes
def empreinte_fichier(chemin):
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def empreinte_tableaux(tableaux):
    """Empreinte de tableaux pandas {nom: DataFrame} (campagnes du jumeau, régénérées)."""
    import pandas as pd
    h = hashlib.sha256()
    for nom in sorted(tableaux):
        t = tableaux[nom]
        h.update(nom.encode())
        h.update(",".join(map(str, t.columns)).encode())
        h.update(pd.util.hash_pandas_object(t, index=True).to_numpy().tobytes())
    return h.hexdigest()


# ------------------------------------------------------------------ examens
def declarer_examen(registre, identifiant, moteur, generation, nature, description):
    """nature : « fige » (comparaison) ou « neuf » (usage unique, puis figé)."""
    if identifiant in registre["examens"]:
        raise ValueError(f"Examen {identifiant} déjà déclaré")
    registre["examens"][identifiant] = {"moteur": moteur, "generation": generation,
                                        "nature": nature, "usages": [], **description}


def examens_figes(registre, moteur):
    return [i for i, e in registre["examens"].items()
            if e["moteur"] == moteur and e["nature"] == "fige"]


def noter_usage(registre, identifiant, generation):
    """Un examen neuf ne sert qu'à une génération : un second usage est refusé."""
    examen = registre["examens"][identifiant]
    if examen["nature"] == "neuf" and any(u != generation for u in examen["usages"]):
        raise PermissionError(f"Examen neuf {identifiant} déjà utilisé : il n'est plus neuf")
    if generation not in examen["usages"]:
        examen["usages"].append(generation)


def cloturer(registre, generation):
    """Fin d'une génération : ses examens neufs deviennent des examens figés."""
    for examen in registre["examens"].values():
        if examen["generation"] == generation and examen["nature"] == "neuf":
            examen["nature"] = "fige"


# ------------------------------------------------------------------ statistiques
def p_binomial(k, n):
    """p bilatéral exact d'un test du signe : k succès sur n, sous p = 1/2."""
    if n == 0:
        return 1.0
    k = min(k, n - k)
    queue = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * queue)


def mediane(valeurs):
    v = sorted(x for x in valeurs if x is not None)
    if not v:
        return None
    m = len(v) // 2
    return v[m] if len(v) % 2 else (v[m - 1] + v[m]) / 2


# ------------------------------------------------------------------ comparaison
def comparer(champion, challenger, plus_tot_meilleur=True, tolerances=None):
    """Compare deux résumés d'un même examen, décision par décision.

    Un résumé : {"evenements": [{"id", "detecte", "delai_s", "niveau", "cause"}],
                 "fausses_alertes": int}
    Pour l'IA de température, delai_s est le retard de détection (plus petit =
    mieux) ; pour le moteur, l'anticipation du feu (plus grand = mieux) :
    plus_tot_meilleur=False.
    """
    tol = {**TOLERANCES, **(tolerances or {})}
    a = {e["id"]: e for e in champion["evenements"]}
    b = {e["id"]: e for e in challenger["evenements"]}
    communs = sorted(set(a) & set(b))
    if set(a) != set(b):
        raise ValueError("Les deux résumés ne portent pas sur les mêmes événements")

    perdus = [i for i in communs if a[i]["detecte"] and not b[i]["detecte"]]
    gagnes = [i for i in communs if b[i]["detecte"] and not a[i]["detecte"]]
    manques_a = sum(1 for i in communs if not a[i]["detecte"])
    manques_b = sum(1 for i in communs if not b[i]["detecte"])

    signe = 1 if plus_tot_meilleur else -1
    paires = [(a[i]["delai_s"], b[i]["delai_s"]) for i in communs
              if a[i]["detecte"] and b[i]["detecte"]
              and a[i]["delai_s"] is not None and b[i]["delai_s"] is not None]
    mieux = sum(1 for x, y in paires if signe * (y - x) < -60)     # écart d'au moins 1 min
    moins_bien = sum(1 for x, y in paires if signe * (y - x) > 60)
    med_a = mediane([x for x, _ in paires])
    med_b = mediane([y for _, y in paires])
    allongement = signe * (med_b - med_a) if paires else 0.0

    changements = []
    for i in communs:
        x, y = a[i], b[i]
        motifs = []
        if x["detecte"] != y["detecte"]:
            motifs.append("détectée" if y["detecte"] else "manquée")
        if x.get("niveau") != y.get("niveau") and x["detecte"] and y["detecte"]:
            motifs.append(f"niveau {x.get('niveau')} → {y.get('niveau')}")
        if x.get("cause") != y.get("cause") and x["detecte"] and y["detecte"]:
            motifs.append(f"cause {x.get('cause')} → {y.get('cause')}")
        if (x["detecte"] and y["detecte"] and x["delai_s"] is not None
                and y["delai_s"] is not None and abs(y["delai_s"] - x["delai_s"]) >= 300):
            motifs.append(f"délai {x['delai_s'] / 60:+.0f} → {y['delai_s'] / 60:+.0f} min")
        if motifs:
            changements.append({"id": i, "equipement": y.get("equipement"), "motifs": motifs})

    fa, fb = champion["fausses_alertes"], challenger["fausses_alertes"]
    regressions = []
    if manques_b - manques_a > tol["pannes_manquees_en_plus"]:
        regressions.append(f"{manques_b - manques_a} panne(s) manquée(s) de plus "
                           f"({', '.join(perdus)})")
    if allongement > tol["delai_median_allonge_s"]:
        regressions.append(f"délai médian dégradé de {allongement / 60:.1f} min "
                           f"(tolérance {tol['delai_median_allonge_s'] / 60:.0f} min)")
    # Une hausse des fausses alertes n'est tolérée que si elle reste dans le bruit
    # du test du signe : au-delà, le challenger use la confiance des équipes.
    if fb > fa and p_binomial(fb, fa + fb) < SEUIL_SIGNIFICATIF:
        regressions.append(f"fausses alertes en hausse significative : {fa} → {fb} "
                           f"(p = {p_binomial(fb, fa + fb):.3f})")

    gains = {
        "detection": {"gagnes": len(gagnes), "perdus": len(perdus),
                      "p": p_binomial(len(gagnes), len(gagnes) + len(perdus))},
        "delai": {"mieux": mieux, "moins_bien": moins_bien,
                  "p": p_binomial(mieux, mieux + moins_bien)},
        "fausses_alertes": {"champion": fa, "challenger": fb, "p": p_binomial(fb, fa + fb)},
    }
    significatifs = []
    if len(gagnes) > len(perdus) and gains["detection"]["p"] < SEUIL_SIGNIFICATIF:
        significatifs.append("détection")
    if mieux > moins_bien and gains["delai"]["p"] < SEUIL_SIGNIFICATIF:
        significatifs.append("délai")
    if fb < fa and gains["fausses_alertes"]["p"] < SEUIL_SIGNIFICATIF:
        significatifs.append("fausses alertes")

    return {"evenements": len(communs),
            "detectes": {"champion": len(communs) - manques_a, "challenger": len(communs) - manques_b},
            "delai_median_s": {"champion": med_a, "challenger": med_b},
            "fausses_alertes": {"champion": fa, "challenger": fb},
            "fausses_par_equipement": {"champion": champion.get("fausses_par_equipement"),
                                       "challenger": challenger.get("fausses_par_equipement")},
            "regressions": regressions, "gains": gains, "gains_significatifs": significatifs,
            "changements": changements}


def verdict(comparaisons_figes, comparaison_neuf):
    """« promouvable », « equivalente » ou « refusee », avec ses motifs."""
    motifs = []
    for nom, c in list(comparaisons_figes.items()) + [("examen neuf", comparaison_neuf)]:
        if c is None:
            continue
        motifs += [f"{nom} : {r}" for r in c["regressions"]]
    if motifs:
        return {"verdict": "refusee", "motifs": motifs}
    if comparaison_neuf and comparaison_neuf["gains_significatifs"]:
        return {"verdict": "promouvable",
                "motifs": [f"gain démontré sur l'examen neuf : "
                           f"{', '.join(comparaison_neuf['gains_significatifs'])}"]}
    return {"verdict": "equivalente",
            "motifs": ["aucune régression, mais aucun gain démontré sur l'examen neuf"]}


# ------------------------------------------------------------------ rapport
LIBELLES = {"promouvable": "PROMOUVABLE", "equivalente": "ÉQUIVALENTE (non promue par défaut)",
            "refusee": "REFUSÉE"}


def fausses_par_zone(site, comparaison):
    """Lignes du tableau des fausses alertes par zone (champion → challenger)."""
    detail = comparaison.get("fausses_par_equipement") or {}
    a, b = detail.get("champion"), detail.get("challenger")
    if a is None or b is None:
        return ["Répartition non mesurée : résultat calculé avant l'ajout du détail "
                "(`outils/generations.py completer` le recalcule)."]

    def par_zone(compte):
        zones = {}
        for equipement, n in compte.items():
            zone = str(_zone_sure(site, equipement))
            zones[zone] = zones.get(zone, 0) + int(n)
        return zones

    za, zb = par_zone(a), par_zone(b)
    lignes = ["| Zone | Champion | Challenger | Écart | Équipements les plus touchés (challenger) |",
              "|---|---:|---:|---:|---|"]
    for zone in sorted(set(za) | set(zb), key=lambda z: (len(z), z)):
        touches = sorted(((n, e) for e, n in b.items()
                          if str(_zone_sure(site, e)) == zone), reverse=True)[:3]
        lignes.append(f"| {zone} | {za.get(zone, 0)} | {zb.get(zone, 0)} | "
                      f"{zb.get(zone, 0) - za.get(zone, 0):+d} | "
                      f"{', '.join(f'{e} ({n})' for n, e in touches) or '—'} |")
    lignes.append(f"| **Total** | **{sum(za.values())}** | **{sum(zb.values())}** | "
                  f"**{sum(zb.values()) - sum(za.values()):+d}** | |")
    return lignes


def _zone_sure(site, equipement):
    try:
        return site.zone(equipement)
    except Exception:
        return "?"


def rapport_markdown(site, numero, moteur, champion, challenger, comparaisons, jugement):
    def d(s):
        return "—" if s is None else f"{s / 60:.0f} min"

    lignes = [f"# Rapport d'évolution — {site.nom}, génération {numero}, "
              f"{'IA de température' if moteur == 'temperature' else 'moteur prédictif'}",
              "", f"Champion : **{champion}** · challenger : **{challenger}** · {maintenant()}", "",
              f"## Verdict : {LIBELLES[jugement['verdict']]}", ""]
    lignes += [f"- {m}" for m in jugement["motifs"]] + [""]
    lignes += ["## Examens", "",
               "| Examen | Nature | Événements | Détectés (champion → challenger) "
               "| Délai médian | Fausses alertes | Régressions |",
               "|---|---|---:|---:|---:|---:|---|"]
    for nom, (nature, c) in comparaisons.items():
        lignes.append(
            f"| {nom} | {nature} | {c['evenements']} | {c['detectes']['champion']} → "
            f"{c['detectes']['challenger']} | {d(c['delai_median_s']['champion'])} → "
            f"{d(c['delai_median_s']['challenger'])} | {c['fausses_alertes']['champion']} → "
            f"{c['fausses_alertes']['challenger']} | {'; '.join(c['regressions']) or 'aucune'} |")
    lignes += ["", "## Fausses alertes par zone", ""]
    for nom, (_, c) in comparaisons.items():
        lignes += [f"### {nom}", ""] + fausses_par_zone(site, c) + [""]
    lignes += ["## Évolution du raisonnement, décision par décision", ""]
    for nom, (_, c) in comparaisons.items():
        lignes.append(f"### {nom} ({len(c['changements'])} décision(s) modifiée(s))")
        lignes.append("")
        if not c["changements"]:
            lignes += ["Aucune décision modifiée.", ""]
            continue
        lignes += [f"- {x['id']} ({x['equipement']}) : {', '.join(x['motifs'])}"
                   for x in c["changements"]] + [""]
    lignes += ["## Tests statistiques (examen neuf)", ""]
    neuf = next((c for nature, c in comparaisons.values() if nature == "neuf"), None)
    if neuf:
        g = neuf["gains"]
        lignes += [f"- Détection : {g['detection']['gagnes']} gagnée(s), {g['detection']['perdus']} "
                   f"perdue(s), p = {g['detection']['p']:.3f}",
                   f"- Délai : {g['delai']['mieux']} plus tôt, {g['delai']['moins_bien']} plus tard, "
                   f"p = {g['delai']['p']:.3f}",
                   f"- Fausses alertes : {g['fausses_alertes']['champion']} → "
                   f"{g['fausses_alertes']['challenger']}, p = {g['fausses_alertes']['p']:.3f}", ""]
    lignes += ["La mise en service reste une décision de l'administrateur : "
               "`./venv/bin/python outils/generations.py promouvoir " + str(numero) + "`."]
    return "\n".join(lignes) + "\n"
