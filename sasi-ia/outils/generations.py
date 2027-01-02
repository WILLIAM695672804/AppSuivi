"""Générations d'entraînement des deux IA de SASI (méthode validée le 30/12/2026).

    ./venv/bin/python outils/generations.py figer        # génération 0 : la référence
    ./venv/bin/python outils/generations.py etat
    ./venv/bin/python outils/generations.py nouvelle     # génération suivante, puis verdict
        [--moteur temperature|sfpp|tous] [--campagnes 4]
    ./venv/bin/python outils/generations.py promouvoir N [--moteur …] [--forcer --motif "…"]

« nouvelle » tire des graines neuves, ajoute des données d'entraînement aux
précédentes (cumulatif), entraîne un challenger sans le mettre en service,
le juge avec le champion sur tous les examens figés et sur un examen neuf à
usage unique, puis écrit le rapport d'évolution resultats/evolution_<site>_g<N>_<moteur>.md.
La mise en service reste une décision de l'administrateur (« promouvoir »).
"""

import argparse
import os
import stat
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RACINE / "outils"))

from ia import generations as G        # noqa: E402
from ia.site import Site               # noqa: E402

NOM_SITE = os.environ.get("SASI_SITE", "brasserie")

# Génération 0 de l'IA de température : outils/simulateur.py (lots A, B, C)
LOTS_G0 = {"A": ("entrainement", 20260120, "2026-01-05", 30),
           "B": ("examen", 77777, "2026-02-11", 30),
           "C": ("examen", 31415, "2026-03-20", 30)}
FICHIERS = ("mesures", "contexte", "ambiance", "journal")


# ------------------------------------------------------------------ lots (IA de température)
def fichiers_lot(site, nom):
    dossier = RACINE / "donnees" / site.identifiant.lower()
    return [dossier / f"{genre}_{nom}.csv" for genre in FICHIERS
            if (dossier / f"{genre}_{nom}.csv").exists()]


def empreintes_lot(site, nom):
    return {f.name: G.empreinte_fichier(f) for f in fichiers_lot(site, nom)}


def figer_fichiers(site, nom):
    """Lecture seule : ni le simulateur ni une erreur de manipulation ne les réécrivent."""
    for f in fichiers_lot(site, nom):
        f.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)


def verifier_lot(site, registre, nom):
    attendues = registre["lots"][nom]["empreintes"]
    trouvees = empreintes_lot(site, nom)
    if trouvees != attendues:
        raise SystemExit(f"Lot {nom} modifié ou absent depuis sa génération : "
                         f"examen non reproductible, arrêt (attendu {sorted(attendues)}).")


# ------------------------------------------------------------------ campagnes (moteur)
def campagnes_de(registre, role=None, generation=None):
    return sorted((n for n, c in registre["campagnes"].items()
                   if (role is None or c["role"] == role)
                   and (generation is None or c["generation"] == generation)),
                  key=lambda n: int(n[1:]))


def regenerer(site, registre, noms):
    """Régénère des campagnes par leur graine et vérifie leur empreinte."""
    from sfpp import banc
    sortie = []
    for nom in noms:
        c = registre["campagnes"][nom]
        produite = banc.generer(site, int(nom[1:]) - 1, 1, c["jours"], c["graine"], print)
        if c.get("empreinte") and banc.empreinte(produite) != c["empreinte"]:
            raise SystemExit(f"Campagne {nom} : empreinte différente, le jumeau a changé "
                             "depuis sa génération. Examen non reproductible, arrêt.")
        c.setdefault("empreinte", banc.empreinte(produite))
        sortie += produite
    return sortie


# ------------------------------------------------------------------ résultats en cache
def resultat(registre, moteur, version, examen, calcul):
    cache = registre.setdefault("resultats", {}).setdefault(moteur, {}).setdefault(version, {})
    if examen not in cache:
        debut = time.time()
        cache[examen] = calcul()
        print(f"    {moteur} {version} sur {examen} : {time.time() - debut:.0f} s")
    return cache[examen]


def evaluer_temperature(site, registre, version, examen):
    from ia import banc_temperature
    lot = registre["examens"][examen]["lot"]
    verifier_lot(site, registre, lot)
    return resultat(registre, "temperature", version, examen,
                    lambda: banc_temperature.evaluer_version(site, version, lot))


