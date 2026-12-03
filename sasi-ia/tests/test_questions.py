"""Tests des questions de l'IA aux équipes (I-05). N'utilise que Python."""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ia import retours
from ia.questions import RegistreQuestions, SuiviAmbiguite


class Horloge:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


def candidat(equipement, pic=2.5, criticite=1, debut=0.0, fin=600.0):
    return {"equipement": equipement, "nom": f"Équipement {equipement}", "debut": debut,
            "fin": fin, "pic": pic, "seuil": 3.0, "ecart_max": 4.2, "criticite": criticite}


def test_budget_sur_semaine_glissante():
    with tempfile.TemporaryDirectory() as dossier:
        horloge = Horloge()
        registre = RegistreQuestions("SIM01", dossier=dossier, horloge=horloge)
        posees = [registre.proposer(candidat(f"EQ-{i}")) for i in range(5)]
        assert sum(1 for q in posees if q) == 3, "3 questions au plus par semaine"
        horloge.t += 8 * 86400
        assert registre.proposer(candidat("EQ-9")) is not None, "nouvelle semaine, nouveau budget"


def test_remplacement_par_un_cas_plus_ambigu():
    with tempfile.TemporaryDirectory() as dossier:
        registre = RegistreQuestions("SIM01", dossier=dossier, horloge=Horloge())
        for i in range(3):
            registre.proposer(candidat(f"EQ-{i}", pic=2.0))
        plus_ambigue = registre.proposer(candidat("EQ-X", pic=2.9, criticite=3))
        assert plus_ambigue is not None
        statuts = sorted(q["statut"] for q in registre.toutes())
        assert statuts.count("remplacee") == 1 and statuts.count("ouverte") == 3


def test_filtres_ambiguite_duree_et_doublon():
    with tempfile.TemporaryDirectory() as dossier:
        registre = RegistreQuestions("SIM01", dossier=dossier, horloge=Horloge())
        assert registre.proposer(candidat("A", pic=1.0)) is None, "trop loin du seuil"
        assert registre.proposer(candidat("A", pic=3.2)) is None, "c'était une alerte"
        assert registre.proposer(candidat("A", fin=60)) is None, "trop brève"
        assert registre.proposer(candidat("A")) is not None
        assert registre.proposer(candidat("A", debut=5000, fin=6000)) is None, \
            "une seule question ouverte par équipement"


def test_reponse_devient_retour_signe():
    with tempfile.TemporaryDirectory() as dossier:
        registre = RegistreQuestions("SIM01", dossier=dossier, horloge=Horloge())
        r = retours.Registre("SIM01", dossier=dossier)
        attendus = {"anomalie": retours.MANQUE, "normal": retours.NORMAL,
                    "inconnu": retours.INCERTAIN}
        for i, (reponse, genre) in enumerate(attendus.items()):
            question = registre.proposer(candidat(f"EQ-{i}"))
            _, fiche = registre.repondre(question["id"], reponse, "Marc T.", r)
            assert fiche["genre"] == genre and fiche["par"] == "Marc T.", fiche
        try:
            registre.repondre(question["id"], "normal", "Marc T.", r)
            raise AssertionError("deuxième réponse acceptée")
        except ValueError:
            pass


def test_anomalie_sort_de_l_apprentissage_normal_y_reste():
    assert retours.NORMAL not in (retours.MANQUE, retours.CONFIRME, retours.DERIVE)


def test_expiration_apres_72_h():
    with tempfile.TemporaryDirectory() as dossier:
        horloge = Horloge()
        registre = RegistreQuestions("SIM01", dossier=dossier, horloge=horloge)
        registre.proposer(candidat("A"))
        horloge.t += 73 * 3600
        assert registre.ouvertes() == []


def _etat(secondes, niveau, score=2.4, ecart=3.0):
    return {"secondes": secondes, "niveau": niveau, "score": score, "ecart": ecart}


def test_suivi_d_une_chauffe_retombee():
    suivi = SuiviAmbiguite("A")
    assert suivi.suivre(_etat(0, "information", 2.1), 3.0) is None
    assert suivi.suivre(_etat(300, "information", 2.7, 4.0), 3.0) is None
    candidat_trouve = suivi.suivre(_etat(600, "normal"), 3.0)
    assert candidat_trouve["pic"] == 2.7 and candidat_trouve["ecart_max"] == 4.0
    assert candidat_trouve["debut"] == 0 and candidat_trouve["fin"] == 300


def test_chauffe_devenue_alerte_ignoree():
    suivi = SuiviAmbiguite("A")
    suivi.suivre(_etat(0, "information"), 3.0)
    suivi.suivre(_etat(60, "surveillance"), 3.0)
    assert suivi.suivre(_etat(900, "normal"), 3.0) is None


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
