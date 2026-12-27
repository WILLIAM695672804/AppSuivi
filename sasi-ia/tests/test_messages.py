"""Tests des messages : abonnements, expédition, réponses (A-04, A-10).

La partie API nécessite fastapi et httpx ; le reste n'utilise que Python.
Aucun message ne part : les canaux sont remplacés par des doublures.
"""

import hashlib
import hmac
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

TEMPORAIRE = tempfile.mkdtemp(prefix="sasi-messages-")
os.environ.update({"SASI_COOKIE_SECURE": "0", "SASI_COMPTES": TEMPORAIRE,
                   "SASI_AUDIT": str(Path(TEMPORAIRE) / "audit.jsonl"),
                   "SASI_RETOURS": str(Path(TEMPORAIRE) / "retours"),
                   "SASI_PREUVES": str(Path(TEMPORAIRE) / "preuves"),
                   "SASI_JOURNAL_MESSAGES": str(Path(TEMPORAIRE) / "messages.log"),
                   "SASI_JOURNAL_ENVOIS": str(Path(TEMPORAIRE) / "envois.jsonl"),
                   "SASI_WEBHOOK_SECRET": "secret-operateur",
                   "SASI_WHATSAPP_SECRET_APPLI": "secret-meta"})
os.environ.pop("SASI_BASE", None)
os.environ.pop("SASI_MQTT", None)

from alertes import expedition
from alertes.abonnements import (RegistreAbonnements, compte_par_telephone, destinataires,
                                 en_astreinte)
from api.comptes import Comptes

try:
    from fastapi.testclient import TestClient
    from api import serveur
    API = True
except ImportError:
    API = False

PHRASE = "lampe verte sous le pont"


def _comptes(dossier):
    comptes = Comptes(dossier)
    comptes.creer("marc.t", "Marc T.", "technicien", PHRASE, "+237 677 55 33 11")
    comptes.creer("lea.b", "Léa B.", "technicien", PHRASE, "690123456")
    comptes.creer("awa.n", "Awa N.", "securite", PHRASE, "+237 699 00 11 22")
    comptes.creer("sans.tel", "Sans téléphone", "technicien", PHRASE)
    return comptes


def _abonnements(dossier):
    return RegistreAbonnements(dossier).remplacer([
        {"utilisateur": "marc.t", "niveau_min": "surveillance", "heure_debut": 6,
         "heure_fin": 22, "ordre": 1, "canaux": ["sms", "whatsapp"]},
        {"utilisateur": "lea.b", "niveau_min": "inspection", "heure_debut": 22,
         "heure_fin": 6, "ordre": 1},
        {"utilisateur": "sans.tel", "ordre": 1},
        {"utilisateur": "awa.n", "zone": 4, "niveau_min": "inspection", "ordre": 2},
    ], comptes_connus={"marc.t", "lea.b", "awa.n", "sans.tel"})


def _a_heure(h):
    return time.mktime(time.struct_time((2026, 11, 23, h, 30, 0, 0, 327, 0))) - time.timezone


def test_astreinte_de_nuit():
    nuit = {"heure_debut": 22, "heure_fin": 6}
    assert en_astreinte(nuit, 23) and en_astreinte(nuit, 3) and not en_astreinte(nuit, 12)
    assert en_astreinte({"heure_debut": 0, "heure_fin": 24}, 12)


def test_destinataires_selon_rang_zone_niveau_et_heure():
    with tempfile.TemporaryDirectory() as dossier:
        comptes, abonnements = _comptes(dossier), _abonnements(dossier)
        jour = destinataires("abonnes_zone", "inspection", 1, abonnements, comptes, _a_heure(10))
        assert [p["identifiant"] for p in jour] == ["marc.t"], jour
        nuit = destinataires("abonnes_zone", "inspection", 1, abonnements, comptes, _a_heure(23))
        assert [p["identifiant"] for p in nuit] == ["lea.b"]
        assert destinataires("abonnes_zone", "surveillance", 1, abonnements, comptes,
                             _a_heure(23)) == [], "Léa n'est prévenue qu'à partir d'inspection"
        suivant = destinataires("personne_suivante", "urgence", 4, abonnements, comptes)
        assert [p["identifiant"] for p in suivant] == ["awa.n"]
        assert destinataires("personne_suivante", "urgence", 2, abonnements, comptes) == []