def evaluer_sfpp(site, registre, version, examen, campagnes_memo):
    from sfpp import banc
    from sfpp.moteur import MoteurPredictif

    def calcul():
        noms = registre["examens"][examen]["campagnes"]
        manquantes = [n for n in noms if n not in campagnes_memo]
        for plan, minutes in regenerer(site, registre, manquantes):
            campagnes_memo[plan.nom] = (plan, minutes)
        moteur = MoteurPredictif.charger(site, version)
        return banc.evenements_version(moteur, [campagnes_memo[n] for n in noms])
    return resultat(registre, "sfpp", version, examen, calcul)


# ------------------------------------------------------------------ figer
def figer(site, registre):
    if registre["generations"]:
        raise SystemExit("La génération 0 existe déjà : elle ne se fige qu'une fois.")
    from ia import chaine, modeles_en_service
    from sfpp import banc, validation
    from sfpp.moteur import MoteurPredictif
    chaine.definir_site(NOM_SITE)
    numero = 0
    registre.setdefault("lots", {})
    registre.setdefault("campagnes", {})

    print("IA de température : empreintes des lots A, B, C")
    version_t = modeles_en_service.lire_versions(site)["en_service"]
    for nom, (role, graine, debut, jours) in LOTS_G0.items():
        empreintes = empreintes_lot(site, nom)
        if not any(k.startswith("mesures_") for k in empreintes):
            raise SystemExit(f"Lot {nom} absent : lancez d'abord outils/simulateur.py {NOM_SITE}")
        registre["lots"][nom] = {"role": role, "graine": graine, "debut": debut, "jours": jours,
                                 "generation": numero, "empreintes": empreintes}
        figer_fichiers(site, nom)
        if role == "examen":
            G.declarer_examen(registre, f"T-{nom}", "temperature", numero, "fige", {"lot": nom})
    print("Résultats de référence de l'IA de température sur ses examens")
    for examen in G.examens_figes(registre, "temperature"):
        evaluer_temperature(site, registre, version_t, examen)

    print("Moteur prédictif : campagnes de la génération 0")
    versions_s = MoteurPredictif(site).versions()
    fiche_s = next(v for v in versions_s if v["en_service"])
    parametres = fiche_s["rapport"]["parametres"]
    noms = [f"C{k + 1:02d}" for k in range(parametres["campagnes"])]
    app, val, test = validation.decouper(noms)
    memo = {}
    for nom in noms:
        role = "entrainement" if nom in app else "validation" if nom in val else "examen"
        k = int(nom[1:]) - 1
        produite = banc.generer(site, k, 1, parametres["jours"], parametres["graine"] + k, print)
        registre["campagnes"][nom] = {"role": role, "graine": parametres["graine"] + k,
                                      "jours": parametres["jours"], "generation": numero,
                                      "empreinte": banc.empreinte(produite)}
        if role == "examen":
            memo[nom] = produite[0]
    G.declarer_examen(registre, "S-g0", "sfpp", numero, "fige", {"campagnes": list(test)})

    registre["generations"].append({
        "numero": numero, "date": G.maintenant(), "commit": G.commit_git(),
        "temperature": {"champion": None, "version": version_t, "lots": ["A"]},
        "sfpp": {"champion": None, "version": fiche_s["version"], "campagnes": noms},
        "verdicts": {}, "promue": {"temperature": True, "sfpp": True},
        "remarque": "Référence : entraînement du 30/12/2026, figé."})

    print("Résultats de référence du moteur prédictif sur son examen")
    evaluer_sfpp(site, registre, fiche_s["version"], "S-g0", memo)
    G.ecrire(site, registre)
    print(f"Génération 0 figée : {G.chemin_registre(site)}")


# ------------------------------------------------------------------ nouvelle génération
def champion(registre, moteur):
    for g in reversed(registre["generations"]):
        if g["promue"].get(moteur):
            return g[moteur]["version"]
    raise SystemExit(f"Aucun champion pour {moteur}")


def fin_des_lots(registre):
    fins = [datetime.fromisoformat(l["debut"]) + timedelta(days=l["jours"])
            for l in registre["lots"].values()]
    return max(fins)


