"""Garde de l'API de bout en bout : comptes, droits, origine, en-têtes, audit (A-06).

Nécessite fastapi et httpx (TestClient) : ignoré sinon.
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

TEMPORAIRE = tempfile.mkdtemp(prefix="sasi-test-")
os.environ["SASI_COOKIE_SECURE"] = "0"
os.environ["SASI_COMPTES"] = TEMPORAIRE
os.environ["SASI_AUDIT"] = str(Path(TEMPORAIRE) / "audit.jsonl")
os.environ["SASI_RETOURS"] = str(Path(TEMPORAIRE) / "retours")
os.environ.pop("SASI_BASE", None)
os.environ.pop("SASI_MQTT", None)

try:
    from fastapi.testclient import TestClient
    from api import serveur
    PRET, MOTIF = True, None
except ImportError as souci:          # fastapi ou httpx absents
    PRET, MOTIF = False, str(souci)

PHRASE = "lampe verte sous le pont"

from aide_session import activer, confirmer, connecter  # noqa: E402


def _preparer():
    if not serveur.COMPTES.lire("admin"):
        serveur.COMPTES.creer("admin", "Admin", "administrateur", PHRASE)
        serveur.COMPTES.creer("marc.t", "Marc T.", "technicien", PHRASE)
        serveur.COMPTES.creer("dir", "Direction", "direction", PHRASE)
        serveur.COMPTES.creer("chef", "Chef", "superadmin", PHRASE, console=True)
        activer(serveur, "admin")
        activer(serveur, "chef")


def client_connecte(identifiant):
    client = TestClient(serveur.app)
    reponse = connecter(client, serveur, identifiant, PHRASE)
    assert reponse.status_code == 200, reponse.text
    return client


def test_envois_reserves_a_l_administration_sante_aux_equipes():
    _preparer()
    technicien, admin, chef = (client_connecte(i) for i in ("marc.t", "admin", "chef"))
    assert technicien.get("/api/messages/envois").status_code == 403
    reponse = admin.get("/api/messages/envois")
    assert reponse.status_code == 200 and "envois" in reponse.json()
    sante = technicien.get("/api/exploitation/sante")
    assert sante.status_code == 200, sante.text
    assert {"equipements_total", "cameras", "serveur_de_messages"} <= set(sante.json())
    assert "cle_audit" not in sante.json(), "aucun détail de sécurité pour les équipes"
    assert chef.get("/api/exploitation/sante").status_code == 403, "le super-administrateur n'exploite pas"


def test_lecture_sans_compte_refusee():
    client = TestClient(serveur.app)
    assert client.get("/api/alertes").status_code == 401
    assert client.get("/api/sante").status_code == 200
    reponse = client.get("/api/session")
    assert reponse.status_code == 401


def test_connexion_cookie_et_droits():
    client = client_connecte("marc.t")
    cookie = client.cookies.get(serveur.COOKIE)
    assert cookie, "cookie de session posé"
    session = client.get("/api/session").json()
    assert session["role"] == "technicien" and "cloturer" in session["droits"]
    assert "empreinte" not in session
    assert client.get("/api/alertes").status_code == 200


def test_attributs_du_cookie():
    client = TestClient(serveur.app)
    reponse = client.post("/api/session", json={"identifiant": "marc.t", "phrase": PHRASE})
    entete = reponse.headers["set-cookie"].lower()
    assert "httponly" in entete and "samesite=strict" in entete, entete


def test_technicien_ne_peut_pas_administrer():
    client = client_connecte("marc.t")
    assert client.post("/api/modele/entrainer", json={}).status_code == 403
    assert client.get("/api/utilisateurs").status_code == 403
    assert client.get("/api/audit").status_code == 403


def test_direction_ne_peut_pas_cloturer():
    client = client_connecte("dir")
    reponse = client.post("/api/alertes/Z1-ELV-01/cloturer",
                          json={"constat": "x", "justifiee": True})
    assert reponse.status_code == 403


def test_auteur_impose_par_le_serveur():
    client = client_connecte("marc.t")
    reponse = client.post("/api/alertes/Z1-ELV-01/acquitter", json={"par": "Quelqu'un d'autre"})
    assert reponse.status_code == 200
    derniere = serveur.AUDIT.lire(1)[0]
    assert derniere["action"] == "acquitter" and derniere["utilisateur"] == "marc.t", derniere


def test_mauvaise_phrase_puis_blocage():
    client = TestClient(serveur.app)
    for _ in range(5):
        r = client.post("/api/session", json={"identifiant": "dir", "phrase": "mauvaise phrase x"})
        assert r.status_code == 401
    r = client.post("/api/session", json={"identifiant": "dir", "phrase": PHRASE})
    assert r.status_code == 429 and "Retry-After" in r.headers, r.status_code
    serveur.LIMITEUR.echecs.clear()


def test_origine_etrangere_refusee():
    client = client_connecte("marc.t")
    reponse = client.post("/api/alertes/Z1-ELV-01/acquitter", json={},
                          headers={"Origin": "https://pirate.example"})
    assert reponse.status_code == 403


def test_en_tetes_de_securite():
    reponse = TestClient(serveur.app).get("/api/sante")
    assert reponse.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in reponse.headers["content-security-policy"]
    assert reponse.headers["cache-control"] == "no-store"


def test_route_modifiante_inconnue_refusee():
    client = client_connecte("admin")
    assert client.post("/api/inexistant", json={}).status_code == 403


def test_gestion_des_comptes_par_l_administrateur():
    client = client_connecte("admin")
    confirmer(client, serveur, "admin", PHRASE)
    reponse = client.post("/api/utilisateurs", json={
        "identifiant": "lea.b", "nom": "Léa B.", "role": "technicien",
        "phrase": "trop court"})
    assert reponse.status_code == 400, "phrase refusée"
    reponse = client.post("/api/utilisateurs", json={
        "identifiant": "lea.b", "nom": "Léa B.", "role": "technicien", "phrase": PHRASE})
    assert reponse.status_code == 200, reponse.text
    lea = client_connecte("lea.b")
    assert client.patch("/api/utilisateurs/lea.b", json={"actif": False}).status_code == 200
    assert lea.get("/api/alertes").status_code == 401, "session fermée à la désactivation"


def test_journal_d_audit_intact_et_consultable():
    client = client_connecte("admin")
    bilan = client.get("/api/audit/verification").json()
    assert bilan["intact"] and bilan["entrees"] > 0, bilan
    entrees = client.get("/api/audit?nombre=5").json()
    assert entrees and all("phrase" not in str(e) for e in entrees), "aucun secret au journal"


def test_deconnexion():
    client = client_connecte("marc.t")
    assert client.delete("/api/session").status_code == 200
    assert client.get("/api/alertes").status_code == 401


def _preparer_securite():
    if not serveur.COMPTES.lire("awa.n"):
        serveur.COMPTES.creer("awa.n", "Awa N.", "securite", PHRASE)
    return client_connecte("awa.n")


def test_mise_en_sommeil_et_levee():
    client = _preparer_securite()
    reponse = client.post("/api/equipements/Z1-ELV-01/sommeil",
                          json={"motif": "Attente du roulement", "duree_min": 60})
    assert reponse.status_code == 200, reponse.text
    actives = client.get("/api/suspensions").json()["actives"]
    assert any(s["type"] == "sommeil" and "Z1-ELV-01" in s["equipements"] for s in actives)
    assert client.delete("/api/equipements/Z1-ELV-01/sommeil").status_code == 200
    actives = client.get("/api/suspensions").json()["actives"]
    assert not any("Z1-ELV-01" in s["equipements"] for s in actives)


def test_technicien_ne_peut_pas_mettre_en_sommeil():
    client = client_connecte("marc.t")
    reponse = client.post("/api/equipements/Z1-ELV-01/sommeil",
                          json={"motif": "Je veux du calme", "duree_min": 60})
    assert reponse.status_code == 403


def test_permis_de_feu():
    client = _preparer_securite()
    reponse = client.post("/api/permis-feu", json={
        "equipements": ["Z2-CHE-01"], "motif": "Soudure", "responsable": "Paul",
        "duree_min": 120})
    assert reponse.status_code == 200, reponse.text
    reference = reponse.json()["reference"]
    actives = client.get("/api/suspensions").json()["actives"]
    assert any(s["id"] == reference for s in actives)
    assert client.delete(f"/api/permis-feu/{reference}").status_code == 200
    inconnu = client.post("/api/permis-feu", json={
        "equipements": ["XX-INCONNU"], "motif": "Soudure", "duree_min": 60})
    assert inconnu.status_code == 404


def test_maintenance_operante():
    client = _preparer_securite()
    assert client.post("/api/equipements/Z1-ELV-01/maintenance").status_code == 200
    actives = client.get("/api/suspensions").json()["actives"]
    assert any(s["type"] == "maintenance" for s in actives)
    client.post("/api/equipements/Z1-ELV-01/maintenance?en_maintenance=false")
    actives = client.get("/api/suspensions").json()["actives"]
    assert not any(s["type"] == "maintenance" for s in actives)


def test_rapport_de_performance():
    client = _preparer_securite()
    bilan = client.get("/api/rapports/performance?jours=7").json()
    clefs = {i["clef"] for i in bilan["indicateurs"]}
    assert {"par_heure", "part_inondation", "oscillantes", "repartition"} <= clefs



def test_contours_des_cameras():
    camera = serveur.SITE.camera("Z1-ELV-01")
    voisins = [e for e in serveur.SITE.liste() if serveur.SITE.camera(e) == camera]
    contour = {"equipement": voisins[0], "points": [[10, 10], [100, 10], [100, 90]]}
    technicien = client_connecte("marc.t")
    assert technicien.put(f"/api/cameras/{camera}/contours",
                          json={"contours": [contour]}).status_code == 403
    admin = client_connecte("admin")
    hors_image = {**contour, "points": [[10, 10], [900, 10], [100, 90]]}
    assert admin.put(f"/api/cameras/{camera}/contours",
                     json={"contours": [hors_image]}).status_code == 400
    etranger = {**contour, "equipement": "XX-INCONNU"}
    assert admin.put(f"/api/cameras/{camera}/contours",
                     json={"contours": [etranger]}).status_code == 400
    reponse = admin.put(f"/api/cameras/{camera}/contours", json={"contours": [contour]})
    assert reponse.status_code == 200, reponse.text
    assert admin.get(f"/api/cameras/{camera}/contours").json()["contours"] == [contour]
    fiche = next(c for c in admin.get("/api/cameras").json() if c["id"] == camera)
    assert fiche["contours"] == 1
    assert any(e["action"] == "enregistrer_contours" for e in serveur.AUDIT.lire(10))


def test_bibliotheque_des_causes_detaillee():
    bibliotheque = client_connecte("admin").get("/api/causes").json()
    part, plancher = bibliotheque["par_famille"]["CHD"]["surchauffe_bruleur"]
    assert 0 < part < 1 and plancher > 0
    assert "derive_froid" in bibliotheque["froid"]


if __name__ == "__main__":
    if not PRET:
        print(f"  IGNORÉ : bibliothèque manquante ({MOTIF})")
        sys.exit(0)
    _preparer()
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
