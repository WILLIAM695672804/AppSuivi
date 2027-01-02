"""Protocole SFPP complet sur jumeau numérique : campagnes, entraînement, validation.

    ./venv/bin/python lancer_sfpp.py                       10 campagnes de 30 jours
    ./venv/bin/python lancer_sfpp.py --campagnes 5 --jours 14
    ./venv/bin/python lancer_sfpp.py --en-service          met la version produite en service

Étapes (phases 2 à 5 du document) :
  1. le jumeau produit les campagnes d'essais étiquetées (défauts, perturbations,
     inflammations) ;
  2. découpage par campagne : 60 % entraînement, 20 % validation, 20 % test ;
  3. entraînement des modules A, B, C et de la fusion, par équipement ;
  4. seuils d'alerte choisis sur la validation (sensibilité visée 95 %) ;
  5. évaluation sur le test indépendant, comparée à Isolation Forest et XGBoost ;
  6. rapport dans resultats/rapport_sfpp01_sfpp.md et version des modèles.
"""

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ia.site import Site
from sfpp import jumeau, validation
from sfpp.grandeurs import HORIZONS_MIN
from sfpp.modeles.foret import CLASSES, VERS_RISQUE
from sfpp.modeles.references import ReferenceIsolationForest, ReferenceXGBoost
from sfpp.moteur import ModeleEquipement, MoteurPredictif, a_la_minute

RACINE = Path(__file__).resolve().parent


