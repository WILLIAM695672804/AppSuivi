"""Tests du service SFPP central, des étiquettes C0–C4, de la liaison GMAO et de l'API."""

import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

TEMPORAIRE = tempfile.mkdtemp(prefix="sfpp-test-")
os.environ["SASI_SITE"] = "sfpp_pilote"
os.environ["SASI_COOKIE_SECURE"] = "0"
os.environ["SASI_COMPTES"] = TEMPORAIRE
os.environ["SASI_AUDIT"] = str(Path(TEMPORAIRE) / "audit.jsonl")
os.environ["SASI_RETOURS"] = TEMPORAIRE
os.environ["SASI_GMAO"] = "journal"
for variable in ("SASI_BASE", "SASI_MQTT"):
    os.environ.pop(variable, None)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ia.site import Site
from sfpp import gmao, jumeau
from sfpp.etiquettes import RegistreEtiquettes
from sfpp.moteur import ModeleEquipement, MoteurPredictif, a_la_minute
from sfpp.service import ServiceSFPP, niveau_de

SITE = Site.charger("sfpp_pilote")
_CACHE = {}
PHRASE = "lampe verte sous le pont"


def moteur():
    if "m" not in _CACHE:
        minutes = []
        for k in range(3):
            plan = jumeau.planifier(SITE, f"S{k}", jours=8, graine=700 + k,
                                    defauts_par_equipement=3, part_vers_feu=0.8, feux_min=1)
            minutes.append(a_la_minute(jumeau.simuler(SITE, plan)["Z2-MOT-01"]))
        modele = ModeleEquipement(SITE, "Z2-MOT-01").apprendre(minutes[:2], minutes[2:],
                                                               journal=lambda m: None)
        modele.seuils = {"p5": 0.5, "p15": 0.3, "p30": 0.2}
        _CACHE["m"] = MoteurPredictif(SITE, {"Z2-MOT-01": modele}, "v-test")
    return _CACHE["m"]


def campagne_avec_feu():
    debut = 1780300800.0
    plan = jumeau.Campagne("feu", SITE.identifiant, "2026-06-01T00:00:00", 3, 77, [
        jumeau.Scenario("Z2-MOT-01", "frottement", debut + 86400 + 7 * 3600, 3 * 3600,
                        vers_feu=True)])
    return jumeau.simuler(SITE, plan)["Z2-MOT-01"]


def test_niveau_selon_les_seuils():
    seuils = {"p5": 0.5, "p15": 0.3, "p30": 0.2}
    base = {"p5": 0.0, "p15": 0.0, "p30": 0.0, "classe": "C0", "score_anomalie": 0.2}
    assert niveau_de(base, seuils) == "normal"
    assert niveau_de({**base, "classe": "C1", "score_anomalie": 2}, seuils) == "surveillance"
    assert niveau_de({**base, "p30": 0.25}, seuils) == "inspection"
    assert niveau_de({**base, "p5": 0.6}, seuils) == "urgence"


def test_service_bout_en_bout_jusqu_a_l_alerte():
    publies = []
    service = ServiceSFPP(SITE, moteur(), publier=lambda s, m: publies.append((s, json.loads(m))),
                          journal=lambda m: None)
    tableau = campagne_avec_feu()
    instant_feu = tableau.attrs["instants_feu"][0]
    grandeurs = [g for g in tableau.columns if g in
                 {"temperature_thermique", "temperature", "temperature_palier", "courant", "vitesse",
                  "vibration_rms", "vib_bande_1", "vib_bande_2", "vib_bande_3", "vib_bande_4",
                  "charge", "etat", "t_ambiante"}]
    fenetre = tableau.loc[instant_feu - 8 * 3600:instant_feu - 60]
    for message in jumeau.messages(fenetre, "Z2-MOT-01", grandeurs):
        service.recevoir(json.dumps(message))
    risques = [m for s, m in publies if s.endswith("/Z2-MOT-01/risque")]
    niveaux = [m for s, m in publies if s.endswith("/interne/niveaux")]
    assert len(risques) > 400, "une prédiction par minute close"
    assert {"p5", "p15", "p30", "classe", "scenario", "confiance", "action"} <= set(risques[-1])
    # les grandeurs de la minute accompagnent la prédiction (écran « Mesures du pilote »)
    assert {"temperature_palier", "vib_bande_3"} <= set(risques[-1]["grandeurs"])
    assert all(isinstance(v, (int, float)) for v in risques[-1]["grandeurs"].values())
    assert niveaux, "le risque monte avant l'inflammation et devient une alerte SASI"
    alerte = niveaux[-1]
    assert alerte["source"] == "sfpp" and alerte["niveau"] in ("inspection", "urgence")
    assert alerte["equipement"] == "Z2-MOT-01" and "probabilité de départ de feu" in alerte["raison"]
    assert alerte["facteurs"], "l'alerte est expliquée"
    assert instant_feu - alerte["secondes"] > 5 * 60, "anticipée d'au moins cinq minutes"


