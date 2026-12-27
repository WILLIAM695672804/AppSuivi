"""Banc d'essai : scénarios du jumeau joués depuis l'application, sans Blender.

Le serveur de messages et SASI sont simulés : on éprouve le banc (catalogue,
aperçu, rédaction par l'IA, déroulement, bilan), la retenue des SMS pendant un
essai et les droits d'accès.
"""

import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

TEMPORAIRE = tempfile.mkdtemp(prefix="sasi-banc-")
os.environ.update(SASI_COOKIE_SECURE="0", SASI_COMPTES=TEMPORAIRE,
                  SASI_AUDIT=str(Path(TEMPORAIRE) / "audit.jsonl"),
                  SASI_DISCUSSIONS=str(Path(TEMPORAIRE) / "discussions"),
                  SASI_PREUVES=TEMPORAIRE, SASI_RETOURS=str(Path(TEMPORAIRE) / "retours"),
                  SASI_BANC=str(Path(TEMPORAIRE) / "banc"),
                  SASI_JOURNAL_MESSAGES=str(Path(TEMPORAIRE) / "messages.log"),
                  SASI_RELAIS_JETON="jeton-de-test-relais-0123456789")
os.environ.pop("SASI_BASE", None)
os.environ.pop("SASI_MQTT", None)
os.environ.pop("SASI_BANC_ESSAI", None)

from api import banc_essai  # noqa: E402
from ia.site import Site  # noqa: E402

SITE = Site.charger("brasserie")
PHRASE = "quatre mots dans le vent"
JETON = {"Authorization": "Bearer jeton-de-test-relais-0123456789"}


# ---------------------------------------------------------------- catalogue et aperçu
def test_catalogue_et_apercu_deterministe():
    catalogue = banc_essai.catalogue(SITE)
    assert {"S0-journee-normale", "S1-ELV-roulement"} <= {s["id"] for s in catalogue}
    fiche = banc_essai.nettoyer(banc_essai.lire("S1-ELV-roulement", SITE))
    premier, second = banc_essai.apercu(fiche, SITE), banc_essai.apercu(fiche, SITE)
    courbe = premier["series"]["Z1-ELV-01"]
    assert courbe["points"] == second["series"]["Z1-ELV-01"]["points"], "même graine, même courbe"
    assert len(courbe["points"]) == fiche["duree_min"] + 1, "un point par minute"
    assert courbe["franchissements"]["inspection"] is not None
    assert premier["niveau_par_seuils"] == fiche["solution"]["niveau_attendu"] == "urgence"


def test_parametres_hors_bornes_refuses():
    fiche = banc_essai.nettoyer(banc_essai.lire("S1-ELV-roulement", SITE))
    fiche["facteur"] = 1000
    fiche["pannes"][0]["equipement"] = "Z9-INCONNU"
    erreurs = banc_essai.apercu(fiche, SITE)["erreurs"]
    assert any("inconnu" in e for e in erreurs), erreurs
    try:
        banc_essai.lire("../../etc/passwd", SITE)
        assert False, "identifiant de chemin accepté"
    except KeyError:
        pass


# ---------------------------------------------------------------- rédaction par l'IA
def test_intention_du_llm_devient_scenario_jouable():
    intention = {"titre": "Chaudière qui s'encrasse", "resume": "…", "duree_min": 60,
                 "pannes": [{"equipement": "Z4-CHV-01", "type": "friction_roulement",
                             "debut_min": 20, "duree_min": 30, "gravite": "severe",
                             "description": "filtre encrassé"}],
                 "solution": {"cause": "Filtre d'air comburant colmaté.",
                              "actions": ["Nettoyer le filtre."], "fausses_pistes": []}}
    fiche, ajustements = banc_essai.fiche_depuis_intention(intention, SITE, "chaudière", "awa")
    panne = fiche["pannes"][0]
    possibles = banc_essai.familles_de_pannes(SITE)["Z4-CHV-01"]["pannes_possibles"]
    assert panne["type"] in possibles, "type impossible pour cette famille remplacé"
    assert any("remplacé" in a for a in ajustements), ajustements
    assert fiche["duree_min"] >= panne["debut_min"] + panne["duree_min"]
    assert panne["intensite"] > 0, "intensité calculée par le banc, pas par le LLM"
    fiche = banc_essai.nettoyer(fiche)
    calcul = banc_essai.completer_solution(fiche, SITE)
    assert not calcul["erreurs"], calcul["erreurs"]
    assert fiche["solution"]["niveau_attendu"] in ("surveillance", "inspection", "urgence")
    assert fiche["solution"]["detection_max_min"] is not None


