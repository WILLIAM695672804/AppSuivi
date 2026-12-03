"""Tests de l'assistant de diagnostic (I-07). N'utilise que Python : le mode
génératif est éprouvé avec un client simulé, aucun appel ne sort."""

import os
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ia import assistant, causes
from ia.site import Site

SITE = Site.charger("brasserie")
ALERTES = [{"id": "A-0003", "equipement": "Z1-ELV-01", "etat": "cloturee",
            "niveau": "inspection", "raison": "Le moteur chauffe.", "justifiee": True,
            "cause_constatee": "friction_roulement", "par": "Marc T.",
            "compte_rendu": "Roulement côté poulie grippé, remplacé et graissé."}]
BONS = [{"id": "BI-0001", "statut": "termine", "alerte": "A-0003", "equipement": "Z1-ELV-01",
         "consigne": "", "travaux": "Remplacement du roulement 6205", "pieces": "6205-2RS",
         "cree_par": "Awa N."}]


def documents():
    return assistant.corpus(SITE, ALERTES, BONS, [], causes.BIBLIOTHEQUE)


def test_corpus_sans_nom_de_personne():
    textes = " ".join(d["texte"] for d in documents())
    assert "Marc" not in textes and "Awa" not in textes
    assert any(d["id"] == "fiche:Z1-ELV-01" for d in documents())


def test_recherche_trouve_le_compte_rendu():
    sources = assistant.rechercher("Qu'a-t-on fait sur le roulement de l'élévateur ?",
                                   documents(), "Z1-ELV-01")
    ids = [s["id"] for s in sources]
    assert {"alerte:A-0003", "bon:BI-0001"} <= set(ids[:3]), ids


def test_sans_source_le_dit():
    reponse = assistant.repondre("zzz xyzzy", documents(), generatif=False)
    assert reponse["sources"] == [] and "aucune source" in reponse["reponse"].lower()


def test_extractif_cite_ses_sources_sans_reseau():
    reponse = assistant.repondre("roulement élévateur", documents(), "Z1-ELV-01",
                                 generatif=False)
    assert reponse["mode"] == "extractif" and reponse["sources"]
    assert reponse["citees"], "toute réponse cite au moins une source"


def test_generatif_desactive_par_defaut():
    os.environ.pop("SASI_ASSISTANT_GENERATIF", None)
    assert assistant.generatif_autorise() is False


class ClientSimule:
    def __init__(self, stop="end_turn"):
        self.requetes, self.stop = [], stop
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.creer))

    def creer(self, **requete):
        self.requetes.append(requete)
        citation = SimpleNamespace(document_title="Alerte A-0003")
        return SimpleNamespace(stop_reason=self.stop, content=[
            SimpleNamespace(type="text", text="Le roulement a été remplacé.",
                            citations=[citation])])


def test_generatif_avec_citations_natives():
    if "anthropic" not in sys.modules:
        sys.modules["anthropic"] = SimpleNamespace(Anthropic=lambda: None)
    client = ClientSimule()
    reponse = assistant.repondre("roulement élévateur", documents(), "Z1-ELV-01",
                                 client=client, generatif=True)
    assert reponse["mode"] == "generatif" and reponse["citees"] == ["Alerte A-0003"]
    requete = client.requetes[0]
    assert requete["model"] == "claude-opus-5-5" and requete["fallbacks"] == "default"
    documents_envoyes = [c for c in requete["messages"][0]["content"] if c["type"] == "document"]
    assert documents_envoyes and all(d["citations"] == {"enabled": True}
                                     for d in documents_envoyes)


def test_refus_du_modele_retombe_sur_les_extraits():
    if "anthropic" not in sys.modules:
        sys.modules["anthropic"] = SimpleNamespace(Anthropic=lambda: None)
    reponse = assistant.repondre("roulement élévateur", documents(), "Z1-ELV-01",
                                 client=ClientSimule(stop="refusal"), generatif=True)
    assert reponse["mode"] == "extractif" and reponse["sources"]


def test_question_de_la_visite_par_le_nom_de_l_equipement():
    """« la chaudière », sans code ni équipement choisi : bon et compte rendu
    doivent sortir (ils ne citaient que Z2-CHE-01 avant le correctif)."""
    alertes = [{"id": "A-0010", "equipement": "Z2-CHE-01", "etat": "cloturee",
                "niveau": "urgence", "raison": "Écart de 40 °C.", "justifiee": True,
                "compte_rendu": "Régulation du brûleur bloquée, thermostat remplacé."}]
    bons = [{"id": "BI-0004", "statut": "termine", "alerte": "A-0010",
             "equipement": "Z2-CHE-01", "consigne": "", "travaux": "Thermostat changé",
             "pieces": ""}]
    docs = assistant.corpus(SITE, alertes, bons, [], causes.BIBLIOTHEQUE)
    assert "chaudière" in SITE.nom_equipement("Z2-CHE-01")
    sources = assistant.rechercher(
        "Qu'a-t-on fait la dernière fois que la chaudière a chauffé ?", docs)
    ids = [s["id"] for s in sources[:4]]
    assert "alerte:A-0010" in ids and "bon:BI-0004" in ids, ids


def test_racinisation():
    assert assistant.normaliser("chauffé")[0] == assistant.normaliser("chauffer")[0]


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
