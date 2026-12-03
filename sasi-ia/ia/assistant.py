"""Assistant de diagnostic, borné aux documents du site et citant ses sources (I-07).

« Qu'a-t-on fait la dernière fois que ce moteur a chauffé ? » La réponse est
dans les comptes rendus, les bons d'intervention et les fiches : l'assistant
va la chercher et cite d'où elle vient. Il ne répond jamais de mémoire.

Deux modes :

  - extractif (par défaut, sans réseau) : les extraits les plus pertinents,
    classés, chacun avec sa source. Rien ne quitte le serveur ;
  - génératif (sur demande explicite) : les mêmes extraits sont confiés au
    modèle Claude, qui rédige une réponse en citant ses documents grâce aux
    citations natives de l'API. Activé seulement si SASI_ASSISTANT_GENERATIF=1
    ET si des identifiants Anthropic sont disponibles : envoyer des extraits
    hors du Cameroun suppose l'accord du responsable de traitement (loi
    n° 2024/017). Les noms des personnes ne sont jamais envoyés.

Recherche : BM25 sur des mots sans accents ni mots vides, en Python pur.
"""

import math
import os
import re
import unicodedata
from collections import Counter

MODELE = "claude-opus-5-5"
NOMBRE_SOURCES = 6
MOTS_VIDES = set("""
a au aux avec ce ces cet cette d dans de des du elle en est et il ils je l la le les
leur lui ma mais me mes mon ne nous on ou par pas pour qu que qui sa se ses son sur
ta te tes ton tu un une vos votre vous y a-t-il quoi quel quelle quels quelles comment
fait faire ete etait sont avez avons dernier derniere fois
""".split())


# Racinisation légère : « chauffé », « chauffe », « chauffer » et « chauffes »
# deviennent un même mot. Assez pour la recherche, sans dictionnaire.
SUFFIXES = ("ements", "ement", "ations", "ation", "ees", "ee", "es", "er", "ez", "e", "s")


def raciner(mot):
    for suffixe in SUFFIXES:
        if mot.endswith(suffixe) and len(mot) - len(suffixe) >= 4:
            return mot[:-len(suffixe)]
    return mot


def normaliser(texte):
    texte = unicodedata.normalize("NFD", (texte or "").lower())
    texte = "".join(c for c in texte if unicodedata.category(c) != "Mn")
    return [raciner(m) for m in re.findall(r"[a-z0-9]+", texte)
            if m not in MOTS_VIDES and len(m) > 1]


# ---------------------------------------------------------------- corpus
def _nom(site, equipement):
    try:
        return site.nom_equipement(equipement)
    except (KeyError, AttributeError):
        return equipement


def corpus(site, alertes=(), interventions=(), retours=(), bibliotheque=None):
    """Documents du site : [{id, titre, equipement, texte}]. Aucun nom de personne."""
    documents = []
    for identifiant in site.liste():
        fiche = site.fiche(identifiant)
        basse, haute = site.plage(identifiant)
        inspection, urgence = site.seuils_fixes(identifiant)
        morceaux = [f"{fiche['nom']} ({identifiant}), zone {fiche['zone']}, famille "
                    f"{fiche['famille']}. Plage normale {basse} à {haute} °C ; seuil "
                    f"d'inspection {inspection} °C, d'urgence {urgence} °C."]
        for champ in ("action", "remarque", "surface"):
            if fiche.get(champ):
                morceaux.append(f"{champ.capitalize()} : {fiche[champ]}.")
        documents.append({"id": f"fiche:{identifiant}", "titre": f"Fiche {identifiant}",
                          "equipement": identifiant, "texte": " ".join(morceaux),
                          # nom principal seulement (« chaudier », « resistanc ») : les
                          # compléments comme « de chauffe » se confondent avec les verbes
                          "mots_nom": normaliser(fiche["nom"])[:1]})
    for a in alertes:
        if a.get("etat") != "cloturee":
            continue
        # le nom de l'équipement, et pas seulement son code : on demande « la
        # chaudière », jamais « Z2-CHE-01 »
        texte = (f"Alerte {a['id']} sur {_nom(site, a['equipement'])} ({a['equipement']}), "
                 f"niveau {a.get('niveau')}. "
                 f"Raison : {a.get('raison') or '—'}. Cause probable proposée : "
                 f"{a.get('cause') or '—'}. Alerte justifiée : "
                 f"{'oui' if a.get('justifiee') else 'non'}. Cause constatée : "
                 f"{a.get('cause_constatee') or '—'}. Compte rendu : "
                 f"{a.get('compte_rendu') or '—'}.")
        documents.append({"id": f"alerte:{a['id']}", "titre": f"Alerte {a['id']}",
                          "equipement": a["equipement"], "texte": texte})
    for b in interventions:
        texte = (f"Bon {b['id']} ({b['statut']}) pour l'alerte {b.get('alerte')} sur "
                 f"{_nom(site, b['equipement'])} ({b['equipement']}). Consigne : {b.get('consigne') or '—'}. Travaux : "
                 f"{b.get('travaux') or '—'}. Pièces : {b.get('pieces') or '—'}.")
        documents.append({"id": f"bon:{b['id']}", "titre": f"Bon {b['id']}",
                          "equipement": b["equipement"], "texte": texte})
    for r in retours:
        documents.append({"id": f"retour:{r['id']}", "titre": f"Retour {r['id']}",
                          "equipement": r["equipement"],
                          "texte": f"Retour du terrain ({r['genre']}) sur "
                                   f"{_nom(site, r['equipement'])} ({r['equipement']}) : "
                                   f"{r.get('motif') or '—'}."})
    for type_panne, entree in (bibliotheque or {}).items():
        documents.append({"id": f"signature:{type_panne}", "titre": entree["libelle"].split(" :")[0],
                          "equipement": None,
                          "texte": f"{entree['libelle']}. Action : {entree['action']}"})
    return documents


