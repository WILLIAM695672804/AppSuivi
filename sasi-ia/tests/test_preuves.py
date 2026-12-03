"""Tests des preuves : image, bons d'intervention, rapports (A-03, A-05, A-07, A-11).

La partie API nécessite fastapi et httpx ; le reste n'utilise que Python.
"""

import base64
import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("SASI_GMAO_JOURNAL", str(Path(tempfile.mkdtemp()) / "gmao.log"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

TEMPORAIRE = tempfile.mkdtemp(prefix="sasi-preuves-")
os.environ.update({"SASI_COOKIE_SECURE": "0", "SASI_COMPTES": TEMPORAIRE,
                   "SASI_AUDIT": str(Path(TEMPORAIRE) / "audit.jsonl"),
                   "SASI_RETOURS": str(Path(TEMPORAIRE) / "retours"),
                   "SASI_PREUVES": str(Path(TEMPORAIRE) / "preuves")})
os.environ.pop("SASI_BASE", None)
os.environ.pop("SASI_MQTT", None)

from alertes import thermographie
from alertes.interventions import RegistreInterventions
from api import images, rapports_html
from ia.site import Site

try:
    from fastapi.testclient import TestClient
    from api import serveur
    API = True
except ImportError:
    API = False

PHRASE = "lampe verte sous le pont"


# ---------------------------------------------------------------- images
def test_png_aller_retour_et_recadrage():
    lignes = [bytearray(sum(([x * 10, y * 10, 0] for x in range(8)), [])) for y in range(6)]
    octets = images.ecrire_png(8, 6, 3, lignes)
    largeur, hauteur, canaux, relues = images.lire_png(octets)
    assert (largeur, hauteur, canaux) == (8, 6, 3) and relues == lignes
    coupe, recadree = images.recadrer(octets, [2, 1, 3, 2], marge=0)
    assert recadree
    l, h, _, contenu = images.lire_png(coupe)
    assert (l, h) == (3, 2) and contenu[0][:3] == bytearray([20, 10, 0])


def test_recadrage_sans_cadre_ou_image_illisible():
    assert images.recadrer(b"pas une image", [0, 0, 2, 2]) == (b"pas une image", False)
    octets = images.ecrire_png(2, 2, 1, [bytearray(2), bytearray(2)])
    assert images.recadrer(octets, None) == (octets, False)


def test_thermogramme_simule_lisible():
    octets = images.thermogramme(32, 24, [(16, 12, 5, 90.0)], t_fond=30.0)
    largeur, hauteur, canaux, lignes = images.lire_png(octets)
    centre = lignes[12][16 * 3:16 * 3 + 3]
    coin = lignes[0][0:3]
    assert sum(centre) > sum(coin), "la tache chaude est plus claire que le fond"


# ---------------------------------------------------------------- bons
ALERTE = {"id": "A-0007", "equipement": "Z1-ELV-01", "niveau": "inspection",
          "etat": "ouverte", "raison": "Le moteur chauffe.", "cause": "Friction",
          "t_mesuree": 71.2, "t_attendue": 58.0}


def test_bon_cree_depuis_l_alerte_avec_diagnostic_fige():
    with tempfile.TemporaryDirectory() as dossier:
        registre = RegistreInterventions("SIM01", dossier=dossier)
        bon = registre.creer(ALERTE, "Awa N.", "Marc T.")
        assert bon["id"] == "BI-0001" and bon["priorite"] == "dans la journée"
        assert bon["diagnostic"]["t_mesuree"] == 71.2 and bon["diagnostic"]["cause"] == "Friction"
        try:
            registre.creer(ALERTE, "Awa N.")
            raise AssertionError("deux bons ouverts pour la même alerte")
        except ValueError:
            pass


def test_bon_termine_exige_les_travaux():
    with tempfile.TemporaryDirectory() as dossier:
        registre = RegistreInterventions("SIM01", dossier=dossier)
        bon = registre.creer(ALERTE, "Awa N.")
        try:
            registre.modifier(bon["id"], "Marc T.", statut="termine")
            raise AssertionError("bon terminé sans travaux")
        except ValueError:
            pass
        fini = registre.modifier(bon["id"], "Marc T.", statut="termine",
                                 travaux="Roulement remplacé", pieces="6205-2RS")
        assert fini["termine_le"] and len(fini["journal"]) == 2
        try:
            registre.modifier(bon["id"], "Marc T.", travaux="retouche")
            raise AssertionError("bon clos modifié")
        except ValueError:
            pass


# ---------------------------------------------------------------- thermographie
def test_thermographie_classe_les_equipements():
    site = Site.charger("brasserie")
    basse, haute = site.plage("Z1-ELV-01")
    inspection, _ = site.seuils_fixes("Z1-ELV-01")
    series = {"Z1-ELV-01": [(0, basse + 1), (60, inspection + 1)],
              "Z1-MOU-01": [(0, sum(site.plage("Z1-MOU-01")) / 2)]}
    rapport = thermographie.calculer(site, series)
    lignes = {l["equipement"]: l for l in rapport["equipements"]}
    assert lignes["Z1-ELV-01"]["etat"] == "à inspecter"
    assert lignes["Z1-MOU-01"]["etat"] == "conforme"
    assert lignes["Z2-CHE-01"]["etat"] == "sans mesure"
    assert rapport["equipements"][0]["equipement"] == "Z1-ELV-01", "le plus grave en tête"


def test_thermographie_ecart_neta_entre_phases():
    site = Site.charger("brasserie")
    series = {"Z4-ARM-01-A": [(0, 40.0), (60, 40.0)], "Z4-ARM-01-B": [(0, 40.0), (60, 57.0)],
              "Z4-ARM-01-C": [(0, 40.5), (60, 40.5)]}
    lignes = {l["equipement"]: l for l in thermographie.calculer(site, series)["equipements"]}
    assert lignes["Z4-ARM-01-B"]["classe_neta"] == "urgence", lignes["Z4-ARM-01-B"]
    assert lignes["Z4-ARM-01-B"]["etat"] == "critique"


# ---------------------------------------------------------------- rapport HTML
def test_rapport_incident_echappe_les_saisies():
    alerte = dict(ALERTE, compte_rendu="<script>alert(1)</script>", justifiee=True,
                  evenements=[{"type": "creation", "secondes": 0, "par": "systeme"}])
    document = rapports_html.rapport_incident(alerte, {"nom": "Élévateur"}, provisoire=True)
    assert "<script>" not in document and "&lt;script&gt;" in document
    assert "provisoire" in document.lower()
    assert len(rapports_html.empreinte(document)) == 64


def test_thermographie_tient_compte_des_alertes():
    """246,9 °C dans la plage 150–250 °C, mais alerte d'urgence ouverte : pas « conforme »."""
    site = Site.charger("brasserie")
    series = {"Z2-CHE-01": [(0, 200.0), (60, 246.9)]}
    ouverte = [{"id": "A-1", "equipement": "Z2-CHE-01", "niveau": "urgence", "justifiee": None}]
    fausse = [{**ouverte[0], "justifiee": False}]
    ligne = lambda r: next(l for l in r["equipements"] if l["equipement"] == "Z2-CHE-01")
    assert ligne(thermographie.calculer(site, series, alertes=ouverte))["etat"] == "à inspecter"
    assert ligne(thermographie.calculer(site, series, alertes=fausse))["etat"] == "conforme"
    assert "plage normale" in ligne(thermographie.calculer(site, series))["motif"]


# ---------------------------------------------------------------- API de bout en bout
def _client(identifiant, role):
    if not serveur.COMPTES.lire(identifiant):
        serveur.COMPTES.creer(identifiant, identifiant, role, PHRASE)
    client = TestClient(serveur.app)
    assert client.post("/api/session", json={"identifiant": identifiant,
                                             "phrase": PHRASE}).status_code == 200
    return client


def _alerte_simulee(identifiant, debut):
    fiche = {"id": identifiant, "equipement": "Z1-ELV-01", "niveau": "inspection",
             "etat": "ouverte", "debut": debut, "raison": "Chauffe", "evenements": [
                 {"type": "creation", "secondes": debut, "par": "systeme"}]}
    serveur.REGISTRE.appliquer("sasi/SIM01/alertes", fiche)
    return fiche


def test_api_capture_relecture_et_image():
    if not API:
        return
    camera = serveur.SITE.camera("Z1-ELV-01")
    octets = images.thermogramme(16, 12, [(8, 6, 3, 80.0)], 30.0)
    maintenant = time.time()
    serveur.REGISTRE.appliquer(f"sasi/SIM01/{camera}/image", {
        "camera": camera, "secondes": maintenant, "simulee": True,
        "donnees": base64.b64encode(octets).decode()})
    _alerte_simulee("A-9001", maintenant)
    client = _client("marc.t", "technicien")
    reponse = client.get("/api/alertes/A-9001/image")
    assert reponse.status_code == 200 and reponse.content.startswith(images.SIGNATURE)
    assert reponse.headers["x-image-simulee"] == "1"
    assert client.get("/api/alertes/A-9001/relecture").json()["image"] is True
    assert client.get("/api/alertes/A-0000/image").status_code == 404


def test_api_bon_bloque_la_cloture_puis_rapport_fige():
    if not API:
        return
    serveur.REGISTRE.moteur_local.signaler("Z1-ELV-01", "inspection", time.time())
    alerte = next(a for a in serveur.REGISTRE.moteur_local.alertes_ouvertes()
                  if a["equipement"] == "Z1-ELV-01")
    serveur.REGISTRE.alertes.pop("A-9001", None)
    serveur.REGISTRE.appliquer("sasi/SIM01/alertes", alerte)
    securite = _client("awa.n", "securite")
    bon = securite.post("/api/alertes/Z1-ELV-01/intervention", json={"assigne_a": "Marc T."})
    assert bon.status_code == 200, bon.text
    technicien = _client("marc.t", "technicien")
    refus = technicien.post("/api/alertes/Z1-ELV-01/cloturer",
                            json={"constat": "Roulement changé", "justifiee": True})
    assert refus.status_code == 409, refus.text
    provisoire = technicien.get(f"/api/alertes/{alerte['id']}/rapport").text
    assert "provisoire" in provisoire.lower()
    ok = technicien.post("/api/alertes/Z1-ELV-01/cloturer",
                         json={"constat": "Roulement changé", "justifiee": True,
                               "bon_ouvert_assume": True})
    assert ok.status_code == 200, ok.text
    fige = Path(os.environ["SASI_PREUVES"]) / "rapports" / f"{alerte['id']}.html"
    assert fige.exists(), "rapport figé à la clôture"
    trace = [e for e in serveur.AUDIT.lire(20) if e["action"] == "rapport_incident_fige"]
    assert trace and trace[0]["details"]["sha256"] == rapports_html.empreinte(
        fige.read_text(encoding="utf-8"))


def test_api_rapport_de_thermographie():
    if not API:
        return
    client = _client("awa.n", "securite")
    assert "equipements" in client.get("/api/rapports/thermographie?jours=7").json()
    page = client.get("/api/rapports/thermographie?jours=7&format=html")
    assert page.status_code == 200 and "Rapport de thermographie" in page.text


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