def test_file_des_redactions_et_enregistrement():
    generations = banc_essai.Generations()
    demande = generations.demander("un brûleur qui s'emballe", "awa")
    pris = generations.prendre()
    assert pris["id"] == demande["id"] and generations.prendre() is None
    travail = banc_essai.travail_pour_le_relais(pris, SITE)
    assert travail["type"] == "scenario" and travail["equipements"]
    try:
        generations.lire(demande["id"], "marc")
        assert False, "demande d'autrui lue"
    except KeyError:
        pass
    intention = {"titre": "Brûleur bloqué", "resume": "Le brûleur reste en position haute.",
                 "duree_min": 120, "pannes": [{"equipement": "Z2-CHE-01",
                                               "type": "surchauffe_bruleur", "debut_min": 30,
                                               "duree_min": 60, "gravite": "moyenne",
                                               "description": "brûleur bloqué"}],
                 "solution": {"cause": "Vanne de gaz bloquée ouverte.",
                              "actions": ["Couper le gaz."], "fausses_pistes": []}}
    rendu = generations.rendre(demande["id"], SITE, intention)
    assert rendu["statut"] == "pret", rendu
    assert rendu["fiche"]["id"] in {s["id"] for s in banc_essai.catalogue(SITE)}
    assert banc_essai.lire(rendu["fiche"]["id"], SITE)["origine"] == "ia"


# ---------------------------------------------------------------- déroulement
class FauxClient:
    """Serveur de messages simulé : SASI répond par une alerte dès que l'élévateur chauffe."""

    def __init__(self, essai_de, etrangers=0):
        self.essai_de = essai_de
        self.publies = []
        self.etrangers = etrangers
        self.alerte_emise = False

    def subscribe(self, *_, **__):
        pass

    def unsubscribe(self, *_):
        pass

    def loop_stop(self):
        pass

    def disconnect(self):
        pass

    def publish(self, sujet, charge, qos=0):
        self.publies.append(sujet)
        essai = self.essai_de()
        if self.etrangers:
            self.etrangers -= 1
            essai.recus.put(("sasi/SIM01/CAM-01/mesures", "{}"))
        if sujet.endswith("/mesures") and not self.alerte_emise and essai.minute > 80:
            for zone in json.loads(charge)["zones"]:
                if zone["equipement"] == "Z1-ELV-01":
                    self.alerte_emise = True
                    debut = (banc_essai.scenarios.lire_instant(essai.fiche["debut"]).timestamp()
                             + essai.minute * 60)
                    essai.recus.put(("sasi/SIM01/alertes", json.dumps({
                        "id": "A-0001", "equipement": "Z1-ELV-01", "niveau": "inspection",
                        "debut": debut, "cause": "friction du roulement"})))


def _court(fiche):
    fiche = dict(fiche, duree_min=150)
    fiche["pannes"] = [dict(fiche["pannes"][0], debut_min=60, duree_min=80)]
    return fiche


def test_essai_publie_le_scenario_et_dresse_le_bilan():
    ancien = banc_essai.VERIFICATION_S, banc_essai.ECOUTE_FINALE_S
    banc_essai.VERIFICATION_S, banc_essai.ECOUTE_FINALE_S = 0.1, 0.1
    try:
        fiche = _court(banc_essai.nettoyer(banc_essai.lire("S1-ELV-roulement", SITE)))
        essai = banc_essai.Essai(fiche, SITE, 240, "awa", client_mqtt=None)
        essai.client = FauxClient(lambda: essai)
        essai.start()
        essai.join(timeout=60)
        etat = essai.etat()
        assert etat["statut"] == "termine", etat["erreur"]
        sujets = essai.client.publies
        assert sujets[0].endswith("/jumeau/horloge") and sujets[-1].endswith("/jumeau/horloge")
        assert sum(s.endswith("/mesures") for s in sujets) > 1000, "mise en route publiée"
        panne = etat["bilan"]["pannes"][0]
        assert panne["detectee"] and panne["delai_min"] is not None, etat["bilan"]
        assert etat["alertes"][0]["id"] == "A-0001"
        archive = banc_essai.Banc(SITE).resultat(etat["id"])
        assert archive["fiche"]["id"] == fiche["id"], "bilan archivé avec sa fiche"
    finally:
        banc_essai.VERIFICATION_S, banc_essai.ECOUTE_FINALE_S = ancien


