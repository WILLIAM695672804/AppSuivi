"""Méthode des générations : registre, examens à usage unique, comparaisons, verdicts.

Tests rapides : aucun entraînement. Ils vérifient les règles validées le
30/12/2026 (aucune panne manquée de plus, délai médian allongé de 2 min au
plus, gain démontré sur l'examen neuf, mise en service manuelle)."""

import os
import stat
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RACINE / "outils"))

from ia import generations as G   # noqa: E402
from ia.site import Site          # noqa: E402

SITE = Site.charger("brasserie")


def resume(detections, delais, fausses=0, causes=None):
    return {"evenements": [{"id": f"P-{k:02d}", "equipement": "Z1-ELV-01", "detecte": d,
                            "delai_s": t if d else None, "niveau": "inspection",
                            "cause": (causes or {}).get(k, "derive_lente")}
                           for k, (d, t) in enumerate(zip(detections, delais), 1)],
            "fausses_alertes": fausses}


def test_test_du_signe_exact():
    assert G.p_binomial(0, 0) == 1.0
    assert abs(G.p_binomial(5, 5) - 0.0625) < 1e-12
    assert abs(G.p_binomial(9, 10) - 0.021484375) < 1e-12
    assert G.p_binomial(5, 10) == 1.0


def test_panne_manquee_de_plus_refusee():
    a = resume([True] * 10, [600] * 10)
    b = resume([True] * 9 + [False], [600] * 10)
    c = G.comparer(a, b)
    assert c["regressions"] and "P-10" in c["regressions"][0]
    assert G.verdict({"T-B": c}, None)["verdict"] == "refusee"
    assert any("manquée" in m for x in c["changements"] for m in x["motifs"])


def test_tolerance_de_deux_minutes_sur_le_delai():
    a = resume([True] * 10, [600] * 10)
    assert not G.comparer(a, resume([True] * 10, [700] * 10))["regressions"]     # +1,7 min
    assert G.comparer(a, resume([True] * 10, [800] * 10))["regressions"]         # +3,3 min


def test_hausse_significative_des_fausses_alertes_refusee():
    a = resume([True] * 10, [600] * 10, fausses=23)
    assert not G.comparer(a, resume([True] * 10, [600] * 10, fausses=30))["regressions"]
    c = G.comparer(a, resume([True] * 10, [500] * 10, fausses=55))     # p < 0,001
    assert any("fausses alertes" in r for r in c["regressions"])
    assert G.verdict({"T-B": c}, None)["verdict"] == "refusee"


def test_fausses_alertes_par_zone_dans_le_rapport():
    a = dict(resume([True] * 2, [600] * 2, fausses=3), fausses_par_equipement={"Z1-ELV-01": 3})
    b = dict(resume([True] * 2, [600] * 2, fausses=7),
             fausses_par_equipement={"Z1-ELV-01": 2, "Z4-CHV-01": 5})
    c = G.comparer(a, b)
    lignes = "\n".join(G.fausses_par_zone(SITE, c))
    z1, z4 = SITE.zone("Z1-ELV-01"), SITE.zone("Z4-CHV-01")
    assert f"| {z1} | 3 | 2 | -1 |" in lignes and f"| {z4} | 0 | 5 | +5 | Z4-CHV-01 (5) |" in lignes
    assert "**+4**" in lignes
    assert "non mesurée" in G.fausses_par_zone(SITE, G.comparer(resume([True], [600]),
                                                               resume([True], [600])))[0]
    texte = G.rapport_markdown(SITE, 1, "temperature", "v1", "v2", {"T-B": ("fige", c)},
                               G.verdict({"T-B": c}, None))
    assert "## Fausses alertes par zone" in texte


def test_gain_demontre_sur_l_examen_neuf():
    a = resume([True] * 12, [1200] * 12)
    b = resume([True] * 12, [600] * 12)            # 12 détections plus tôt : p < 0,001
    c = G.comparer(a, b)
    assert c["gains_significatifs"] == ["délai"]
    assert G.verdict({}, c)["verdict"] == "promouvable"
    petit = G.comparer(resume([True] * 3, [1200] * 3), resume([True] * 3, [600] * 3))
    assert G.verdict({}, petit)["verdict"] == "equivalente"   # 3 sur 3 : pas significatif


