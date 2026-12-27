"""Super-administrateur, second facteur et console système (étude des normes, 01/12/2026).

Nécessite fastapi et httpx (TestClient) : ignoré sinon.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

TEMPORAIRE = tempfile.mkdtemp(prefix="sasi-superadmin-")
JOURNAUX = Path(TEMPORAIRE) / "journaux"
JOURNAUX.mkdir()
os.environ["SASI_COOKIE_SECURE"] = "0"
os.environ["SASI_COMPTES"] = TEMPORAIRE
os.environ["SASI_AUDIT"] = str(Path(TEMPORAIRE) / "audit.jsonl")
os.environ["SASI_JOURNAUX_SERVICES"] = str(JOURNAUX)
os.environ["SASI_JOURNAL_MESSAGES"] = str(Path(TEMPORAIRE) / "messages.log")
os.environ.pop("SASI_BASE", None)
os.environ.pop("SASI_MQTT", None)

from api import totp  # noqa: E402
from api.comptes import Comptes  # noqa: E402

try:
    from fastapi.testclient import TestClient
    from api import serveur
    from aide_session import activer, confirmer, connecter
    PRET, MOTIF = True, None
except ImportError as souci:
    PRET, MOTIF = False, str(souci)

PHRASE = "quatre mots dans le vent"


def _preparer():
    c = serveur.COMPTES
    c.creer("william", "William", "superadmin", PHRASE, telephone="+237 690 00 00 00",
            console=True)
    c.creer("adm", "Adm", "administrateur", PHRASE)
    c.creer("tech", "Tech", "technicien", PHRASE)
    activer(serveur, "william")
    activer(serveur, "adm")


def _client(identifiant):
    client = TestClient(serveur.app)
    reponse = connecter(client, serveur, identifiant, PHRASE)
    assert reponse.status_code == 200, reponse.text
    return client


# ---------------------------------------------------------------- unités
def test_vecteurs_rfc_6238():
    import base64
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert totp.code(secret, 59) == "287082"
    assert totp.code(secret, 1111111109) == "081804"
    assert totp.code(secret, 2000000000) == "279037"


def test_rejeu_refuse():
    secret = totp.generer_secret()
    pas = totp.verifier(secret, totp.code(secret, 1000), instant=1000)
    assert pas is not None
    assert totp.verifier(secret, totp.code(secret, 1000), dernier_pas=pas, instant=1000) is None
    assert totp.verifier(secret, totp.code(secret, 1000 + 30), dernier_pas=pas,
                         instant=1000) is not None, "le pas suivant reste accepté"


def test_super_admin_seulement_en_console():
    with tempfile.TemporaryDirectory() as dossier:
        comptes = Comptes(dossier)
        try:
            comptes.creer("sa.x", "X", "superadmin", PHRASE)
            assert False, "création refusée hors console"
        except PermissionError:
            pass
        comptes.creer("sa.x", "X", "superadmin", PHRASE, console=True)
        try:
            comptes.modifier("sa.x", actif=False, console=True)
            assert False, "le dernier super-administrateur est protégé"
        except ValueError:
            pass
        try:
            comptes.creer("te.t", "T", "technicien", PHRASE, urgence=True)
            assert False, "seul un super-administrateur peut être d'urgence"
        except ValueError:
            pass


def test_code_de_secours_a_usage_unique():
    with tempfile.TemporaryDirectory() as dossier:
        comptes = Comptes(dossier)
        comptes.creer("ad.a", "A", "administrateur", PHRASE)
        secret = comptes.preparer_totp("ad.a")
        codes = comptes.activer_totp("ad.a", totp.code(secret))
        assert len(codes) == 10
        assert comptes.verifier_second_facteur("ad.a", codes[0]) == "secours"
        assert comptes.verifier_second_facteur("ad.a", codes[0]) is None
        assert comptes.public("ad.a")["codes_secours_restants"] == 9
        assert "secret" not in json.dumps(comptes.public("ad.a"))


def test_masquage_des_journaux():
    from api.systeme import masquer
    ligne = ("SASI_BASE=postgresql://sasi:Tr3sS3cret@base:5432/sasi token=abc.def "
             "Authorization: Bearer eyJhbGci envoi au 690 12 34 56")
    propre = masquer(ligne)
    for secret in ("Tr3sS3cret", "abc.def", "eyJhbGci", "690 12 34 56"):
        assert secret not in propre, propre


# ---------------------------------------------------------------- connexion
def test_connexion_privilegiee_exige_le_code():
    client = TestClient(serveur.app)
    premiere = client.post("/api/session", json={"identifiant": "william", "phrase": PHRASE})
    assert premiere.status_code == 200 and premiere.json()["etape"] == "code"
    assert serveur.COOKIE not in client.cookies, "aucune session avant le code"
    mauvais = client.post("/api/session/code", json={"defi": premiere.json()["defi"],
                                                     "code": "000000"})
    assert mauvais.status_code == 401
    assert client.get("/api/systeme/securite").status_code == 401


def test_defi_epuise_apres_trois_essais():
    client = TestClient(serveur.app)
    defi = client.post("/api/session", json={"identifiant": "william",
                                             "phrase": PHRASE}).json()["defi"]
    for _ in range(3):
        client.post("/api/session/code", json={"defi": defi, "code": "111111"})
    secret = serveur.COMPTES.lire("william")["totp"]["secret"]
    serveur.COMPTES.lire("william")["totp"]["pas"] = None
    bon = client.post("/api/session/code", json={"defi": defi, "code": totp.code(secret)})
    assert bon.status_code == 401, "un défi épuisé ne se rouvre pas"
    serveur.LIMITEUR.echecs.clear()


def test_inscription_au_second_facteur():
    serveur.COMPTES.creer("nouvel.adm", "Nouvel", "administrateur", PHRASE)
    client = TestClient(serveur.app)
    reponse = client.post("/api/session", json={"identifiant": "nouvel.adm", "phrase": PHRASE})
    assert reponse.json()["etape"] == "inscription"
    assert client.get("/api/utilisateurs").status_code == 403, "aucun droit avant activation"
    preparation = client.get("/api/session/totp").json()
    assert preparation["adresse"].startswith("otpauth://totp/SASI")
    secret = preparation["secret"].replace(" ", "")
    assert client.post("/api/session/totp", json={"code": "123456"}).status_code == 400
    activation = client.post("/api/session/totp", json={"code": totp.code(secret)})
    assert activation.status_code == 200, activation.text
    assert len(activation.json()["codes_secours"]) == 10
    assert client.get("/api/utilisateurs").status_code == 200, "droits accordés"


# ---------------------------------------------------------------- séparation des tâches
def test_super_admin_n_exploite_pas():
    client = _client("william")
    assert client.get("/api/alertes").status_code == 403
    assert client.post("/api/alertes/Z1-ELV-01/acquitter", json={}).status_code == 403
    assert client.post("/api/modele/entrainer", json={}).status_code == 403
    assert client.get("/api/systeme/securite").status_code == 200


def test_administrateur_sans_console_ni_comptes_privilegies():
    client = _client("adm")
    assert client.get("/api/systeme/securite").status_code == 403
    assert client.get("/api/systeme/sessions").status_code == 403
    confirmer(client, serveur, "adm", PHRASE)
    for role in ("administrateur", "superadmin"):
        reponse = client.post("/api/utilisateurs", json={
            "identifiant": f"essai.{role}", "nom": "Essai", "role": role, "phrase": PHRASE})
        assert reponse.status_code == 403, (role, reponse.text)
    assert client.patch("/api/utilisateurs/william", json={"actif": False}).status_code == 403
    assert client.post("/api/utilisateurs/william/double-authentification").status_code == 403


def test_action_sensible_exige_une_confirmation():
    client = _client("william")
    fiche = {"identifiant": "adm2", "nom": "Adm 2", "role": "administrateur",
             "phrase": PHRASE}
    sans = client.post("/api/utilisateurs", json=fiche)
    assert sans.status_code == 428 and sans.json()["confirmation_requise"]
    mauvaise = client.post("/api/session/confirmer", json={"phrase": PHRASE, "code": "000000"})
    assert mauvaise.status_code == 403
    serveur.LIMITEUR.echecs.clear()
    confirmer(client, serveur, "william", PHRASE)
    assert client.post("/api/utilisateurs", json=fiche).status_code == 200
    superadmin = client.post("/api/utilisateurs", json={**fiche, "identifiant": "sa2",
                                                         "role": "superadmin"})
    assert superadmin.status_code == 403, "jamais par l'application"
    evenements = [e["action"] for e in serveur.AUDIT.lire(20)]
    assert "compte_privilegie_cree" in evenements


def test_reinitialisation_du_second_facteur():
    client = _client("william")
    confirmer(client, serveur, "william", PHRASE)
    adm = _client("adm")
    reponse = client.post("/api/utilisateurs/adm/double-authentification")
    assert reponse.status_code == 200 and not reponse.json()["double_authentification"]
    assert adm.get("/api/utilisateurs").status_code == 401, "sessions fermées"
    activer(serveur, "adm")


# ---------------------------------------------------------------- console
def test_sessions_visibles_et_revocables():
    tech = _client("tech")
    console = _client("william")
    sessions = console.get("/api/systeme/sessions").json()
    assert all("jeton" not in s for s in sessions)
    courante = next(s for s in sessions if s["courante"])
    assert console.delete(f"/api/systeme/sessions/{courante['id']}").status_code == 400
    cible = next(s for s in sessions if s["identifiant"] == "tech")
    assert console.delete(f"/api/systeme/sessions/{cible['id']}").status_code == 200
    assert tech.get("/api/alertes").status_code == 401


def test_reglages_bornes_et_appliques():
    client = _client("william")
    confirmer(client, serveur, "william", PHRASE)
    trop = client.put("/api/systeme/reglages", json={"reglages": {"inactivite_min": 240}})
    assert trop.status_code == 400, "NIST : 60 min d'inactivité au plus"
    bon = client.put("/api/systeme/reglages",
                     json={"reglages": {"inactivite_privilegie_min": 10}})
    assert bon.status_code == 200 and bon.json()["changes"] == ["inactivite_privilegie_min"]
    nouvelle = _client("adm")
    session = next(s for s in client.get("/api/systeme/sessions").json()
                   if s["identifiant"] == "adm")
    assert session["expire"] - session["vue"] <= 600 + 1
    assert nouvelle.get("/api/utilisateurs").status_code == 200


def test_journaux_des_services_masques():
    (JOURNAUX / "api.log").write_text("démarrage\nconnexion postgresql://sasi:motdepasse@base/sasi\n",
                                      encoding="utf-8")
    client = _client("william")
    assert client.get("/api/systeme/journaux").json()["services"] == ["api"]
    lu = client.get("/api/systeme/journaux/api?lignes=50").json()
    assert len(lu["lignes"]) == 2 and "motdepasse" not in json.dumps(lu)
    assert client.get("/api/systeme/journaux/..%2Fcomptes").status_code in (403, 404)
    assert client.get("/api/systeme/journaux/comptes").status_code == 404, "liste fermée"
    assert serveur.AUDIT.lire(1)[0]["action"] == "consulter_journal_service"


def test_export_du_journal_d_audit():
    client = _client("william")
    reponse = client.get("/api/audit/export")
    assert reponse.status_code == 200 and "X-Sasi-Sceau" in reponse.headers
    assert reponse.content.count(b"\n") >= 5
    assert serveur.AUDIT.lire(1)[0]["action"] == "exporter_audit"


def test_vue_de_securite_et_revue():
    client = _client("william")
    vue = client.get("/api/systeme/securite").json()
    assert vue["journal"]["intact"] and vue["comptes"]["par_role"]["superadmin"] >= 1
    assert vue["revue"]["en_retard"], "jamais revue"
    confirmer(client, serveur, "william", PHRASE)
    assert client.post("/api/systeme/revue", json={"remarque": "RAS"}).status_code == 200
    assert not client.get("/api/systeme/securite").json()["revue"]["en_retard"]
    sante = client.get("/api/systeme/sante").json()
    assert "serveur_de_messages" in sante and "cle_audit" in sante


def test_compte_d_urgence_alerte_a_chaque_usage():
    serveur.COMPTES.creer("urgence", "Bris de glace", "superadmin", PHRASE, console=True,
                          urgence=True)
    codes = serveur.COMPTES.nouveaux_codes_secours("urgence")
    client = TestClient(serveur.app)
    premiere = client.post("/api/session", json={"identifiant": "urgence", "phrase": PHRASE})
    assert premiere.json()["etape"] == "code" and premiere.json()["urgence"]
    assert client.post("/api/session/code", json={"defi": premiere.json()["defi"],
                                                  "code": "123456"}).status_code == 401
    defi = client.post("/api/session", json={"identifiant": "urgence",
                                             "phrase": PHRASE}).json()["defi"]
    assert client.post("/api/session/code", json={"defi": defi,
                                                  "code": codes[0]}).status_code == 200
    assert any(e["action"] == "connexion_urgence" for e in serveur.AUDIT.lire(10))
    assert any(t.get("type") == "securite" for t in serveur.REGISTRE.techniques)
    messages = Path(os.environ["SASI_JOURNAL_MESSAGES"])
    import time
    for _ in range(20):
        if messages.exists() and "urgence" in messages.read_text(encoding="utf-8"):
            break
        time.sleep(0.1)
    assert "SÉCURITÉ" in messages.read_text(encoding="utf-8"), "message au super-administrateur"


def test_double_authentification_suspendue_par_reglage():
    os.environ["SASI_DOUBLE_AUTH"] = "0"
    try:
        client = TestClient(serveur.app)
        reponse = client.post("/api/session", json={"identifiant": "william", "phrase": PHRASE})
        assert reponse.status_code == 200 and reponse.json()["etape"] == "complete", reponse.text
        assert client.get("/api/systeme/securite").json()["double_authentification_active"] is False
    finally:
        os.environ.pop("SASI_DOUBLE_AUTH", None)
    assert TestClient(serveur.app).post("/api/session", json={
        "identifiant": "william", "phrase": PHRASE}).json()["etape"] == "code", "rétablie"


if __name__ == "__main__":
    if not PRET:
        print(f"  IGNORÉ : bibliothèque manquante ({MOTIF})")
        sys.exit(0)
    _preparer()
    tests = [v for k, v in globals().items() if k.startswith("test_")]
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