def test_essai_refuse_si_le_site_recoit_deja_des_mesures():
    ancien = banc_essai.VERIFICATION_S
    banc_essai.VERIFICATION_S = 0.3
    try:
        fiche = _court(banc_essai.nettoyer(banc_essai.lire("S1-ELV-roulement", SITE)))
        essai = banc_essai.Essai(fiche, SITE, 240, "awa")
        essai.client = FauxClient(lambda: essai)
        essai.recus.put(("sasi/SIM01/CAM-01/mesures", "{}"))
        essai.start()
        essai.join(timeout=10)
        assert essai.statut == "erreur" and "publient déjà" in essai.erreur, essai.erreur
        assert not any(s.endswith("/mesures") for s in essai.client.publies), "rien publié"
    finally:
        banc_essai.VERIFICATION_S = ancien


# ---------------------------------------------------------------- SMS retenus
def test_sms_retenus_pendant_un_scenario():
    from alertes.service import ServiceAlertes
    envoyes = []
    service = ServiceAlertes(SITE, envoyer_sms=lambda d, t, **_: envoyes.append(t) or True,
                             registre_retours=type("R", (), {"resume": lambda s: {}})())
    service.traiter_horloge({"mode": "accelere", "facteur": 60, "scenario": "S1-ELV-roulement"})
    assert service.envoyer_sms("securite", "URGENCE Z1-ELV-01") and envoyes == []
    journal = Path(os.environ["SASI_JOURNAL_MESSAGES"])
    from alertes import expedition
    if expedition.JOURNAL_MESSAGES == journal:
        assert "non envoyé" in journal.read_text(encoding="utf-8")
    service.traiter_horloge({"mode": "reel", "facteur": 1, "scenario": None})
    service.envoyer_sms("securite", "URGENCE réelle")
    assert envoyes == ["URGENCE réelle"], "envois rétablis à la fin de l'essai"


# ---------------------------------------------------------------- serveur
def test_droits_et_rédaction_par_le_relais():
    try:
        from fastapi.testclient import TestClient
        from api import serveur
        from aide_session import activer, connecter
    except ImportError:
        return
    for ident, role in (("banc.admin", "administrateur"), ("banc.tech", "technicien")):
        if not serveur.COMPTES.lire(ident):
            serveur.COMPTES.creer(ident, ident, role, PHRASE)
    activer(serveur, "banc.admin")
    tech, admin, relais = TestClient(serveur.app), TestClient(serveur.app), TestClient(serveur.app)
    assert connecter(tech, serveur, "banc.tech", PHRASE).status_code == 200
    assert tech.get("/api/banc").status_code == 403, "le technicien ne joue pas de scénario"
    assert connecter(admin, serveur, "banc.admin", PHRASE).status_code == 200
    accueil = admin.get("/api/banc").json()
    assert accueil["actif"] and accueil["catalogue"], accueil
    apercu = admin.post("/api/banc/apercu", json={"fiche": admin.get(
        "/api/banc/scenarios/S1-ELV-roulement").json()}).json()
    assert apercu["series"]["Z1-ELV-01"]["points"]
    assert admin.post("/api/banc/essais", json={"scenario": "S1-ELV-roulement"}).status_code == 503, \
        "sans serveur de messages, aucun essai"

    demande = admin.post("/api/banc/generer", json={"consigne": "roulement sec"}).json()
    travail = relais.get("/api/relais/travail", headers=JETON).json()
    assert travail["type"] == "scenario" and travail["id"] == demande["id"]
    retour = relais.post("/api/relais/scenario", headers=JETON, json={
        "id": demande["id"], "intention": {
            "titre": "Roulement sec", "resume": "…", "duree_min": 240,
            "pannes": [{"equipement": "Z1-ELV-01", "type": "friction_roulement",
                        "debut_min": 30, "duree_min": 180, "gravite": "moyenne",
                        "description": "graisse absente"}],
            "solution": {"cause": "Roulement non graissé.", "actions": ["Graisser."],
                         "fausses_pistes": []}}}).json()
    assert retour["statut"] == "pret", retour
    lu = admin.get(f"/api/banc/generations/{demande['id']}").json()
    assert lu["statut"] == "pret" and lu["fiche"]["origine"] == "ia"
    assert relais.post("/api/relais/scenario", json={"id": "x"}).status_code in (401, 403)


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