def test_repli_sur_le_responsable_securite():
    with tempfile.TemporaryDirectory() as dossier:
        comptes = _comptes(dossier)
        retenus = destinataires("responsable_securite", "urgence", 1, [], comptes)
        assert [p["identifiant"] for p in retenus] == ["awa.n"]


def test_abonnement_invalide_refuse():
    with tempfile.TemporaryDirectory() as dossier:
        for fiche in ({"utilisateur": "inconnu"}, {"utilisateur": "marc.t", "ordre": 4},
                      {"utilisateur": "marc.t", "niveau_min": "pire"}):
            try:
                RegistreAbonnements(dossier).remplacer([fiche], comptes_connus={"marc.t"})
                raise AssertionError(f"accepté : {fiche}")
            except ValueError:
                pass


def test_compte_par_telephone_tous_formats():
    with tempfile.TemporaryDirectory() as dossier:
        comptes = _comptes(dossier)
        for numero in ("+237677553311", "677 55 33 11", "00237677553311"):
            assert compte_par_telephone(comptes, numero)["identifiant"] == "marc.t", numero
        assert compte_par_telephone(comptes, "+237600000000") is None


class Doublure:
    def __init__(self, nom, echoue=False):
        self.nom, self.echoue, self.recus = nom, echoue, []

    def envoyer(self, telephone, texte, image=None):
        if self.echoue:
            raise OSError("réseau coupé")
        self.recus.append((telephone, texte, image))
        return True


def test_expediteur_envoie_sur_chaque_canal_avec_image():
    sms, whatsapp = Doublure("sms"), Doublure("whatsapp")
    essais = {"n": 0}

    def image_de(identifiant):
        essais["n"] += 1
        return b"PNG" if essais["n"] >= 3 else None

    personnes = [{"nom": "Marc", "telephone": "+237677553311", "canaux": ["sms", "whatsapp"]}]
    exp = expedition.Expediteur(lambda d, n, z: personnes, {"sms": sms, "whatsapp": whatsapp},
                                image_de=image_de, dormir=lambda s: None)
    assert exp.envoyer("abonnes_zone", "Texte", alerte={"id": "A-0001", "niveau": "urgence"})
    assert sms.recus[0][2] is None and whatsapp.recus[0][2] == b"PNG"
    assert all("677553311" not in str(e) for e in exp.envois), "numéros masqués dans la trace"


def test_echec_d_envoi_sans_exception():
    exp = expedition.Expediteur(
        lambda d, n, z: [{"nom": "M", "telephone": "+237677553311", "canaux": ["sms"]}],
        {"sms": Doublure("sms", echoue=True)}, dormir=lambda s: None)
    assert exp.envoyer("abonnes_zone", "Texte") is False
    assert exp.envois[-1]["resultat"].startswith("echec")
    vide = expedition.Expediteur(lambda d, n, z: [], {"sms": Doublure("sms")})
    assert vide.envoyer("abonnes_zone", "Texte") is False


def test_chaque_envoi_est_trace_sans_numero_complet():
    journal = Path(os.environ["SASI_JOURNAL_ENVOIS"])
    journal.unlink(missing_ok=True)
    personnes = [{"nom": "Awa N.", "telephone": "+237677553311", "canaux": ["sms"]}]
    exp = expedition.Expediteur(lambda d, n, z: personnes,
                                {"sms": Doublure("sms"), "whatsapp": Doublure("whatsapp")},
                                dormir=lambda s: None)
    exp.envoyer("abonnes_zone", "SASI URGENCE — Chaudière : +12 °C. Répondez OK A-0007",
                alerte={"id": "A-0007", "niveau": "urgence"})
    expedition.Expediteur(lambda d, n, z: [], {"sms": Doublure("sms")}).envoyer(
        "responsable_securite", "SASI RELANCE — A-0007")
    envois = expedition.lire_envois()
    assert [e["resultat"] for e in envois] == ["aucun destinataire", "envoye"], envois
    recent, ancien = envois
    assert ancien["alerte"] == "A-0007" and ancien["motif"] == "Urgence"
    assert ancien["nom"] == "Awa N." and ancien["canal"] == "sms" and ancien["horodatage"] > 0
    assert recent["motif"] == "Relance"
    assert "677553311" not in journal.read_text(encoding="utf-8").replace(" ", "")