def campagnes(site, nombre, jours, graine, journal, premiere=0):
    """Campagnes C<premiere+1> à C<premiere+nombre> ; la campagne k a la graine graine + k - premiere.

    premiere : rang de la première campagne, pour qu'une génération nouvelle
    numérote ses campagnes à la suite des précédentes (méthode des générations).
    """
    produites = []
    for k in range(premiere, premiere + nombre):
        debut = f"2026-{1 + (k * jours // 30) % 12:02d}-01T00:00:00"
        plan = jumeau.planifier(site, f"C{k + 1:02d}", jours=jours, graine=graine + k - premiere, debut=debut,
                                defauts_par_equipement=max(4, jours // 5), part_vers_feu=0.6,
                                feux_min=1)
        resultats = jumeau.simuler(site, plan)
        minutes = {e: a_la_minute(t) for e, t in resultats.items()}
        feux = sum(len(t.attrs["instants_feu"]) for t in resultats.values())
        journal(f"  campagne {plan.nom} : {len(plan.scenarios)} scénarios, {feux} inflammations")
        produites.append((plan, minutes))
    return produites


def evaluer(modele, test, references, journal):
    """Indicateurs du document sur le test indépendant, pour un équipement."""
    sorties = [modele.predire(m) for m in test]
    garde = np.concatenate([(~m["exclu"].astype(bool)).to_numpy() & s["valide"].to_numpy()
                            for m, s in zip(test, sorties)])
    resultat = {"horizons": {}}
    for h in HORIZONS_MIN:
        y = np.concatenate([m[f"y{h}"].to_numpy() for m in test])[garde]
        p = np.concatenate([s[f"p{h}"].to_numpy() for s in sorties])[garde]
        seuil = modele.seuils[f"p{h}"]
        resultat["horizons"][h] = {**validation.classification(y, p, seuil),
                                   "pr_auc": validation.pr_auc(y, p), "brier": validation.brier(y, p),
                                   "seuil": seuil, "positifs": int(y.sum())}
    # par événement : alerte quand P30 dépasse son seuil
    ev = {"evenements": 0, "anticipes": 0, "episodes": 0, "faux_positifs": 0, "delais": []}
    for m, s in zip(test, sorties):
        alerte = (s["p30"].to_numpy() >= modele.seuils["p30"]) & ~m["exclu"].astype(bool).to_numpy()
        feux = sorted(set(m["t_feu"].dropna().tolist()))
        r = validation.evenements(m.index.to_numpy(dtype=float), alerte, feux)
        for cle in ("evenements", "anticipes", "episodes", "faux_positifs"):
            ev[cle] += r[cle]
        if r["anticipes"]:
            for feu in feux:
                eps = [d for d, f in validation.episodes(m.index.to_numpy(dtype=float), alerte)
                       if d < feu and f >= feu - 86400]
                if eps:
                    ev["delais"].append((feu - min(eps)) / 60)
    semaines = sum(len(m) for m in test) / (7 * 1440)
    resultat["evenements"] = {
        "evenements": ev["evenements"], "anticipes": ev["anticipes"],
        "sensibilite": ev["anticipes"] / ev["evenements"] if ev["evenements"] else float("nan"),
        "delai_median_min": float(np.median(ev["delais"])) if ev["delais"] else float("nan"),
        "faux_positifs_par_semaine": ev["faux_positifs"] / semaines}
    # classes et scénario probable
    vraies = np.concatenate([m["classe"].map(lambda c: VERS_RISQUE.get(c, c)).to_numpy()
                             for m in test])[garde]
    predites = np.concatenate([s["classe"].to_numpy() for s in sorties])[garde]
    resultat["classes"] = _f1_macro(vraies, predites)
    scen_vrai = np.concatenate([m["scenario"].fillna("").astype(str).to_numpy() for m in test])[garde]
    scen_pred = np.concatenate([s["scenario"].fillna("").astype(str).to_numpy() for s in sorties])[garde]
    c2 = np.isin(vraies, ("C2",)) & (scen_vrai != "")
    resultat["scenario_juste_c2"] = float((scen_vrai[c2] == scen_pred[c2]).mean()) if c2.any() else float("nan")
    # anomalie : autoencodeur contre Isolation Forest (étiquette : C1 ou plus grave)
    anormal = np.isin(vraies, ("C1", "C2", "C3"))
    a = np.concatenate([s["score_anomalie"].to_numpy() for s in sorties])[garde]
    x_test = np.concatenate([modele.normaliseur.transformer(modele.variables(m)[0]) for m in test])[garde]
    resultat["anomalie"] = {"autoencodeur_pr_auc": validation.pr_auc(anormal, a),
                            "isolation_forest_pr_auc": validation.pr_auc(
                                anormal, references["if"].score(x_test))}
    xb = np.column_stack([x_test, np.log1p(a)])
    p_xgb = references["xgb"].probabilites(xb)
    resultat["classes_xgboost"] = _f1_macro(vraies, np.array(CLASSES)[p_xgb.argmax(axis=1)])
    resultat["disponibilite"] = validation.disponibilite(
        np.concatenate([s["valide"].to_numpy() for s in sorties]))
    return resultat


def _f1_macro(vraies, predites):
    scores = []
    for c in CLASSES:
        r = validation.classification(vraies == c, (predites == c).astype(float), 0.5)
        if (vraies == c).any():
            scores.append(r["f1"])
    return float(np.mean(scores)) if scores else float("nan")


def choisir_seuils(modele, validation_minutes):
    sorties = [modele.predire(m) for m in validation_minutes]
    for h in HORIZONS_MIN:
        garde = np.concatenate([(~m["exclu"].astype(bool)).to_numpy() & s["valide"].to_numpy()
                                for m, s in zip(validation_minutes, sorties)])
        y = np.concatenate([m[f"y{h}"].to_numpy() for m in validation_minutes])[garde]
        p = np.concatenate([s[f"p{h}"].to_numpy() for s in sorties])[garde]
        series = [(m.index.to_numpy(dtype=float), s[f"p{h}"].to_numpy(),
                   sorted(set(m["t_feu"].dropna().tolist())))
                  for m, s in zip(validation_minutes, sorties)]
        seuil = validation.choisir_seuil_evenements(series, h * 60)
        modele.seuils[f"p{h}"] = seuil if seuil is not None else validation.choisir_seuil(y, p)


def references_de(modele, entrainement):
    """Isolation Forest (sur le normal) et XGBoost (sur les classes), mêmes variables."""
    x = np.concatenate([modele.normaliseur.transformer(modele.variables(m)[0]) for m in entrainement])
    classes = np.concatenate([m["classe"].to_numpy() for m in entrainement])
    garde = np.concatenate([(~m["exclu"].astype(bool)).to_numpy() for m in entrainement])
    ref_if = ReferenceIsolationForest().apprendre(x[garde & (classes == "C0")][::5])
    a = modele.ae.score(x)
    ref_xgb = ReferenceXGBoost().apprendre(np.column_stack([x, np.log1p(a)])[garde], classes[garde])
    return {"if": ref_if, "xgb": ref_xgb}


def rapport_markdown(site, parametres, decoupage, resultats, informations):
    def pc(v):
        return "—" if v is None or (isinstance(v, float) and np.isnan(v)) else f"{100 * v:.1f} %"

    lignes = [f"# Rapport SFPP — {site.nom}", "",
              f"Campagnes : {parametres['campagnes']} × {parametres['jours']} jours (jumeau "
              f"numérique, graine {parametres['graine']}). Découpage par campagne : "
              f"entraînement {', '.join(decoupage[0])} ; validation {', '.join(decoupage[1])} ; "
              f"test {', '.join(decoupage[2])}.", "",
              "Seuils d'alerte choisis sur la validation : le plus haut qui anticipe chaque "
              "inflammation de la validation (sensibilité visée par événement : 95 %). "
              "Toutes les valeurs ci-dessous sont mesurées sur le test indépendant.", "",
              "## Prédiction du départ de feu (par minute)", "",
              "| Équipement | Horizon | Sensibilité | Précision | F1 | PR-AUC | Brier | Positifs |",
              "|---|---|---|---|---|---|---|---|"]
    for e, r in resultats.items():
        for h, v in r["horizons"].items():
            lignes.append(f"| {e} | {h} min | {pc(v['sensibilite'])} | {pc(v['precision'])} | "
                          f"{pc(v['f1'])} | {v['pr_auc']:.3f} | {v['brier']:.4f} | {v['positifs']} |")
    lignes += ["", "## Par événement (alerte : P30 au-dessus de son seuil)", "",
               "| Équipement | Événements | Anticipés | Délai médian | Fausses alertes / semaine |",
               "|---|---|---|---|---|"]
    for e, r in resultats.items():
        v = r["evenements"]
        delai = "—" if np.isnan(v["delai_median_min"]) else f"{v['delai_median_min']:.0f} min"
        lignes.append(f"| {e} | {v['evenements']} | {v['anticipes']} | {delai} | "
                      f"{v['faux_positifs_par_semaine']:.2f} |")
    lignes += ["", "## Modules et références", "",
               "| Équipement | Classes C0–C3 (F1 macro) : forêt adaptative | XGBoost | "
               "Anomalie (PR-AUC) : autoencodeur | Isolation Forest | Scénario juste (C2) | "
               "Disponibilité |", "|---|---|---|---|---|---|---|"]
    for e, r in resultats.items():
        lignes.append(f"| {e} | {pc(r['classes'])} | {pc(r['classes_xgboost'])} | "
                      f"{r['anomalie']['autoencodeur_pr_auc']:.3f} | "
                      f"{r['anomalie']['isolation_forest_pr_auc']:.3f} | "
                      f"{pc(r['scenario_juste_c2'])} | {pc(r['disponibilite'])} |")
    lignes += ["", "## Objectifs de recherche du document", "",
               "| Équipement | Sensibilité ≥ 95 % | Précision ≥ 85 % | F1 ≥ 90 % | Disponibilité ≥ 99 % |",
               "|---|---|---|---|---|"]
    for e, r in resultats.items():
        v = r["horizons"][15]
        ok = validation.conforme({**v, "disponibilite": r["disponibilite"]})
        lignes.append(f"| {e} (P15) | {'oui' if ok['sensibilite'] else 'non'} | "
                      f"{'oui' if ok['precision'] else 'non'} | {'oui' if ok['f1'] else 'non'} | "
                      f"{'oui' if ok['disponibilite'] else 'non'} |")
    lignes += ["", "## Apprentissage", "", "| Équipement | Détails |", "|---|---|"]
    for e, info in informations.items():
        lignes.append(f"| {e} | {json.dumps(info, ensure_ascii=False)} |")
    lignes += ["", "Ces résultats proviennent du jumeau numérique : ils mesurent la cohérence "
               "de la chaîne, pas sa justesse sur une installation réelle (phase 6 : essai en "
               "mode observation sur équipement pilote)."]
    return "\n".join(lignes) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--site", default="sfpp_pilote")
    parser.add_argument("--campagnes", type=int, default=10)
    parser.add_argument("--jours", type=int, default=30)
    parser.add_argument("--graine", type=int, default=100)
    parser.add_argument("--en-service", action="store_true")
    args = parser.parse_args()
    debut = time.time()
    site = Site.charger(args.site)
    print(f"Jumeau numérique : {args.campagnes} campagnes de {args.jours} jours")
    produites = campagnes(site, args.campagnes, args.jours, args.graine, print)
    app, val, test = validation.decouper(produites)
    decoupage = tuple([p.nom for p, _ in ens] for ens in (app, val, test))
    print(f"Découpage : {decoupage}")
    moteur = MoteurPredictif(site)
    resultats, informations = {}, {}
    for e in site.liste():
        print(f"Équipement {e}")
        modele = ModeleEquipement(site, e).apprendre([m[e] for _, m in app], [m[e] for _, m in val])
        choisir_seuils(modele, [m[e] for _, m in val])
        references = references_de(modele, [m[e] for _, m in app])
        resultats[e] = evaluer(modele, [m[e] for _, m in test], references, print)
        informations[e] = {**modele.informations, "seuils": {k: round(v, 4) for k, v in modele.seuils.items()}}
        moteur.modeles[e] = modele
        print(f"  test : {json.dumps(resultats[e]['evenements'], ensure_ascii=False)}")
    texte = rapport_markdown(site, vars(args), decoupage, resultats, informations)
    (RACINE / "resultats").mkdir(exist_ok=True)
    # « _sfpp » : sans ce suffixe, le rapport écrasait celui du modèle de
    # température du même site (lancer_site.py écrit rapport_<site>.md).
    chemin = RACINE / "resultats" / f"rapport_{site.identifiant.lower()}_sfpp.md"
    chemin.write_text(texte, encoding="utf-8")
    resume = {e: {"sensibilite_evenements": r["evenements"]["sensibilite"],
                  "faux_positifs_par_semaine": r["evenements"]["faux_positifs_par_semaine"],
                  "pr_auc_p15": r["horizons"][15]["pr_auc"]} for e, r in resultats.items()}
    version = moteur.enregistrer({"parametres": vars(args), "resume": resume})
    if args.en_service:
        moteur.mettre_en_service(version)
    print(f"Rapport : {chemin}\nVersion : {version}{' (en service)' if args.en_service else ''}"
          f"\nDurée : {time.time() - debut:.0f} s")


if __name__ == "__main__":
    main()
