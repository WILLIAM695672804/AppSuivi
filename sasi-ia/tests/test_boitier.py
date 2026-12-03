"""Tests du boîtier local : file persistante, relais, dédoublonnage, alarme (A-08, A-09).

N'utilise que Python : aucun serveur de messages n'est nécessaire.
"""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from boitier.alarme import AlarmeVocale, textes
from boitier.file_attente import FileAttente, identifiant_message
from boitier.relais import Relais
from boitier.service import BoitierLocal
from connecteur.main import Connecteur
from ia.site import Site

SITE = Site.charger("brasserie")


def mesure(equipement, t_max, secondes):
    return {"camera": SITE.camera(equipement), "horodatage": secondes,
            "zones": [{"equipement": equipement, "t_max": t_max}]}


def test_identifiants_triables_dans_le_temps():
    a = identifiant_message(lambda: 1000.0)
    b = identifiant_message(lambda: 1000.5)
    assert a < b and a != identifiant_message(lambda: 1000.0)


def test_file_survit_a_un_redemarrage_et_garde_l_ordre():
    with tempfile.TemporaryDirectory() as dossier:
        chemin = Path(dossier) / "file.sqlite"
        file = FileAttente(chemin)
        identifiants = [file.ajouter("s", {"n": i}) for i in range(5)]
        file.fermer()
        relue = FileAttente(chemin)
        lot = relue.prochains(10)
        assert [l[0] for l in lot] == identifiants
        assert json.loads(lot[0][2])["id_message"] == identifiants[0]


def test_file_pleine_abandonne_les_mesures_jamais_le_contexte():
    with tempfile.TemporaryDirectory() as dossier:
        file = FileAttente(Path(dossier) / "f.sqlite", capacite=3)
        file.ajouter("contexte", {"c": 1}, prioritaire=True)
        for i in range(5):
            file.ajouter("mesures", {"m": i})
        sujets = [l[1] for l in file.prochains(10)]
        assert "contexte" in sujets and len(sujets) == 3 and file.abandonnes == 3


def test_coupure_simulee_sans_perte_ni_doublon():
    """Le relais échoue en plein lot, puis reprend : chaque mesure arrive une fois."""
    with tempfile.TemporaryDirectory() as dossier:
        file = FileAttente(Path(dossier) / "f.sqlite")
        for i in range(50):
            file.ajouter(f"sasi/SIM01/CAM-Z1/mesures", mesure("Z1-ELV-01", 40 + i * 0.01, 1000 + i))
        recus = []
        reseau = {"coupe_apres": 20}

        def publier(sujet, charge):
            if reseau["coupe_apres"] is not None and len(recus) >= reseau["coupe_apres"]:
                return False
            recus.append(charge)
            return True

        relais = Relais(file, publier, dormir=lambda s: None)
        assert relais.vider_un_lot() == 20 and file.profondeur() == 30
        # le serveur a reçu le 20e mais l'accusé s'est perdu : on le simule en le renvoyant
        recus.append(recus[-1])
        reseau["coupe_apres"] = None
        while relais.vider_un_lot():
            pass
        assert file.profondeur() == 0
        connecteur = Connecteur(SITE)
        acceptees = []
        for charge in recus:
            acceptees += connecteur.traiter_message("sasi/SIM01/CAM-Z1/mesures", charge,
                                                    maintenant=1100)
        assert len(acceptees) == 50, "chaque mesure une fois, le doublon écarté"
        assert connecteur.compteurs["doublons"] == 1
        secondes = [m["secondes"] for m in acceptees]
        assert secondes == sorted(secondes), "ordre chronologique conservé"


def test_relais_sans_reseau_n_envoie_rien():
    with tempfile.TemporaryDirectory() as dossier:
        file = FileAttente(Path(dossier) / "f.sqlite")
        file.ajouter("s", {"x": 1})
        relais = Relais(file, lambda s, c: True, connecte=lambda: False, dormir=lambda s: None)
        assert relais.vider_un_lot() == 0 and file.profondeur() == 1


def test_textes_bilingues():
    fr, en = textes("urgence", "La chaudière vapeur", "Z4-CHV-01", 4)
    assert fr.startswith("Attention. Alerte urgence. La chaudière vapeur, zone 4")
    assert en.startswith("Warning. Emergency alert. Equipment Z4 CHV 01, zone 4")


class Horloge:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_alarme_sirene_repetition_et_fin():
    horloge, lancees = Horloge(), []
    alarme = AlarmeVocale("espeak-ng -v fr {texte}", "gpioset gpiochip0 17=1",
                          journal=lambda m: None, horloge=horloge,
                          executer=lambda modele, texte=None: lancees.append((modele, texte)))
    alarme.niveau("Z4-CHV-01", "inspection", "La chaudière", 4)
    assert len(alarme.annonces) == 2 and not any(t is None for _, t in lancees), "pas de sirène"
    alarme.niveau("Z4-CHV-01", "urgence", "La chaudière", 4)
    assert any(t is None for _, t in lancees), "sirène en urgence"
    horloge.t += 60
    alarme.repeter()
    assert len(alarme.annonces) == 4, "pas de rappel avant 2 minutes"
    horloge.t += 61
    alarme.repeter()
    assert len(alarme.annonces) == 6, "rappel de l'urgence"
    alarme.niveau("Z4-CHV-01", "normal", "La chaudière", 4)
    assert alarme.annonces[-2].startswith("Fin d'alerte")


def test_commande_sans_interpreteur():
    recus = []
    alarme = AlarmeVocale("espeak-ng {texte}", "", journal=lambda m: None,
                          executer=lambda modele, texte=None: recus.append((modele, texte)))
    alarme.niveau("X", "inspection", "Nom; rm -rf /", 1)
    assert recus[0][1].count("rm -rf") == 1, "le texte est un seul argument, jamais interprété"


def test_boitier_alerte_sur_seuil_fixe_sans_ia_ni_reseau():
    with tempfile.TemporaryDirectory() as dossier:
        file = FileAttente(Path(dossier) / "f.sqlite")
        alarme = AlarmeVocale("", "", journal=lambda m: None)
        boitier = BoitierLocal(SITE, file, alarme, detection=None)
        _, urgence = SITE.seuils_fixes("Z4-CHV-01")
        camera = SITE.camera("Z4-CHV-01")
        sujet = f"sasi/SIM01/{camera}/mesures"
        boitier.recevoir(sujet, json.dumps(mesure("Z4-CHV-01", urgence - 50, 1000)), 1000)
        changements = boitier.recevoir(
            sujet, json.dumps(mesure("Z4-CHV-01", urgence + 5, 1010)), 1010)
        assert changements == [("Z4-CHV-01", "urgence")], changements
        assert alarme.annonces and "urgence" in alarme.annonces[0].lower()
        assert file.profondeur() == 2, "les mesures attendent le retour du réseau"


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