def test_texte_court_avec_code_de_prise_en_charge():
    texte = expedition.texte_alerte(
        {"id": "A-0012", "equipement": "Z1-ELV-01", "niveau": "inspection",
         "t_mesuree": 71.0, "t_attendue": 58.6}, "Élévateur à godets",
        "https://smartpredict.example")
    assert "INSPECTION" in texte and "+12 °C" in texte and "OK A-0012" in texte
    assert texte.endswith("/#alerte/A-0012")


def test_journal_par_defaut_et_numero_masque():
    canaux = expedition.canaux_configures({})
    assert canaux["sms"].nom == "journal" and canaux["whatsapp"].nom == "journal"
    canaux["sms"].envoyer("+237 677 55 33 11", "Essai")
    contenu = Path(os.environ["SASI_JOURNAL_MESSAGES"]).read_text(encoding="utf-8")
    assert "Essai" in contenu and "677553311" not in contenu.replace(" ", "")


def test_requete_orange_conforme():
    appels = []

    def faux_appel(url, corps=None, entetes=None, methode="POST", donnees=None):
        appels.append((url, corps, entetes, donnees))
        return {"access_token": "jeton", "expires_in": 3600} if "token" in url else {}

    origine = expedition._appeler
    expedition._appeler = faux_appel
    try:
        canal = expedition.CanalOrange("id", "secret", "+237690000000")
        canal.envoyer("677553311", "Alerte")
        canal.envoyer("677553311", "Alerte 2")
    finally:
        expedition._appeler = origine
    jetons = [a for a in appels if "token" in a[0]]
    assert len(jetons) == 1, "le jeton est réutilisé tant qu'il est valide"
    url, corps, entetes, _ = appels[1]
    assert "tel%3A%2B237690000000" in url
    assert corps["outboundSMSMessageRequest"]["address"] == "tel:+237677553311"
    assert entetes["Authorization"] == "Bearer jeton"


def test_api_reponse_ok_par_sms():
    if not API:
        return
    if not serveur.COMPTES.lire("marc.t"):
        serveur.COMPTES.creer("marc.t", "Marc T.", "technicien", PHRASE, "+237 677 55 33 11")
    serveur.REGISTRE.moteur_local.signaler("Z3-PTR-01", "inspection", time.time())
    alerte = next(a for a in serveur.REGISTRE.moteur_local.alertes_ouvertes()
                  if a["equipement"] == "Z3-PTR-01")
    serveur.REGISTRE.appliquer("sasi/SIM01/alertes", alerte)
    client = TestClient(serveur.app)
    corps = {"de": "+237677553311", "texte": f"ok {alerte['id']} j'y vais"}
    assert client.post("/api/messages/entrant", json=corps).status_code == 401
    reponse = client.post("/api/messages/entrant", json=corps,
                          headers={"X-Sasi-Secret": "secret-operateur"})
    assert reponse.json()["traite"] is True, reponse.json()
    assert serveur.REGISTRE.alerte(alerte["id"])["etat"] == "acquittee"
    inconnu = client.post("/api/messages/entrant", json={"de": "+237600000000", "texte": corps["texte"]},
                          headers={"X-Sasi-Secret": "secret-operateur"})
    assert inconnu.json()["traite"] is False


def test_api_whatsapp_signature_verifiee():
    if not API:
        return
    client = TestClient(serveur.app)
    corps = json.dumps({"entry": [{"changes": [{"value": {"messages": [
        {"from": "237600000000", "text": {"body": "OK A-9999"}}]}}]}]}).encode()
    faux = client.post("/api/messages/whatsapp", content=corps,
                       headers={"X-Hub-Signature-256": "sha256=0000",
                                "Content-Type": "application/json"})
    assert faux.status_code == 401
    signature = "sha256=" + hmac.new(b"secret-meta", corps, hashlib.sha256).hexdigest()
    vrai = client.post("/api/messages/whatsapp", content=corps,
                       headers={"X-Hub-Signature-256": signature,
                                "Content-Type": "application/json"})
    assert vrai.status_code == 200 and vrai.json()["traites"][0]["traite"] is False


if __name__ == "__main__":
    if not API:
        print("  (fastapi ou httpx absent : la partie API est ignorée)")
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
