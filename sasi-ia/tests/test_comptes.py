"""Tests des comptes, des sessions, du limiteur et du journal d'audit (A-06).

N'utilise que Python.
"""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api import autorisation
from api.audit import JournalAudit
from api.comptes import (Comptes, LimiteurTentatives, Sessions, a_le_droit, empreinte,
                         verifier_empreinte, verifier_phrase)

BONNE = "lampe verte sous le pont"


class Horloge:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def test_phrase_courte_refusee():
    assert verifier_phrase("quatorze carac"), "14 caractères : refusé"
    assert verifier_phrase("quinze caracter") == [], "15 caractères : accepté"
    assert verifier_phrase(BONNE) == []


def test_aucune_regle_de_composition():
    # que des minuscules et des espaces : accepté (NIST 800-63B-4)
    assert verifier_phrase("le chat dort sur la table") == []


def test_mots_de_passe_connus_et_contexte_refuses():
    assert verifier_phrase("123456789012345")
    assert verifier_phrase("aaaaaaaaaaaaaaaaaaaa")
    assert verifier_phrase("sasi1234567")  # trop court et contexte
    assert verifier_phrase("surveillance2026")
    assert verifier_phrase("marc.t12345678", identifiant="marc.t")


def test_empreinte_verifiee_et_salee():
    a, b = empreinte(BONNE), empreinte(BONNE)
    assert a != b, "deux empreintes de la même phrase doivent différer (sel)"
    assert a.startswith("scrypt$17$8$1$")
    assert verifier_empreinte(BONNE, a)
    assert not verifier_empreinte(BONNE + "x", a)
    assert not verifier_empreinte(BONNE, "bcrypt$illisible")


def test_creation_et_authentification():
    with tempfile.TemporaryDirectory() as dossier:
        comptes = Comptes(dossier)
        fiche = comptes.creer("awa.n", "Awa N.", "securite", BONNE, "+237 699 00 11 22")
        assert "empreinte" not in fiche, "l'empreinte ne sort jamais"
        assert "cloturer" in fiche["droits"]
        assert comptes.authentifier("AWA.N", BONNE)["identifiant"] == "awa.n"
        assert comptes.authentifier("awa.n", "mauvaise phrase de passe") is None
        assert comptes.authentifier("inconnu", BONNE) is None
        # relu depuis le disque, avec des droits restreints
        relu = Comptes(dossier)
        assert relu.lire("awa.n")["role"] == "securite"
        mode = (Path(dossier) / "utilisateurs.json").stat().st_mode & 0o777
        assert mode == 0o600, oct(mode)


def test_doublon_et_identifiant_invalide_refuses():
    with tempfile.TemporaryDirectory() as dossier:
        comptes = Comptes(dossier)
        comptes.creer("marc.t", "Marc T.", "technicien", BONNE)
        for identifiant in ("marc.t", "Marc T", "x"):
            try:
                comptes.creer(identifiant, "Marc", "technicien", BONNE)
                raise AssertionError(f"accepté : {identifiant}")
            except ValueError:
                pass


def test_compte_desactive_ne_se_connecte_plus():
    with tempfile.TemporaryDirectory() as dossier:
        comptes = Comptes(dossier)
        comptes.creer("admin", "Admin", "administrateur", BONNE)
        comptes.creer("lea.b", "Léa B.", "technicien", BONNE)
        comptes.modifier("lea.b", actif=False)
        assert comptes.authentifier("lea.b", BONNE) is None


def test_dernier_administrateur_protege():
    with tempfile.TemporaryDirectory() as dossier:
        comptes = Comptes(dossier)
        comptes.creer("admin", "Admin", "administrateur", BONNE)
        for changement in ({"actif": False}, {"role": "technicien"}):
            try:
                comptes.modifier("admin", **changement)
                raise AssertionError(f"accepté : {changement}")
            except ValueError:
                pass


def test_droits_par_role():
    assert a_le_droit("technicien", "cloturer")
    assert not a_le_droit("technicien", "administrer")
    assert not a_le_droit("direction", "cloturer")
    assert a_le_droit("administrateur", "comptes")


def test_limiteur_progressif():
    horloge = Horloge()
    limiteur = LimiteurTentatives(horloge)
    for _ in range(5):
        assert limiteur.attente("compte:x") == 0
        limiteur.echec("compte:x")
    assert limiteur.attente("compte:x") == 60
    limiteur.echec("compte:x")
    assert limiteur.attente("compte:x") == 120
    for _ in range(10):
        limiteur.echec("compte:x")
    assert limiteur.attente("compte:x") == 900, "plafond de 15 minutes"
    horloge.t += 901
    assert limiteur.attente("compte:x") == 0
    limiteur.succes("compte:x")
    assert "compte:x" not in limiteur.echecs


def test_sessions_expirent():
    horloge = Horloge()
    sessions = Sessions(horloge, inactivite_s=3600, duree_absolue_s=12 * 3600)
    compte = {"identifiant": "a", "nom": "A", "role": "technicien"}
    jeton = sessions.ouvrir(compte)
    assert len(jeton) >= 43, "256 bits"
    assert jeton not in json.dumps(list(sessions._sessions)), "seule l'empreinte est gardée"
    horloge.t += 3000
    assert sessions.lire(jeton)["role"] == "technicien"
    horloge.t += 3000                       # vue il y a 50 min : encore valide
    assert sessions.lire(jeton) is not None
    horloge.t += 3601                       # inactivité dépassée
    assert sessions.lire(jeton) is None
    jeton = sessions.ouvrir(compte)
    for _ in range(13):                     # active toutes les heures, mais 13 h
        horloge.t += 3500
        dernier = sessions.lire(jeton)
    assert dernier is None, "durée absolue dépassée"


