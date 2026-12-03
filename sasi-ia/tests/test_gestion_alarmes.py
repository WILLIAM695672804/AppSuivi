"""Tests de la gestion des alarmes : suspensions, inondations, indicateurs (A-01, A-02, A-12).

N'utilise que Python.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from alertes import performance
from alertes.moteur import MoteurAlertes

EQ = "Z1-ELV-01"


def test_sommeil_retient_les_alertes_et_se_trace():
    m = MoteurAlertes()
    fiche = m.suspendre(EQ, "sommeil", 0, "Awa N.", "Capteur en cours de remplacement", 3600)
    assert fiche["id"].startswith("S-") and fiche["fin_prevue"] == 3600
    assert m.signaler(EQ, "inspection", 100) == []
    assert m.alertes_ouvertes() == []
    assert m.supprimees and m.supprimees[0]["type"] == "sommeil"


def test_le_seuil_fixe_d_urgence_passe_toujours():
    for type_suspension in ("sommeil", "permis_feu", "maintenance"):
        m = MoteurAlertes()
        m.suspendre(EQ, type_suspension, 0, "Awa N.", "Travaux", 3600)
        assert m.signaler(EQ, "urgence", 100) == [], "urgence par le score : retenue"
        envois = m.signaler(EQ, "urgence", 200, seuil_fixe_depasse=True)
        assert envois, f"{type_suspension} : le seuil fixe doit passer"
        types = [e["type"] for e in m.ouvertes[EQ].evenements]
        assert "passe_outre_suspension" in types, types


def test_levee_automatique_a_l_echeance():
    m = MoteurAlertes()
    m.suspendre(EQ, "sommeil", 0, "Awa N.", "Attente pièce", 600)
    assert m.suspension(EQ, 599) is not None
    assert m.suspension(EQ, 600) is None
    fiche = m.journal_suspensions[0]
    assert fiche["fin"] == 600 and fiche["levee_par"] == "systeme"
    assert m.signaler(EQ, "inspection", 700), "l'équipement alerte de nouveau"


def test_duree_plafonnee_et_motif_obligatoire():
    m = MoteurAlertes()
    fiche = m.suspendre(EQ, "sommeil", 0, "Awa N.", "Longue attente", 48 * 3600)
    assert fiche["fin_prevue"] == 12 * 3600, "sommeil plafonné à 12 h"
    for motif, par in (("", "Awa N."), ("Motif", "")):
        try:
            m.suspendre(EQ, "sommeil", 0, par, motif)
            raise AssertionError("suspension sans motif ou sans auteur acceptée")
        except ValueError:
            pass


def test_permis_de_feu_sur_plusieurs_equipements_et_levee_par_numero():
    m = MoteurAlertes()
    fiche = m.suspendre(["Z2-CHE-01", "Z2-CHE-02"], "permis_feu", 0, "Awa N.",
                        "Soudure de la tuyauterie", 7200, reference="P-ABC123")
    assert {s["id"] for s in m.suspensions_actives(10)} == {"P-ABC123"}
    assert m.signaler("Z2-CHE-02", "inspection", 100) == []
    leves = m.lever("P-ABC123", 300, "Awa N.")
    assert sorted(leves) == ["Z2-CHE-01", "Z2-CHE-02"]
    assert fiche["fin"] == 300 and fiche["fin_motif"] == "levee"


def test_maintenance_compatible_avec_l_ancienne_commande():
    m = MoteurAlertes()
    m.mettre_en_maintenance(EQ, True, secondes=0)
    assert EQ in m.en_maintenance
    m.mettre_en_maintenance(EQ, False, secondes=10)
    assert EQ not in m.en_maintenance


def test_inondation_groupe_les_sms():
    m = MoteurAlertes()
    envois_totaux = []
    for i in range(14):
        envois_totaux += m.signaler(f"EQ-{i:02d}", "inspection", 10 * i)
    groupes = [e for e in envois_totaux if e.get("motif") == "inondation"]
    assert len(groupes) == 1, "un seul message groupé au début de l'inondation"
    sms_individuels = [e for e in envois_totaux if e["canal"] == "sms"
                       and e.get("motif") == "creation"]
    assert len(sms_individuels) == 10, (
        "les 10 premières partent seules ; la 11e déclare l'inondation et rejoint le groupe")
    assert m.ouvertes["EQ-13"].inondation == 1
    urgence = m.signaler("EQ-99", "urgence", 150)
    assert any(e["canal"] == "sms" for e in urgence), "une urgence passe pendant l'inondation"


def test_fin_d_inondation():
    m = MoteurAlertes()
    for i in range(12):
        m.signaler(f"EQ-{i:02d}", "surveillance", 10 * i)
    assert m.inondation is not None
    m.controler(10 * 11 + 601)
    assert m.inondation is None and len(m.inondations) == 1


def _alerte(equipement, debut, niveau="surveillance", **reste):
    return {"equipement": equipement, "debut": debut, "niveau": niveau, **reste}


def test_indicateurs_calme():
    alertes = [_alerte(f"EQ-{i}", i * 3600) for i in range(24)]
    bilan = performance.calculer(alertes, 0, 24 * 3600)
    par_heure = next(i for i in bilan["indicateurs"] if i["clef"] == "par_heure")
    assert par_heure["valeur"] == 1.0 and par_heure["statut"] == "conforme", par_heure
    assert bilan["inondations"] == [] and bilan["oscillantes"] == []


def test_indicateurs_detectent_inondation_et_oscillation():
    alertes = [_alerte(f"EQ-{i}", 1000 + 30 * i) for i in range(15)]
    alertes += [_alerte("Z4-ARM-01", 50000 + 600 * k) for k in range(4)]
    bilan = performance.calculer(alertes, 0, 86400)
    assert len(bilan["inondations"]) == 1 and bilan["inondations"][0]["alertes"] == 15
    assert bilan["oscillantes"][0]["equipement"] == "Z4-ARM-01"
    assert bilan["oscillantes"][0]["alertes_en_une_heure"] == 4


def test_repartition_des_priorites():
    alertes = ([_alerte("A", i, "surveillance") for i in range(8)]
               + [_alerte("B", 100 + i, "inspection") for i in range(1)]
               + [_alerte("C", 200 + i, "urgence") for i in range(1)])
    bilan = performance.calculer(alertes, 0, 3600)
    assert bilan["repartition"]["basse"]["part"] == 80.0
    assert bilan["repartition"]["haute"]["nombre"] == 1


def test_delai_d_acquittement_et_fausses_alertes():
    alertes = [
        _alerte("A", 0, justifiee=True,
                evenements=[{"type": "acquittement", "secondes": 120}]),
        _alerte("B", 1000, justifiee=False,
                evenements=[{"type": "acquittement", "secondes": 1300}]),
    ]
    bilan = performance.calculer(alertes, 0, 3600)
    assert bilan["acquittement"]["median_s"] == 210
    assert bilan["justification"]["part_fausses"] == 50.0


def test_duree_des_suspensions():
    m = MoteurAlertes()
    m.suspendre(EQ, "sommeil", 0, "Awa N.", "Attente", 1800)
    m.lever(EQ, 900, "Awa N.")
    bilan = performance.calculer([], 0, 3600, suspensions=m.journal_suspensions)
    assert bilan["suspensions"]["sommeil"]["nombre"] == 1
    assert abs(bilan["suspensions"]["sommeil"]["duree_h"] - 0.25) < 1e-9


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