# ---------------------------------------------------------------- recherche
def rechercher(question, documents, equipement=None, nombre=NOMBRE_SOURCES, k1=1.5, b=0.75):
    """Les documents les plus pertinents, par BM25 ; ceux de l'équipement visé d'abord."""
    termes = normaliser(question)
    if not termes or not documents:
        return []
    # Équipement nommé dans la question (« la chaudière ») : ses documents passent
    # devant, comme s'il avait été choisi dans la liste.
    cites = {equipement} if equipement else {
        d["equipement"] for d in documents
        if d.get("mots_nom") and set(d["mots_nom"]) & set(termes)}
    jetons = [normaliser(d["texte"] + " " + d["titre"]) for d in documents]
    longueur_moyenne = sum(len(j) for j in jetons) / len(jetons)
    frequences = Counter(t for j in jetons for t in set(j))
    resultats = []
    for document, mots in zip(documents, jetons):
        comptes = Counter(mots)
        score = 0.0
        for terme in termes:
            if terme not in comptes:
                continue
            idf = math.log(1 + (len(documents) - frequences[terme] + 0.5)
                           / (frequences[terme] + 0.5))
            tf = comptes[terme]
            score += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * len(mots) / longueur_moyenne))
        if document.get("equipement") in cites:
            score = score * 1.5 + 1.0
        if score > 0:
            resultats.append((score, document))
    resultats.sort(key=lambda r: -r[0])
    return [dict(d, score=round(s, 3)) for s, d in resultats[:nombre]]


def extrait(texte, longueur=280):
    return texte if len(texte) <= longueur else texte[:longueur - 1].rsplit(" ", 1)[0] + "…"


# ---------------------------------------------------------------- réponse
def generatif_autorise():
    if os.environ.get("SASI_ASSISTANT_GENERATIF") != "1":
        return False
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


CONSIGNE = (
    "Tu assistes l'équipe de maintenance d'un site industriel surveillé par caméras "
    "thermiques. Réponds en français, en trois à six phrases, uniquement à partir des "
    "documents fournis, et cite-les. Si les documents ne permettent pas de répondre, "
    "dis-le simplement et propose ce qu'il faudrait vérifier sur place. N'invente ni "
    "valeur, ni intervention, ni cause.")


def _generer(question, sources, client=None):
    """Réponse rédigée par Claude, avec les citations natives de l'API."""
    import anthropic
    client = client or anthropic.Anthropic()
    contenu = [{"type": "document",
                "source": {"type": "text", "media_type": "text/plain", "data": s["texte"]},
                "title": s["titre"], "citations": {"enabled": True}} for s in sources]
    contenu.append({"type": "text", "text": question})
    reponse = client.beta.messages.create(
        model=MODELE, max_tokens=4000, system=CONSIGNE,
        output_config={"effort": "medium"},
        # repli côté serveur si le modèle décline la demande
        betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        messages=[{"role": "user", "content": contenu}])
    if reponse.stop_reason == "refusal":
        return None, []
    morceaux, citees = [], []
    for bloc in reponse.content:
        if bloc.type != "text":
            continue
        morceaux.append(bloc.text)
        for citation in getattr(bloc, "citations", None) or []:
            titre = getattr(citation, "document_title", None)
            if titre and titre not in citees:
                citees.append(titre)
    return "".join(morceaux).strip(), citees


def repondre(question, documents, equipement=None, client=None, generatif=None):
    """Renvoie {mode, reponse, sources:[{id, titre, extrait}], citees}."""
    question = (question or "").strip()[:500]
    sources = rechercher(question, documents, equipement)
    publiques = [{"id": s["id"], "titre": s["titre"], "extrait": extrait(s["texte"])}
                 for s in sources]
    if not sources:
        return {"mode": "extractif", "sources": [], "citees": [],
                "reponse": "Aucun document du site ne répond à cette question : aucune "
                           "source n'a été trouvée. Précisez l'équipement ou le symptôme."}
    generatif = generatif_autorise() if generatif is None else generatif
    if generatif:
        try:
            texte, citees = _generer(question, sources, client)
            if texte:
                return {"mode": "generatif", "reponse": texte, "sources": publiques,
                        "citees": citees}
        except Exception as souci:         # réseau, quota : on retombe sur les extraits
            print(f"Assistant génératif indisponible : {type(souci).__name__}", flush=True)
    lignes = [f"{len(sources)} document(s) du site se rapportent à la question ; le plus "
              f"pertinent : {sources[0]['titre']}."]
    return {"mode": "extractif", "reponse": " ".join(lignes), "sources": publiques,
            "citees": [s["titre"] for s in sources]}