def test_fermer_les_sessions_d_un_compte():
    sessions = Sessions()
    jeton = sessions.ouvrir({"identifiant": "a", "nom": "A", "role": "technicien"})
    sessions.fermer_compte("a")
    assert sessions.lire(jeton) is None


def test_journal_chaine_et_verifie():
    with tempfile.TemporaryDirectory() as dossier:
        chemin = Path(dossier) / "audit.jsonl"
        journal = JournalAudit(chemin, cle="")
        for i in range(5):
            journal.ajouter("cloturer", utilisateur="awa.n", cible=f"A-000{i}")
        bilan = journal.verifier()
        assert bilan["intact"] and bilan["entrees"] == 5, bilan
        # reprise après redémarrage : la chaîne continue
        JournalAudit(chemin, cle="").ajouter("connexion", utilisateur="marc.t")
        assert JournalAudit(chemin, cle="").verifier()["entrees"] == 6


def test_journal_detecte_modification_suppression_reordonnancement():
    with tempfile.TemporaryDirectory() as dossier:
        chemin = Path(dossier) / "audit.jsonl"
        journal = JournalAudit(chemin, cle="")
        for i in range(4):
            journal.ajouter("cloturer", utilisateur="awa.n", cible=f"A-000{i}",
                            details={"justifiee": True})
        lignes = chemin.read_text().splitlines()

        modifiee = json.loads(lignes[1])
        modifiee["details"]["justifiee"] = False
        chemin.write_text("\n".join([lignes[0], json.dumps(modifiee)] + lignes[2:]) + "\n")
        bilan = JournalAudit(chemin, cle="").verifier()
        assert not bilan["intact"] and bilan["rupture"]["n"] == 2, bilan

        chemin.write_text("\n".join([lignes[0]] + lignes[2:]) + "\n")
        assert not JournalAudit(chemin, cle="").verifier()["intact"], "suppression"

        chemin.write_text("\n".join([lignes[0], lignes[2], lignes[1], lignes[3]]) + "\n")
        assert not JournalAudit(chemin, cle="").verifier()["intact"], "réordonnancement"


def test_journal_avec_cle_resiste_au_recalcul():
    with tempfile.TemporaryDirectory() as dossier:
        chemin = Path(dossier) / "audit.jsonl"
        JournalAudit(chemin, cle="secret-du-site").ajouter("cloturer", utilisateur="a")
        # un intrus sans la clé recalcule une chaîne « valide » en SHA-256 simple
        assert not JournalAudit(chemin, cle="").verifier()["intact"]
        assert JournalAudit(chemin, cle="secret-du-site").verifier()["intact"]


def test_sceau_detecte_un_journal_raccourci():
    with tempfile.TemporaryDirectory() as dossier:
        chemin = Path(dossier) / "audit.jsonl"
        journal = JournalAudit(chemin, cle="")
        for i in range(3):
            journal.ajouter("cloturer", utilisateur="a", cible=str(i))
        sceau = journal.sceau()
        assert journal.comparer_au_sceau(sceau)
        lignes = chemin.read_text().splitlines()
        chemin.write_text("\n".join(lignes[:2]) + "\n")   # dernière ligne retirée
        assert JournalAudit(chemin, cle="").verifier()["intact"], "la chaîne seule ne voit rien"
        assert not JournalAudit(chemin, cle="").comparer_au_sceau(sceau), "le sceau, si"


def test_refus_par_defaut_des_routes_non_repertoriees():
    assert autorisation.droit_requis("POST", "/api/nouveau/service") == (None, None)
    assert autorisation.droit_requis("GET", "/api/nouveau/service")[0] == "voir"
    assert autorisation.droit_requis("POST", "/api/alertes/Z1-ELV-01/cloturer")[0] == "cloturer"


def test_decision_selon_le_role():
    technicien = {"droits": ["voir", "cloturer"]}
    assert autorisation.decider("POST", "/api/alertes/X/cloturer", technicien)[0] == 200
    assert autorisation.decider("POST", "/api/modele/entrainer", technicien)[0] == 403
    assert autorisation.decider("POST", "/api/alertes/X/cloturer", None)[0] == 401
    assert autorisation.decider("GET", "/api/alertes", None)[0] == 401
    assert autorisation.decider("GET", "/api/alertes", None, consultation_libre=True)[0] == 200
    assert autorisation.decider("POST", "/api/alertes/X/cloturer", None,
                                consultation_libre=True)[0] == 401
    assert autorisation.decider("POST", "/api/session", None)[0] == 200


def test_passage_au_scellement_par_cle():
    """Journal commencé sans clé, puis AUDIT_CLE renseignée : la chaîne reste
    intacte ; un retour au SHA-256 simple après la clé est décelé."""
    import json as module_json
    import tempfile
    from api.audit import JournalAudit
    with tempfile.TemporaryDirectory() as dossier:
        chemin = Path(dossier) / "audit.jsonl"
        JournalAudit(chemin, cle="").ajouter("avant")
        avec_cle = JournalAudit(chemin, cle="une-cle-secrete")
        avec_cle.ajouter("apres")
        assert avec_cle.verifier()["intact"], avec_cle.verifier()
        assert not JournalAudit(chemin, cle="").verifier()["intact"], "clé nécessaire"
        # une entrée sans clé ajoutée après coup (clé perdue ou chaîne refaite)
        JournalAudit(chemin, cle="").ajouter("sans cle")
        bilan = avec_cle.verifier()
        assert not bilan["intact"] and "abandonné" in bilan["rupture"]["motif"], bilan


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