def generation_temperature(site, registre, numero, fiche):
    import simulateur
    from ia import banc_temperature, chaine
    chaine.definir_site(NOM_SITE)
    simulateur.charger_site(NOM_SITE)
    version_champion = champion(registre, "temperature")

    for nom in registre["lots"]:
        verifier_lot(site, registre, nom)
    debut_a = fin_des_lots(registre) + timedelta(days=7)
    debut_e = debut_a + timedelta(days=37)
    ga, ge = G.nouvelle_graine(), G.nouvelle_graine()
    sain, neuf = f"A{numero}", f"E{numero}"
    print(f"IA de température : lot sain {sain} (graine {ga}), examen neuf {neuf} (graine {ge})")
    simulateur.simuler(sain, debut_a, jours=30, graine=ga)
    simulateur.simuler(neuf, debut_e, jours=30, graine=ge,
                       pannes=simulateur.pannes_aleatoires(debut_e, 30, ge, prefixe=f"N{numero}"))
    for nom, role, graine, debut in ((sain, "entrainement", ga, debut_a), (neuf, "examen", ge, debut_e)):
        registre["lots"][nom] = {"role": role, "graine": graine, "debut": debut.date().isoformat(),
                                 "jours": 30, "generation": numero,
                                 "empreintes": empreintes_lot(site, nom)}
        figer_fichiers(site, nom)
    G.declarer_examen(registre, f"T-{neuf}", "temperature", numero, "neuf", {"lot": neuf})

    lots = [n for n, l in registre["lots"].items() if l["role"] == "entrainement"]
    print(f"  entraînement cumulatif sur {', '.join(lots)}")
    version, _ = banc_temperature.entrainer_cumulatif(site, lots)
    fiche.update({"champion": version_champion, "version": version, "lots": lots,
                  "graines": {"sain": ga, "examen": ge}})
    G.ecrire(site, registre)

    comparaisons = {}
    for examen in G.examens_figes(registre, "temperature") + [f"T-{neuf}"]:
        nature = registre["examens"][examen]["nature"]
        if nature == "neuf":
            G.noter_usage(registre, examen, numero)
        a = evaluer_temperature(site, registre, version_champion, examen)
        b = evaluer_temperature(site, registre, version, examen)
        comparaisons[examen] = (nature, G.comparer(a, b, plus_tot_meilleur=True,
                                                   tolerances=registre["tolerances"]))
        G.ecrire(site, registre)
    return version_champion, version, comparaisons


def generation_sfpp(site, registre, numero, fiche, nombre):
    from sfpp import banc
    version_champion = champion(registre, "sfpp")
    premiere = len(registre["campagnes"])
    graine = G.nouvelle_graine()
    roles = ["entrainement"] * max(nombre - 2, 1) + ["validation", "examen"]
    nouvelles = [f"C{premiere + k + 1:02d}" for k in range(len(roles))]
    print(f"Moteur prédictif : campagnes {nouvelles[0]} à {nouvelles[-1]} (graine {graine})")
    for k, (nom, role) in enumerate(zip(nouvelles, roles)):
        registre["campagnes"][nom] = {"role": role, "graine": graine + k, "jours": 30,
                                      "generation": numero}
    examen_neuf = f"S-g{numero}"
    G.declarer_examen(registre, examen_neuf, "sfpp", numero, "neuf",
                      {"campagnes": [n for n, r in zip(nouvelles, roles) if r == "examen"]})

    memo = {}
    app_noms = campagnes_de(registre, "entrainement")
    val_noms = campagnes_de(registre, "validation")
    for plan, minutes in regenerer(site, registre, app_noms + val_noms):
        memo[plan.nom] = (plan, minutes)
    print(f"  entraînement cumulatif : {len(app_noms)} campagnes, validation : {len(val_noms)}")
    moteur = banc.entrainer(site, [memo[n] for n in app_noms], [memo[n] for n in val_noms])
    version = moteur.enregistrer({"parametres": {"generation": numero, "graine": graine,
                                                 "entrainement": app_noms, "validation": val_noms}})
    for n in app_noms + val_noms:
        memo.pop(n)                                   # libère la mémoire
    fiche.update({"champion": version_champion, "version": version,
                  "campagnes": app_noms + val_noms, "graine": graine})
    G.ecrire(site, registre)

    comparaisons = {}
    for examen in G.examens_figes(registre, "sfpp") + [examen_neuf]:
        nature = registre["examens"][examen]["nature"]
        if nature == "neuf":
            G.noter_usage(registre, examen, numero)
        a = evaluer_sfpp(site, registre, version_champion, examen, memo)
        b = evaluer_sfpp(site, registre, version, examen, memo)
        comparaisons[examen] = (nature, G.comparer(a, b, plus_tot_meilleur=False,
                                                   tolerances=registre["tolerances"]))
        G.ecrire(site, registre)
    return version_champion, version, comparaisons


