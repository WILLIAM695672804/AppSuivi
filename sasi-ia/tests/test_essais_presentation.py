"""Essais et présentation : mode exclusif, passerelle du jumeau Blender, remise à zéro.

Le serveur de messages est simulé ; on éprouve les règles du serveur et la remise
à zéro de chaque service, pas Blender.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

TEMPORAIRE = Path(tempfile.mkdtemp(prefix="sasi-essais-"))
os.environ.update(SASI_COOKIE_SECURE="0", SASI_COMPTES=str(TEMPORAIRE),
                  SASI_AUDIT=str(TEMPORAIRE / "audit.jsonl"),
                  SASI_DISCUSSIONS=str(TEMPORAIRE / "discussions"),
                  SASI_PREUVES=str(TEMPORAIRE / "preuves"),
                  SASI_RETOURS=str(TEMPORAIRE / "retours"),
                  SASI_BANC=str(TEMPORAIRE / "journaux" / "banc"),
                  SASI_PASSERELLE_JETON="jeton-de-test-passerelle-0123456789")
os.environ.pop("SASI_BASE", None)
os.environ.pop("SASI_MQTT", None)
os.environ.pop("SASI_BANC_ESSAI", None)

from api import essais  # noqa: E402
from ia.site import Site  # noqa: E402

SITE = Site.charger("brasserie")
PHRASE = "quatre mots dans le vent"
JETON = {"Authorization": "Bearer jeton-de-test-passerelle-0123456789"}


# ---------------------------------------------------------------- mode
def test_un_seul_mode_et_refus_pendant_un_essai():
    assert essais.lire_mode()["mode"] == "banc", "par défaut, le banc"
    assert essais.changer_mode("blender", "awa")["mode"] == "blender"
    try:
        essais.changer_mode("banc", "awa", passerelle_active=True)
        assert False, "changement accepté pendant une présentation"
    except RuntimeError:
        pass
    try:
        essais.changer_mode("blender", "awa", essai_en_cours=True)   # même mode : admis
        essais.changer_mode("banc", "awa", essai_en_cours=True)
        assert False, "changement accepté pendant un essai"
    except RuntimeError:
        pass
    os.environ["SASI_BANC_ESSAI"] = "0"
    try:
        assert essais.lire_mode() == {"mode": "aucun", "impose": True, "par": None, "le": None}
    finally:
        os.environ.pop("SASI_BANC_ESSAI")
    essais.changer_mode("banc", "awa")


# ---------------------------------------------------------------- passerelle
def test_passerelle_ne_laisse_passer_que_les_messages_du_jumeau():
    passerelle = essais.Passerelle(SITE)
    admis = passerelle.trier([
        {"sujet": "sasi/SIM01/CAM-01/mesures", "charge": {"zones": []}},
        {"sujet": "sasi/SIM01/jumeau/horloge", "charge": {"mode": "accelere",
                                                          "scenario": "S1-ELV-roulement"}},
        {"sujet": "sasi/SIM01/alertes", "charge": {"id": "A-9999"}},          # réservé à SASI
        {"sujet": "sasi/SIM01/interne/reinitialiser", "charge": {}},
        {"sujet": "sasi/AUTRE/CAM-01/mesures", "charge": {}},                 # autre site
        {"sujet": "sasi/SIM01/CAM-01/mesures", "charge": "texte"},
    ])
    assert [s for s, _ in admis] == ["sasi/SIM01/CAM-01/mesures", "sasi/SIM01/jumeau/horloge"]
    assert passerelle.refuses == 4 and passerelle.active()
    assert passerelle.etat()["scenario"] == "S1-ELV-roulement"
    passerelle.noter_retour("sasi/SIM01/niveaux", b'{"niveaux": {}}')
    numero, messages = passerelle.retours_depuis(0)
    assert numero == 1 and messages[0]["sujet"] == "sasi/SIM01/niveaux"
    assert passerelle.retours_depuis(1)[1] == []


# ---------------------------------------------------------------- remise à zéro
def test_fichiers_effaces_avec_copie_et_zones_gardees():
    retours, preuves = Path(os.environ["SASI_RETOURS"]), Path(os.environ["SASI_PREUVES"])
    (preuves / "traces").mkdir(parents=True, exist_ok=True)
    retours.mkdir(parents=True, exist_ok=True)
    (retours / "sim01.json").write_text('{"retours": [1]}', encoding="utf-8")
    (retours / "sim01_etiquettes.json").write_text("[]", encoding="utf-8")
    (retours / "sim01_contours.json").write_text("{}", encoding="utf-8")
    (preuves / "traces" / "sim01.jsonl").write_text("{}\n", encoding="utf-8")
    copie, effaces = essais.effacer_fichiers(SITE)
    assert not (retours / "sim01.json").exists() and not (retours / "sim01_etiquettes.json").exists()
    assert (retours / "sim01_contours.json").exists(), "zones des caméras gardées"
    assert (preuves / "traces").is_dir() and not any((preuves / "traces").iterdir())
    assert "boîte noire" in effaces and copie
    assert list(Path(copie).rglob("sim01.json")), "copie des retours rangée"
    assert essais.effacer_fichiers(SITE) == (None, []), "rien à effacer la seconde fois"


def test_services_remis_a_zero_sans_perdre_suspensions_ni_modeles():
    from alertes.moteur import MoteurAlertes
    from alertes.service import ServiceAlertes
    from api.registre import Registre
    from connecteur.main import Connecteur
    from ia.service import ServiceIA

    publies = []
    moteur = MoteurAlertes()
    moteur.suspendre(["Z1-ELV-01"], "permis_feu", 1000, "awa", "soudure", duree_s=3600)
    moteur.signaler("Z2-CHE-01", "inspection", 1000)
    service = ServiceAlertes(SITE, moteur=moteur, publier=lambda s, m: publies.append(s),
                             registre_retours=type("R", (), {"resume": lambda s: {}})())
    service.niveaux["Z2-CHE-01"] = "inspection"
    service.reinitialiser()
    assert not moteur.ouvertes and set(service.niveaux.values()) == {"normal"}
    assert "Z1-ELV-01" in moteur.suspensions, "permis de feu gardé"
    moteur.signaler("Z2-CHE-01", "inspection", 2000)
    assert moteur.ouvertes["Z2-CHE-01"].identifiant == "A-0001", "numérotation reprise"
    assert publies[-1].endswith("/niveaux")

    ia = ServiceIA(SITE, modeles={"CHD": object()}, seuils={"x": 1})
    ia.dernieres_mesures["Z2-CHE-01"] = (1, 2)
    ia.reinitialiser()
    assert ia.dernieres_mesures == {} and "CHD" in ia.modeles and ia.seuils == {"x": 1}

    connecteur = Connecteur(SITE)
    connecteur.horloge_donnees = 123.0
    connecteur.reinitialiser()
    assert connecteur.horloge_donnees is None

    registre = Registre(SITE)
    registre.alertes["A-0001"] = {}
    registre.suspensions = [{"equipement": "Z1-ELV-01"}]
    registre.reinitialiser()
    assert registre.alertes == {} and registre.suspensions, "suspensions gardées"


# ---------------------------------------------------------------- serveur
class FauxClient:
    def __init__(self):
        self.publies = []

    def publish(self, sujet, charge, qos=0):
        self.publies.append((sujet, charge))


def test_serveur_mode_passerelle_et_remise_a_zero():
    try:
        from fastapi.testclient import TestClient
        from api import serveur
        from aide_session import activer, confirmer, connecter
    except ImportError:
        return
    for ident, role in (("ess.admin", "administrateur"), ("ess.tech", "technicien")):
        if not serveur.COMPTES.lire(ident):
            serveur.COMPTES.creer(ident, ident, role, PHRASE)
    activer(serveur, "ess.admin")
    admin, tech, poste = TestClient(serveur.app), TestClient(serveur.app), TestClient(serveur.app)
    assert connecter(admin, serveur, "ess.admin", PHRASE).status_code == 200
    assert connecter(tech, serveur, "ess.tech", PHRASE).status_code == 200
    assert tech.get("/api/essais/mode").json()["mode"] == "banc", "le tableau de bord le lit"
    assert tech.put("/api/essais/mode", json={"mode": "blender"}).status_code == 403

    ancien = serveur.CLIENT_MQTT
    serveur.CLIENT_MQTT = FauxClient()
    try:
        message = {"messages": [{"sujet": "sasi/SIM01/CAM-01/mesures", "charge": {"zones": []}}]}
        assert poste.post("/api/passerelle/messages", json=message).status_code == 401
        assert poste.post("/api/passerelle/messages", json=message,
                          headers=JETON).status_code == 409, "mode banc : passerelle refusée"
        assert admin.put("/api/essais/mode", json={"mode": "blender"}).json()["mode"] == "blender"
        assert admin.post("/api/banc/essais", json={"scenario": "S1-ELV-roulement"}
                          ).status_code == 409, "mode présentation : banc refusé"
        recu = poste.post("/api/passerelle/messages", json=message, headers=JETON).json()
        assert recu == {"acceptes": 1, "refuses": 0}
        assert serveur.CLIENT_MQTT.publies[-1][0] == "sasi/SIM01/CAM-01/mesures"
        assert tech.get("/api/essais/mode").json()["en_direct"], "présentation visible"
        assert admin.put("/api/essais/mode", json={"mode": "banc"}).status_code == 409, \
            "pas de changement pendant que Blender envoie"

        depart = poste.get("/api/passerelle/retours?depuis=-1", headers=JETON).json()["numero"]
        faux = type("M", (), {"topic": serveur.SUJET_NIVEAUX,
                              "payload": json.dumps({"niveaux": {"Z1-ELV-01": "urgence"}}).encode()})
        serveur.sur_message_mqtt(None, None, faux)
        retours = poste.get(f"/api/passerelle/retours?depuis={depart}", headers=JETON).json()
        assert retours["messages"][0]["sujet"] == serveur.SUJET_NIVEAUX, "l'avis redescend"

        assert admin.post("/api/essais/reinitialiser").status_code == 428, "phrase exigée"
        confirmer(admin, serveur, "ess.admin", PHRASE)
        assert admin.post("/api/essais/reinitialiser").status_code == 409, \
            "remise à zéro refusée pendant la présentation"
        serveur._passerelle().vu_le = 0
        serveur.REGISTRE.alertes["A-0042"] = {"id": "A-0042"}
        bilan = admin.post("/api/essais/reinitialiser").json()
        assert bilan["base"] == "absente" and set(bilan["services"]) == {"connecteur", "ia",
                                                                        "alertes"}
        assert serveur.REGISTRE.alertes == {}
        assert any(s == serveur.SUJET_REINITIALISER for s, _ in serveur.CLIENT_MQTT.publies)
        assert tech.post("/api/essais/reinitialiser").status_code == 403
    finally:
        serveur.CLIENT_MQTT = ancien
        essais.changer_mode("banc", "test")


if __name__ == "__main__":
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