def test_service_ecarte_doublons_et_messages_invalides():
    service = ServiceSFPP(SITE, None, journal=lambda m: None)
    message = {"equipement": "Z2-MOT-01", "horodatage": 1000.0, "valeurs": {"courant": 20.0},
               "id_message": "abc"}
    service.recevoir(json.dumps(message))
    service.recevoir(json.dumps(message))
    service.recevoir(json.dumps({"equipement": "INCONNU", "horodatage": 1, "valeurs": {"x": 1}}))
    service.recevoir("pas du json")
    assert service.compteurs == {"messages": 1, "doublons": 1, "predictions": 0, "rejetes": 2}


def test_etiquettes_c0_c4_controlees():
    registre = RegistreEtiquettes(SITE, tempfile.mkdtemp(prefix="etiq-"), horloge=lambda: 10_000.0)
    fiche = registre.ajouter("Z1-TGBT-01", 1000, 2000, "C4", "Awa N.", commentaire="vapeur")
    assert fiche["id"].startswith("E-") and not fiche["appris"]
    for mauvais in [("Z1-TGBT-01", 1000, 2000, "C9"), ("Z1-TGBT-01", 2000, 1000, "C1"),
                    ("Z1-TGBT-01", 1000, 20_000, "C1"), ("X", 1, 2, "C1")]:
        try:
            registre.ajouter(*mauvais, "Awa N.")
            raise AssertionError(f"étiquette invalide acceptée : {mauvais}")
        except ValueError:
            pass
    try:
        registre.ajouter("Z1-TGBT-01", 1000, 2000, "C3", "Awa N.")
        raise AssertionError("un C3 sans compte rendu est refusé")
    except ValueError:
        pass
    assert RegistreEtiquettes.classe_a(registre.toutes(), [500, 1500]) == [None, "C4"]
    registre.marquer_apprises([fiche["id"]])
    assert registre.a_apprendre("Z1-TGBT-01") == []


def test_gmao_journal_webhook_et_odoo():
    bon = {"id": "BI-0007", "alerte": "A-0001", "equipement": "Z2-MOT-01", "statut": "ouvert",
           "priorite": "immédiate", "consigne": "Arrêter", "diagnostic": {
               "raison": "Le palier chauffe", "cause": "Frottement", "action_cause": "Courroie"}}
    with tempfile.TemporaryDirectory() as dossier:
        resultat = gmao.transmettre(bon, "Site", gmao.GMAOJournal(Path(dossier) / "g.log"))
        assert resultat["envoye"]
        assert json.loads((Path(dossier) / "g.log").read_text())["reference"] == "BI-0007"
    requetes = []

    def ouvrir(requete, timeout):
        requetes.append(requete)
        return SimpleNamespace(status=201, __enter__=lambda s: s, __exit__=lambda *a: None)

    class Reponse:
        status = 201

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    webhook = gmao.GMAOWebhook("https://gmao.exemple/api/bons", "jeton",
                               ouvrir=lambda r, timeout: (requetes.append(r), Reponse())[1])
    assert webhook.envoyer(gmao.fiche_bon(bon))["envoye"]
    assert requetes[0].get_header("Idempotency-key") == "BI-0007"
    assert requetes[0].get_header("Authorization") == "Bearer jeton"
    try:
        gmao.GMAOWebhook("http://gmao.exemple/api")
        raise AssertionError("HTTP en clair refusé")
    except ValueError:
        pass

    class Odoo:
        def __init__(self):
            self.crees = []

        def __call__(self, url):
            return self

        def authenticate(self, *a):
            return 7

        def execute_kw(self, base, uid, jeton, modele, methode, arguments, options):
            if methode == "search":
                return [42] if self.crees else []
            if methode == "create":
                self.crees.append(arguments[0])
                return 42
            return True

    faux = Odoo()
    odoo = gmao.GMAOOdoo("https://odoo.exemple", "prod", "sasi", "cle", serveur=faux)
    premier = odoo.envoyer(gmao.fiche_bon(bon))
    second = odoo.envoyer(gmao.fiche_bon(bon))
    assert premier == {"envoye": True, "gmao": "odoo", "id": 42, "mis_a_jour": False}
    assert second["mis_a_jour"] and len(faux.crees) == 1, "idempotent : pas de doublon"
    assert faux.crees[0]["priority"] == "3"