def nouvelle(site, registre, moteurs, nombre):
    if not registre["generations"]:
        raise SystemExit("Figez d'abord la génération 0 : outils/generations.py figer")
    numero = registre["generations"][-1]["numero"] + 1
    generation = {"numero": numero, "date": G.maintenant(), "commit": G.commit_git(),
                  "verdicts": {}, "promue": {}}
    registre["generations"].append(generation)
    for moteur in moteurs:
        generation[moteur] = {}
        debut = time.time()
        if moteur == "temperature":
            ancien, nouveau, comparaisons = generation_temperature(site, registre, numero,
                                                                   generation[moteur])
        else:
            ancien, nouveau, comparaisons = generation_sfpp(site, registre, numero,
                                                            generation[moteur], nombre)
        figes = {n: c for n, (nature, c) in comparaisons.items() if nature == "fige"}
        neuf = next((c for nature, c in comparaisons.values() if nature == "neuf"), None)
        jugement = G.verdict(figes, neuf)
        generation["verdicts"][moteur] = {**jugement, "duree_s": round(time.time() - debut)}
        generation["promue"][moteur] = False
        texte = G.rapport_markdown(site, numero, moteur, ancien, nouveau, comparaisons, jugement)
        chemin = RACINE / "resultats" / f"evolution_{site.identifiant.lower()}_g{numero}_{moteur}.md"
        chemin.parent.mkdir(exist_ok=True)
        chemin.write_text(texte, "utf-8")
        print(f"{moteur} : {ancien} → {nouveau}, verdict {G.LIBELLES[jugement['verdict']]}\n"
              f"  rapport : {chemin}")
    G.cloturer(registre, numero)
    G.ecrire(site, registre)


def rejuger(site, registre, numero, moteurs):
    """Refait le verdict d'une génération à partir des résultats déjà calculés.

    Aucun réentraînement ni nouvelle évaluation : sert quand la règle de jugement
    change. Les examens sont repris dans l'état où ils étaient pour cette
    génération (l'examen neuf de la génération reste traité comme neuf).
    """
    generation = next((g for g in registre["generations"] if g["numero"] == numero), None)
    if generation is None:
        raise SystemExit(f"Génération {numero} inconnue")
    for moteur in moteurs:
        fiche = generation.get(moteur)
        if not fiche or "version" not in fiche:
            continue
        ancien, nouveau = fiche["champion"], fiche["version"]
        comparaisons = {}
        for examen, e in registre["examens"].items():
            if e["moteur"] != moteur or e["generation"] > numero:
                continue
            nature = "neuf" if e["generation"] == numero and numero > 0 else "fige"
            cache = registre["resultats"].get(moteur, {})
            if examen not in cache.get(ancien, {}) or examen not in cache.get(nouveau, {}):
                raise SystemExit(f"{moteur} : résultat absent pour {examen}, rejugement impossible")
            comparaisons[examen] = (nature, G.comparer(
                cache[ancien][examen], cache[nouveau][examen],
                plus_tot_meilleur=(moteur == "temperature"), tolerances=registre["tolerances"]))
        figes = {n: c for n, (nature, c) in comparaisons.items() if nature == "fige"}
        neuf = next((c for nature, c in comparaisons.values() if nature == "neuf"), None)
        jugement = G.verdict(figes, neuf)
        duree = generation["verdicts"].get(moteur, {}).get("duree_s")
        generation["verdicts"][moteur] = {**jugement, "duree_s": duree, "rejuge_le":
                                          datetime.now().isoformat(timespec="seconds")}
        texte = G.rapport_markdown(site, numero, moteur, ancien, nouveau, comparaisons, jugement)
        chemin = RACINE / "resultats" / f"evolution_{site.identifiant.lower()}_g{numero}_{moteur}.md"
        chemin.write_text(texte, "utf-8")
        print(f"{moteur} : {ancien} → {nouveau}, verdict {G.LIBELLES[jugement['verdict']]}")
        for m in jugement["motifs"]:
            print(f"  - {m}")
    G.ecrire(site, registre)