def test_regression_sur_un_examen_fige_bloque_meme_avec_un_gain():
    gain = G.comparer(resume([True] * 12, [1200] * 12), resume([True] * 12, [600] * 12))
    perte = G.comparer(resume([True] * 5, [600] * 5), resume([True] * 4 + [False], [600] * 5))
    assert G.verdict({"T-B": perte}, gain)["verdict"] == "refusee"


def test_moteur_anticipation_plus_grande_est_meilleure():
    a = resume([True] * 12, [1800] * 12)
    plus_tot = G.comparer(a, resume([True] * 12, [3000] * 12), plus_tot_meilleur=False)
    assert plus_tot["gains_significatifs"] == ["délai"] and not plus_tot["regressions"]
    plus_tard = G.comparer(a, resume([True] * 12, [1500] * 12), plus_tot_meilleur=False)
    assert plus_tard["regressions"]                     # 5 min d'anticipation perdues


def test_changement_de_raisonnement_signale_meme_a_score_egal():
    a = resume([True] * 4, [600] * 4)
    b = resume([True] * 4, [600] * 4, causes={2: "ambigue"})
    c = G.comparer(a, b)
    assert not c["regressions"] and c["detectes"]["champion"] == c["detectes"]["challenger"]
    assert c["changements"] == [{"id": "P-02", "equipement": "Z1-ELV-01",
                                 "motifs": ["cause derive_lente → ambigue"]}]


def test_examen_neuf_a_usage_unique_puis_fige():
    with tempfile.TemporaryDirectory() as d:
        registre = G.lire(SITE, racine=d)
        G.declarer_examen(registre, "T-E1", "temperature", 1, "neuf", {"lot": "E1"})
        G.noter_usage(registre, "T-E1", 1)
        G.noter_usage(registre, "T-E1", 1)                 # même génération : admis
        try:
            G.noter_usage(registre, "T-E1", 2)
            raise AssertionError("second usage accepté")
        except PermissionError:
            pass
        assert G.examens_figes(registre, "temperature") == []
        G.cloturer(registre, 1)
        assert G.examens_figes(registre, "temperature") == ["T-E1"]
        G.ecrire(SITE, registre, racine=d)
        assert G.lire(SITE, racine=d)["examens"]["T-E1"]["nature"] == "fige"


def test_empreintes_stables_et_sensibles():
    import pandas as pd
    t = pd.DataFrame({"a": [1.0, 2.0], "b": [3, 4]})
    e = G.empreinte_tableaux({"x": t})
    assert e == G.empreinte_tableaux({"x": t.copy()})
    t2 = t.copy()
    t2.loc[1, "a"] = 2.0001
    assert e != G.empreinte_tableaux({"x": t2})
    with tempfile.NamedTemporaryFile("w", delete=False) as f:
        f.write("abc")
    assert G.empreinte_fichier(f.name) == \
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    os.unlink(f.name)


def test_pannes_aleatoires_reproductibles_et_plausibles():
    import simulateur
    simulateur.charger_site("brasserie")
    debut = datetime(2026, 6, 1)
    p1 = simulateur.pannes_aleatoires(debut, 30, 123, prefixe="N1")
    assert p1 == simulateur.pannes_aleatoires(debut, 30, 123, prefixe="N1")
    assert p1 != simulateur.pannes_aleatoires(debut, 30, 124, prefixe="N1")
    assert len(p1) == 60
    exemples = {(p["equipement"], p["type"]) for p in SITE.donnees["pannes_exemple"]}
    par_eq = {}
    for ident, e, ty, d, f, intensite in p1:
        assert ident.startswith("N1-") and (e, ty) in exemples
        assert debut <= d < f <= debut + timedelta(days=30) and intensite > 0
        par_eq.setdefault(e, []).append((d, f))
    for e, periodes in par_eq.items():
        periodes.sort()
        for (d1, f1), (d2, _) in zip(periodes, periodes[1:]):
            assert d2 >= f1 + timedelta(hours=4), e


