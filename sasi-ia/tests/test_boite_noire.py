"""Boîte noire : chaque décision de l'IA enregistrée, racontée, scellée.

Le service d'IA tourne sur le vrai modèle de la brasserie ; la partie serveur
nécessite fastapi et httpx (ignorée sinon).
"""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

TEMPORAIRE = tempfile.mkdtemp(prefix="sasi-boite-noire-")
os.environ["SASI_PREUVES"] = TEMPORAIRE
os.environ["SASI_COMPTES"] = TEMPORAIRE
os.environ["SASI_AUDIT"] = str(Path(TEMPORAIRE) / "audit.jsonl")
os.environ["SASI_RETOURS"] = str(Path(TEMPORAIRE) / "retours")
os.environ["SASI_COOKIE_SECURE"] = "0"
os.environ.pop("SASI_BASE", None)
os.environ.pop("SASI_MQTT", None)

from ia import boite_noire  # noqa: E402
from ia.site import Site  # noqa: E402

SITE = Site.charger("brasserie")
PHRASE = "quatre mots dans le vent"
TRACES = []


def jouer_surchauffe():
    """Chaudière en marche, puis surchauffe : renvoie le service et ses traces."""
    from ia.modeles_en_service import charger, charger_seuils
    from ia.service import ServiceIA
    modeles, calibrages = charger(SITE)
    service = ServiceIA(SITE, modeles, calibrages, seuils=charger_seuils(SITE), archiver=True,
                        publier=lambda sujet, message: TRACES.append((sujet, message)))
    equipement, debut = "Z2-CHE-01", 1767600000
    service.majorer_contexte({"horodatage": "2026-01-05T08:00:00Z", "equipements": [
        {"equipement": equipement, "etat": "marche", "charge_pct": 80}],
        "ambiance": [{"zone": 2, "t_ambiante": 29}]})
    modele = modeles[SITE.famille(equipement)]
    for k in range(6 * 200):
        secondes = debut + k * 10
        attendue = float(modele.predire(service._entrees(equipement, secondes)))
        surplus = 0 if k < 6 * 150 else min((k - 6 * 150) / 120, 1) * 70
        service.traiter({"equipement": equipement, "secondes": secondes, "horodatage": None,
                         "t_max": attendue + surplus})
    return service


SERVICE = None


def service():
    global SERVICE
    if SERVICE is None:
        SERVICE = jouer_surchauffe()
    return SERVICE


# ---------------------------------------------------------------- unités
def test_memoire_bornee():
    memoire = boite_noire.Memoire(taille=3)
    for k in range(5):
        memoire.noter("EQ", {"secondes": k, "t_mesuree": 1.0, "t_attendue": 1.0, "score": 0.0,
                             "niveau": "normal"})
    assert [p["secondes"] for p in memoire.liste("EQ")] == [2, 3, 4]


def test_archive_et_falsification_decelee():
    with tempfile.TemporaryDirectory() as dossier:
        archive = boite_noire.Archive(SITE, dossier)
        trace = archive.ajouter({"moteur": "temperature", "equipement": "Z1-ELV-01",
                                 "secondes": 100.0, "niveau": "inspection",
                                 "niveau_precedent": "normal", "recit": ["Écart +12 °C."]})
        assert archive.lire(trace["id"])["integre"]
        texte = archive.chemin.read_text(encoding="utf-8").replace("+12 °C", "+2 °C")
        archive.chemin.write_text(texte, encoding="utf-8")
        assert not archive.lire(trace["id"])["integre"], "modification décelée"


# ---------------------------------------------------------------- service d'IA
def test_une_trace_par_changement_de_niveau():
    traces = service().archive.liste(20)
    assert len(traces) >= 2, traces
    assert all(t["niveau"] != t["niveau_precedent"] for t in traces)
    publiees = [json.loads(m) for s, m in TRACES if s.endswith("/interne/traces")]
    assert {p["id"] for p in publiees} == {t["id"] for t in traces}


def test_le_calcul_de_la_trace_est_exact():
    """Valeur de départ + influences = température attendue : la trace dit vrai."""
    trace = service().archive.lire(service().archive.liste(20)[-1]["id"])
    section = next(s for s in trace["calcul"] if s["titre"].startswith("Influence"))
    valeurs = {libelle: valeur for libelle, valeur, _ in section["lignes"]}
    depart = valeurs.pop("Valeur de départ du modèle")
    attendue = valeurs.pop("Température attendue (somme)")
    assert abs(depart + sum(valeurs.values()) - attendue) < 0.05, (depart, attendue)
    assert len(trace["points"]) == boite_noire.POINTS_AVANT
    assert any("Décision : normal →" in phrase for phrase in trace["recit"])


def test_recit_en_francais():
    trace = service().archive.lire(service().archive.liste(20)[0]["id"])
    texte = " ".join(trace["recit"])
    assert "régime établi" in texte or "régime transitoire" in texte
    assert "chaudière" in texte and "°C" in texte


# ---------------------------------------------------------------- serveur
def test_scelle_et_droits():
    try:
        from fastapi.testclient import TestClient
        from api import serveur
        from aide_session import activer, connecter
    except ImportError:
        print("  (fastapi absent : partie serveur ignorée)")
        return
    trace = service().archive.liste(1)[0]
    complete = service().archive.lire(trace["id"])
    serveur.sceller_trace(json.dumps({c: complete[c] for c in (
        "id", "moteur", "equipement", "secondes", "niveau", "niveau_precedent", "empreinte")}))
    serveur.COMPTES.creer("tech", "Tech", "technicien", PHRASE)
    serveur.COMPTES.creer("dir", "Dir", "direction", PHRASE)
    serveur.COMPTES.creer("chef", "Chef", "superadmin", PHRASE, console=True)
    activer(serveur, "chef")

    def client(identifiant):
        c = TestClient(serveur.app)
        assert connecter(c, serveur, identifiant, PHRASE).status_code == 200
        return c

    technicien = client("tech")
    liste = technicien.get("/api/boite-noire").json()
    assert liste and liste[0]["id"] == trace["id"]
    lue = technicien.get(f"/api/boite-noire/{trace['id']}").json()
    assert lue["integre"] and lue["scelle"]["conforme"], lue.get("scelle")
    assert serveur.AUDIT.lire(1)[0]["action"] == "consulter_boite_noire"
    assert client("dir").get("/api/boite-noire").status_code == 403
    assert client("chef").get("/api/boite-noire").status_code == 403, "administre, n'exploite pas"
    assert technicien.get("/api/boite-noire/inconnue").status_code == 404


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