def test_gmao_injoignable_ne_bloque_rien():
    class Panne:
        nom = "webhook"

        def envoyer(self, fiche):
            raise OSError("délai dépassé")

    messages = []
    resultat = gmao.transmettre({"id": "BI-1", "equipement": "X", "statut": "ouvert"}, gmao=Panne(),
                                journal=messages.append)
    assert resultat["envoye"] is False and "non transmis" in messages[0]


def test_api_sfpp():
    try:
        from fastapi.testclient import TestClient
        from api import serveur
    except ImportError:
        print("  (fastapi absent : ignoré)")
        return
    if not serveur.COMPTES.lire("admin"):
        serveur.COMPTES.creer("admin", "Admin", "administrateur", PHRASE)
        serveur.COMPTES.creer("tech", "Marc T.", "technicien", PHRASE)
        serveur.COMPTES.creer("dir", "Direction", "direction", PHRASE)
    serveur.REGISTRE.appliquer("sasi/SFPP01/Z1-TGBT-01/risque", json.dumps({
        "equipement": "Z1-TGBT-01", "horodatage": 9e9, "p30": 0.4, "classe": "C2"}))

    def connecte(identifiant):
        client = TestClient(serveur.app)
        assert client.post("/api/session", json={"identifiant": identifiant,
                                                 "phrase": PHRASE}).status_code == 200
        return client

    assert TestClient(serveur.app).get("/api/sfpp/risque").status_code == 401
    technicien = connecte("tech")
    risque = technicien.get("/api/sfpp/risque").json()
    assert risque["actif"] and risque["equipements"]["Z1-TGBT-01"]["p30"] == 0.4
    assert set(risque["classes"]) == {"C0", "C1", "C2", "C3", "C4"}
    assert len(technicien.get("/api/sfpp/equipements/Z1-TGBT-01/risque?heures=24").json()) == 1
    assert technicien.get("/api/sfpp/equipements/INCONNU/risque").status_code == 404
    etiquette = {"equipement": "Z1-TGBT-01", "debut": 1000, "fin": 2000, "classe": "C4",
                 "commentaire": "vapeur de nettoyage"}
    cree = technicien.post("/api/sfpp/etiquettes", json=etiquette)
    assert cree.status_code == 200 and cree.json()["par"] == "Marc T."
    assert connecte("dir").post("/api/sfpp/etiquettes", json=etiquette).status_code == 403
    assert technicien.post("/api/sfpp/etiquettes",
                           json={**etiquette, "classe": "C7"}).status_code == 422
    assert technicien.get("/api/sfpp/etiquettes").json()[0]["classe"] == "C4"
    assert "versions" in technicien.get("/api/sfpp/modele").json()


def test_probabilite_et_seuil_lisibles():
    """« urgence » à côté de « 0 % » : la phrase doit montrer la décimale et le seuil."""
    from sfpp.service import _motif_du_niveau, _pourcent
    assert _pourcent(0.00397) == "0,4 %" and _pourcent(0.43) == "43 %"
    seuils = {"p5": 0.0033, "p15": 0.007, "p30": 0.0143}
    assert "0,3 %" in _motif_du_niveau("urgence", {"p5": 0.004}, seuils)
    motif = _motif_du_niveau("inspection", {"p5": 0.001, "p15": 0.008, "p30": 0.01}, seuils)
    assert "15 min" in motif and "30 min" not in motif



def test_risque_sans_valeur_non_finie():
    """Un NaN du moteur rendait /api/sfpp/risque en erreur 500 (JSON non conforme)."""
    import math
    import numpy as np
    from api.registre import Registre
    from sfpp.service import valeurs_finies
    propre = valeurs_finies({"p5": float("nan"), "contributions": [1.0, float("inf")],
                             "confiance": np.float64("nan"), "classe": "C2"})
    assert propre == {"p5": None, "contributions": [1.0, None], "confiance": None, "classe": "C2"}
    json.dumps(propre, allow_nan=False)
    registre = Registre(SITE)
    equipement = SITE.liste()[0]
    registre.appliquer(f"sasi/{SITE.identifiant}/{equipement}/risque",
                      '{"equipement": "%s", "p5": NaN, "seuils": [Infinity, 0.5]}' % equipement)
    fiche = registre.risques[equipement]
    assert fiche["p5"] is None and fiche["seuils"] == [None, 0.5]
    assert not any(isinstance(v, float) and not math.isfinite(v) for v in fiche["seuils"] if v)
    json.dumps(registre.risques, allow_nan=False)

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
