"""Discussion avec l'IA (10B) : file d'attente, relais du LLM local, outils, garde-fous.

Le LLM est simulé : on éprouve le relais et le serveur, pas le modèle.
Nécessite fastapi et httpx (TestClient) pour la partie serveur.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

TEMPORAIRE = tempfile.mkdtemp(prefix="sasi-discussions-")
os.environ.update(SASI_COOKIE_SECURE="0", SASI_COMPTES=TEMPORAIRE,
                  SASI_AUDIT=str(Path(TEMPORAIRE) / "audit.jsonl"),
                  SASI_DISCUSSIONS=str(Path(TEMPORAIRE) / "discussions"),
                  SASI_PREUVES=TEMPORAIRE, SASI_RETOURS=str(Path(TEMPORAIRE) / "retours"),
                  SASI_RELAIS_JETON="jeton-de-test-relais-0123456789")
os.environ.pop("SASI_BASE", None)
os.environ.pop("SASI_MQTT", None)

from api.discussions import Discussions  # noqa: E402
from ia.site import Site  # noqa: E402
from outils import relais_llm  # noqa: E402

SITE = Site.charger("brasserie")
PHRASE = "quatre mots dans le vent"
JETON = {"Authorization": "Bearer jeton-de-test-relais-0123456789"}


# ---------------------------------------------------------------- registre
def test_file_d_attente_et_proprietaire():
    with tempfile.TemporaryDirectory() as dossier:
        registre = Discussions(SITE, dossier)
        discussion = registre.creer("marc", {"equipement": "Z1-ELV-01"})
        registre.poser(discussion["id"], "marc", "Pourquoi l'élévateur chauffe-t-il ?")
        try:
            registre.lire(discussion["id"], "awa")
            assert False, "discussion d'autrui"
        except KeyError:
            pass
        try:
            registre.poser(discussion["id"], "marc", "Encore ?")
            assert False, "une seule réponse en cours"
        except ValueError:
            pass
        travail = registre.prendre()
        assert travail["historique"][-1]["texte"].startswith("Pourquoi")
        assert registre.prendre() is None, "déjà pris"
        registre.rendre(travail["message"], "Réponse [1].", [{"n": 1, "titre": "Fiche"}])
        lue = registre.lire(discussion["id"], "marc")
        assert lue["messages"][-1]["statut"] == "terminee"
        assert lue["titre"].startswith("Pourquoi")


def test_reponse_abandonnee_passe_en_echec():
    instant = [1000.0]
    with tempfile.TemporaryDirectory() as dossier:
        registre = Discussions(SITE, dossier, horloge=lambda: instant[0])
        discussion = registre.creer("marc")
        registre.poser(discussion["id"], "marc", "Question")
        registre.prendre()
        instant[0] += 301
        assert registre.lire(discussion["id"], "marc")["messages"][-1]["statut"] == "echec"


def test_interruption_respectee():
    with tempfile.TemporaryDirectory() as dossier:
        registre = Discussions(SITE, dossier)
        discussion = registre.creer("marc")
        registre.poser(discussion["id"], "marc", "Question")
        travail = registre.prendre()
        registre.interrompre(discussion["id"], "marc")
        assert registre.rendre(travail["message"], "trop tard")["statut"] == "interrompue"


# ---------------------------------------------------------------- relais (LLM simulé)
def test_chiffres_inventes_reperes():
    preuves = json.dumps({"derniere_c": 68.0, "attendue": 50.0, "pente": 0.12})
    assert relais_llm.chiffres_non_retrouves("68,0 °C pour 50,0 °C attendus [1].", preuves) == []
    assert relais_llm.chiffres_non_retrouves("Il fait 91,5 °C [1].", preuves) == ["91,5"]


def test_relais_appelle_les_outils_puis_repond():
    appels = []

    def faux_llm(messages, outils, sur_texte=None):
        if not any(m["role"] == "tool" for m in messages):
            return {"choices": [{"message": {"content": "", "tool_calls": [
                {"id": "a1", "function": {"name": "fiche_equipement",
                                          "arguments": '{"equipement": "Z1-ELV-01"}'}}]}}]}
        return {"choices": [{"message": {"content": "<think>…</think>Plage normale 40 à 70 °C [1]."}}]}

    def faux_serveur(chemin, corps=None, delai=40):
        appels.append((chemin, corps))
        return {"plage_normale_c": [40, 70], "sources": [{"titre": "Fiche Z1-ELV-01"}]}

    ancien = relais_llm.llm, relais_llm.serveur
    relais_llm.llm, relais_llm.serveur = faux_llm, faux_serveur
    try:
        texte, sources, douteux = relais_llm.traiter(
            {"site": {"nom": "Brasserie"}, "contexte": {},
             "historique": [{"role": "utilisateur", "texte": "Quelle est la plage ?"}]}, [])
    finally:
        relais_llm.llm, relais_llm.serveur = ancien
    assert texte == "Plage normale 40 à 70 °C [1]." and douteux == []
    assert sources[0]["n"] == 1 and appels[0][1]["nom"] == "fiche_equipement"


# ---------------------------------------------------------------- serveur
def test_parcours_complet_par_le_serveur():
    try:
        from fastapi.testclient import TestClient
        from api import serveur
        from aide_session import connecter
    except ImportError:
        print("  (fastapi absent : partie serveur ignorée)")
        return
    serveur.ATTENTE_RELAIS_S = 1
    serveur.COMPTES.creer("tech", "Tech", "technicien", PHRASE)
    serveur.COMPTES.creer("awa", "Awa", "securite", PHRASE)
    tech, awa = TestClient(serveur.app), TestClient(serveur.app)
    assert connecter(tech, serveur, "tech", PHRASE).status_code == 200
    assert connecter(awa, serveur, "awa", PHRASE).status_code == 200
    relais = TestClient(serveur.app)

    assert relais.get("/api/relais/travail").status_code == 401
    assert relais.get("/api/relais/travail",
                      headers={"Authorization": "Bearer faux"}).status_code == 401
    assert not tech.get("/api/discussions/etat").json()["en_ligne"]
    assert relais.get("/api/relais/travail", headers=JETON).status_code == 204
    assert tech.get("/api/discussions/etat").json()["en_ligne"], "le relais a été vu"

    discussion = tech.post("/api/discussions", json={"equipement": "Z1-ELV-01"}).json()
    tech.post(f"/api/discussions/{discussion['id']}/messages",
              json={"texte": "Quelle est la plage normale de l'élévateur ?"})
    assert awa.get(f"/api/discussions/{discussion['id']}").status_code == 404

    travail = relais.get("/api/relais/travail", headers=JETON).json()
    assert travail["contexte"] == {"equipement": "Z1-ELV-01"}
    fiche = relais.post("/api/relais/outil", headers=JETON,
                        json={"nom": "fiche_equipement", "arguments": {"equipement": "Z1-ELV-01"}}
                        ).json()
    assert fiche["plage_normale_c"] == list(SITE.plage("Z1-ELV-01"))
    assert relais.post("/api/relais/outil", headers=JETON,
                       json={"nom": "cloturer_alerte", "arguments": {}}).json()["erreur"]
    relais.post("/api/relais/reponse", headers=JETON, json={
        "message": travail["message"], "texte": "Réponse [1].",
        "sources": [{"n": 1, "titre": "Fiche"}]})
    reponse = tech.get(f"/api/discussions/{discussion['id']}").json()["messages"][-1]
    assert reponse["statut"] == "terminee" and reponse["sources"][0]["n"] == 1
    assert tech.post(f"/api/discussions/{discussion['id']}/messages/{reponse['id']}/avis",
                     json={"avis": "inexacte"}).status_code == 400, "motif exigé"
    assert tech.post(f"/api/discussions/{discussion['id']}/messages/{reponse['id']}/avis",
                     json={"avis": "utile"}).status_code == 200


def test_flux_recompose_texte_et_outils():
    vus = []
    morceaux = ['data: {"choices":[{"delta":{"content":"68,0 "}}]}',
                'data: {"choices":[{"delta":{"content":"°C [1]."}}]}', 'data: [DONE]']
    message = relais_llm.lire_flux(morceaux, vus.append)["choices"][0]["message"]
    assert message["content"] == "68,0 °C [1]." and vus == ["68,0 ", "68,0 °C [1]."]
    outils = ['data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"a","function":'
              '{"name":"fiche_","arguments":"{\\"equipement\\": "}}]}}]}',
              'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":'
              '{"name":"equipement","arguments":"\\"Z1-ELV-01\\"}"}}]}}]}']
    appel = relais_llm.lire_flux(outils, vus.append)["choices"][0]["message"]["tool_calls"][0]
    assert appel["function"] == {"name": "fiche_equipement",
                                 "arguments": '{"equipement": "Z1-ELV-01"}'}


def test_reponse_partielle_puis_flux_jusqu_a_la_fin():
    try:
        from fastapi.testclient import TestClient
        from api import serveur
        from aide_session import connecter
    except ImportError:
        return
    if not serveur.COMPTES.lire("flux.tech"):
        serveur.COMPTES.creer("flux.tech", "Flux", "technicien", PHRASE)
    tech, relais = TestClient(serveur.app), TestClient(serveur.app)
    assert connecter(tech, serveur, "flux.tech", PHRASE).status_code == 200
    discussion = tech.post("/api/discussions", json={}).json()
    tech.post(f"/api/discussions/{discussion['id']}/messages", json={"texte": "État ?"})
    travail = relais.get("/api/relais/travail", headers=JETON).json()
    relais.post("/api/relais/morceau", headers=JETON,
                json={"message": travail["message"], "texte": "Aucune alerte", "etape": None})
    lue = tech.get(f"/api/discussions/{discussion['id']}").json()["messages"][-1]
    assert lue["statut"] == "en_cours" and lue["texte"] == "Aucune alerte"
    relais.post("/api/relais/reponse", headers=JETON, json={
        "message": travail["message"], "texte": "Aucune alerte en cours [1].",
        "sources": [{"n": 1, "titre": "État du site"}]})
    with tech.stream("GET", f"/api/discussions/{discussion['id']}/flux") as flux:
        corps = "".join(flux.iter_text())
    assert "event: fin" in corps and "Aucune alerte en cours [1]." in corps
    assert travail["message"] not in serveur.PARTIELS, "partiel oublié à la fin"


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