def test_un_lot_fige_n_est_pas_reecrit():
    import simulateur
    simulateur.charger_site("brasserie")
    ancien = simulateur.SORTIE
    with tempfile.TemporaryDirectory() as d:
        simulateur.SORTIE = Path(d)
        chemin = Path(d) / "mesures_Z9.csv"
        chemin.write_text("contenu figé")
        chemin.chmod(stat.S_IRUSR)
        try:
            simulateur.simuler("Z9", datetime(2026, 1, 5), jours=1)
            assert chemin.read_text() == "contenu figé"
        finally:
            chemin.chmod(stat.S_IRUSR | stat.S_IWUSR)
            simulateur.SORTIE = ancien


def test_une_campagne_se_regenere_seule_a_l_identique():
    """Régénérer la campagne C03 seule redonne exactement la C03 d'une série complète."""
    from sfpp import banc
    serie = banc.generer(SITE, 0, 3, 2, 500, journal=lambda *_: None)
    seule = banc.generer(SITE, 2, 1, 2, 502, journal=lambda *_: None)
    assert seule[0][0].nom == "C03"
    assert banc.empreinte(seule) == banc.empreinte(serie[2:])
    assert banc.empreinte(seule) != banc.empreinte(serie[1:2])


def test_calibrage_cumulatif_lot_par_lot_et_prudent():
    import numpy as np
    import pandas as pd
    from ia import chaine, entrainement
    chaine.definir_site("brasserie")

    def lot(nom, debut, ecart):
        n = 1000
        t = pd.DataFrame({c: np.zeros(n) for c in chaine.ENTREES})
        t["equipement"] = "Z1-ELV-01"
        t["horodatage"] = pd.date_range(debut, periods=n, freq="min")
        t["etat_marche"] = 1
        t["minutes_depuis_arret"] = 1e6
        t["t_max"] = np.random.default_rng(1).normal(0, ecart, n)
        t[chaine.COLONNE_LOT] = nom
        return t

    class Nul:
        def predict(self, x):
            return np.zeros(len(x))

    a, b = lot("A", "2026-01-01", 1.0), lot("A1", "2026-03-01", 3.0)
    # un seul lot : découpage identique à l'ancien
    seul = a.drop(columns=[chaine.COLONNE_LOT])
    assert all(x.equals(y) for x, y in zip(chaine.decouper_par_lot(seul),
                                           entrainement.decouper_par_date(seul)))
    # deux lots : chacun garde sa fin hors de l'apprentissage
    app, _, _ = chaine.decouper_par_lot(pd.concat([a, b]))
    assert set(app[chaine.COLONNE_LOT]) == {"A", "A1"} and len(app) == 1400
    assert app[app[chaine.COLONNE_LOT] == "A"]["horodatage"].max() < a["horodatage"].iloc[700]
    # la dispersion retenue est celle du lot le plus dispersé
    modeles = {chaine.famille("Z1-ELV-01"): Nul()}
    seul_a = chaine.calibrer_par_equipement(a.drop(columns=[chaine.COLONNE_LOT]), modeles)
    deux = chaine.calibrer_par_equipement(pd.concat([a, b]), modeles)
    d = lambda c: c["Z1-ELV-01"]["etabli"]["dispersion"]
    assert d(deux) > 2 * d(seul_a)


def test_version_archivee_rechargeable():
    from ia import modeles_en_service
    versions = modeles_en_service.lire_versions(SITE)["versions"]
    archivees = [v["version"] for v in versions
                 if (modeles_en_service.dossier_versions(SITE) / v["version"] / "modeles.json").exists()]
    if not archivees:
        print("    (aucune version archivée sur ce poste)")
        return
    modeles, calibrages = modeles_en_service.charger(SITE, archivees[-1])
    assert modeles and calibrages
    # La chaîne d'évaluation passe un tableau : défaut corrigé au gel de la génération 0
    import pandas as pd
    modele = next(iter(modeles.values()))
    tableau = pd.DataFrame([{nom: 1.0 for nom in modele.entrees}] * 2)
    assert modele.contributions(tableau).shape == (2, len(modele.entrees) + 1)
    assert len(modele.contributions({nom: 1.0 for nom in modele.entrees})) == len(modele.entrees) + 1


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