def completer(site, registre, moteurs):
    """Recalcule les résultats en cache qui n'ont pas le détail par équipement.

    Le recalcul doit redonner exactement le même nombre de fausses alertes et
    les mêmes décisions : sinon, la version ou l'examen n'est plus reproductible,
    et l'ancien résultat est conservé.
    """
    memo = {}
    for moteur in moteurs:
        cache = registre.get("resultats", {}).get(moteur, {})
        for version, examens in cache.items():
            for examen, ancien in list(examens.items()):
                if "fausses_par_equipement" in ancien:
                    continue
                del examens[examen]
                if moteur == "temperature":
                    nouveau = evaluer_temperature(site, registre, version, examen)
                else:
                    nouveau = evaluer_sfpp(site, registre, version, examen, memo)
                identique = (nouveau["fausses_alertes"] == ancien["fausses_alertes"]
                             and [(e["id"], e["detecte"], e["delai_s"]) for e in nouveau["evenements"]]
                             == [(e["id"], e["detecte"], e["delai_s"]) for e in ancien["evenements"]])
                if not identique:
                    examens[examen] = ancien
                    print(f"  ! {moteur} {version} sur {examen} : recalcul différent, ancien conservé")
                G.ecrire(site, registre)
        memo.clear()


# ------------------------------------------------------------------ promouvoir
def promouvoir(site, registre, numero, moteurs, forcer, motif):
    generation = next((g for g in registre["generations"] if g["numero"] == numero), None)
    if generation is None or numero == 0:
        raise SystemExit(f"Génération {numero} inconnue (la génération 0 est déjà la référence)")
    for moteur in moteurs:
        if moteur not in generation["verdicts"]:
            continue
        jugement = generation["verdicts"][moteur]["verdict"]
        if jugement != "promouvable" and not (forcer and motif):
            print(f"{moteur} : verdict « {G.LIBELLES[jugement]} », mise en service refusée "
                  "(--forcer --motif \"…\" pour passer outre, motif inscrit au registre)")
            continue
        version = generation[moteur]["version"]
        if moteur == "temperature":
            from ia import modeles_en_service
            modeles_en_service.mettre_en_service(site, version)
        else:
            from sfpp.moteur import MoteurPredictif
            MoteurPredictif(site).mettre_en_service(version)
        generation["promue"][moteur] = True
        generation.setdefault("promotions", []).append(
            {"moteur": moteur, "version": version, "le": G.maintenant(),
             "forcee": jugement != "promouvable", "motif": motif})
        print(f"{moteur} : {version} mise en service")
    G.ecrire(site, registre)


def etat(site, registre):
    if not registre["generations"]:
        print("Aucune génération : outils/generations.py figer")
        return
    for g in registre["generations"]:
        print(f"Génération {g['numero']} ({g['date']}, code {g['commit']})")
        for moteur in G.MOTEURS:
            if moteur in g:
                v = g["verdicts"].get(moteur, {}).get("verdict", "référence")
                print(f"  {moteur:12s} {g[moteur].get('champion') or '—'} → {g[moteur]['version']}"
                      f"  {v}{'  (en service)' if g['promue'].get(moteur) else ''}")
    for i, e in registre["examens"].items():
        print(f"  examen {i:8s} {e['moteur']:12s} {e['nature']:5s} génération {e['generation']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sous = parser.add_subparsers(dest="commande", required=True)
    sous.add_parser("figer")
    sous.add_parser("etat")
    n = sous.add_parser("nouvelle")
    n.add_argument("--moteur", choices=("temperature", "sfpp", "tous"), default="tous")
    n.add_argument("--campagnes", type=int, default=4)
    c = sous.add_parser("completer")
    c.add_argument("--moteur", choices=("temperature", "sfpp", "tous"), default="tous")
    r = sous.add_parser("rejuger")
    r.add_argument("numero", type=int)
    r.add_argument("--moteur", choices=("temperature", "sfpp", "tous"), default="tous")
    p = sous.add_parser("promouvoir")
    p.add_argument("numero", type=int)
    p.add_argument("--moteur", choices=("temperature", "sfpp", "tous"), default="tous")
    p.add_argument("--forcer", action="store_true")
    p.add_argument("--motif", default="")
    args = parser.parse_args()
    site = Site.charger(NOM_SITE)
    registre = G.lire(site)
    moteurs = list(G.MOTEURS) if getattr(args, "moteur", "tous") == "tous" else [args.moteur]
    if args.commande == "figer":
        figer(site, registre)
    elif args.commande == "etat":
        etat(site, registre)
    elif args.commande == "nouvelle":
        nouvelle(site, registre, moteurs, args.campagnes)
    elif args.commande == "completer":
        completer(site, registre, moteurs)
    elif args.commande == "rejuger":
        rejuger(site, registre, args.numero, moteurs)
    else:
        promouvoir(site, registre, args.numero, moteurs, args.forcer, args.motif)


if __name__ == "__main__":
    main()
