"""Relais entre le LLM local (poste du site) et le serveur SASI en ligne.

    SASI_SERVEUR=https://smartpredict.the7ing.site SASI_RELAIS_JETON=… \\
        ./venv/bin/python outils/relais_llm.py

Le LLM (llama.cpp, Qwen3.5-4B) tourne sur ce poste, à l'adresse LLM_URL. Le
relais ne fait que des connexions SORTANTES vers le serveur : le poste n'a pas
à être joignable depuis Internet, ni à ouvrir de port.

Pour chaque question en attente :
  1. il la reçoit du serveur, avec l'historique de la discussion ;
  2. il la confie au LLM avec les outils du serveur (lecture seule) ; quand le
     LLM appelle un outil, le serveur l'exécute et renvoie le résultat ;
  3. il contrôle que chaque nombre de la réponse figure dans ces résultats
     (garde-fou contre les chiffres inventés), puis la renvoie avec ses sources.

Réglages par l'environnement (ou llm/relais.env, lu par llm/lancer_llm.bash) :
    SASI_SERVEUR       adresse du serveur SASI            (défaut http://127.0.0.1:8000)
    SASI_RELAIS_JETON  jeton partagé avec le serveur       (obligatoire)
    LLM_URL            API du LLM local                   (défaut http://127.0.0.1:8090)
    LLM_MODELE         nom affiché du modèle              (défaut Qwen3.5-4B)

Bibliothèque standard seulement.
"""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

SERVEUR = os.environ.get("SASI_SERVEUR", "http://127.0.0.1:8000").rstrip("/")
JETON = os.environ.get("SASI_RELAIS_JETON", "")
LLM_URL = os.environ.get("LLM_URL", "http://127.0.0.1:8090").rstrip("/")
MODELE = os.environ.get("LLM_MODELE", "Qwen3.5-4B")
TOURS_MAX = 6
RESULTAT_MAX = 6000
JE_NE_TROUVE_PAS = "Je ne trouve pas cette information dans les données du site."

CONSIGNES = """Tu es l'IA SASI du site « {site} », un système de surveillance thermique et de \
prévention des incendies. Tu réponds en français soutenu, brièvement et précisément, à des \
techniciens, responsables sécurité et à la direction.

Règles impératives :
1. N'affirme aucun fait ni aucun chiffre qui ne vienne d'un outil. Appelle les outils \
nécessaires AVANT de répondre ; plusieurs si besoin.
2. Après chaque fait chiffré, cite sa source par son numéro entre crochets, par exemple [2]. \
Les numéros sont donnés dans les résultats des outils (champ « n »).
3. Si l'information n'est pas dans les résultats, réponds exactement : « {absent} »
4. Tu informes seulement : tu ne prends en charge, ne clôtures, ne suspends et ne commandes \
rien. Si on te le demande, indique que cela se fait dans l'application.
5. Si la question est sans rapport avec le site, ses équipements, ses alertes ou la sécurité \
incendie, dis poliment que tu ne traites que ce site.
6. Ne nomme jamais de personne. Écris les nombres décimaux avec une virgule.
8. Pour un équipement, passe à l'outil le nom ou le code EXACTEMENT tel que l'utilisateur \
l'a écrit. Si un outil répond « Introuvable » ou propose plusieurs équipements, NE réponds \
JAMAIS sur un autre équipement : réessaie avec le code donné dans la liste, ou demande à \
l'utilisateur de préciser.
9. Ne cite que des numéros de source réellement donnés par les outils.
10. La gravité est celle que donne le champ « niveau » des outils (calculé par la \
surveillance) : ne qualifie jamais toi-même un écart de grave ou d'urgent. Une température \
inférieure à l'attendu (machine à l'arrêt ou en démarrage) n'est pas un échauffement.
7. Termine, quand c'est utile, par « À vérifier d'abord : » suivi de l'action conseillée \
par les données."""


# ---------------------------------------------------------------- liaisons
def _requete(url, corps=None, entetes=None, delai=40):
    donnees = json.dumps(corps).encode("utf-8") if corps is not None else None
    requete = urllib.request.Request(url, data=donnees, method="POST" if donnees else "GET",
                                     headers={"Content-Type": "application/json",
                                              **(entetes or {})})
    with urllib.request.urlopen(requete, timeout=delai) as reponse:
        if reponse.status == 204:
            return None
        return json.loads(reponse.read().decode("utf-8"))


def serveur(chemin, corps=None, delai=40):
    return _requete(f"{SERVEUR}{chemin}", corps, delai=delai, entetes={
        "Authorization": f"Bearer {JETON}", "X-Sasi-Modele": MODELE})


def llm(messages, outils, sur_texte=None):
    """Un tour du LLM. Avec « sur_texte », la réponse arrive en flux, token par
    token (stream) : sur_texte(texte_cumulé) est appelé à chaque morceau, et les
    appels d'outils sont recomposés à partir de leurs fragments."""
    corps = {"model": MODELE, "messages": messages, "temperature": 0.2, "max_tokens": 900,
             "tools": [{"type": "function", "function": o} for o in outils],
             "tool_choice": "auto",
             # Qwen3.5 « réfléchit » à voix haute par défaut : inutile et lent ici
             "chat_template_kwargs": {"enable_thinking": False}}
    if sur_texte is None:
        return _requete(f"{LLM_URL}/v1/chat/completions", corps, delai=300)
    requete = urllib.request.Request(f"{LLM_URL}/v1/chat/completions",
                                     data=json.dumps({**corps, "stream": True}).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(requete, timeout=300) as reponse:
        return lire_flux((ligne.decode("utf-8", errors="replace") for ligne in reponse), sur_texte)


def lire_flux(lignes, sur_texte):
    """Recompose un message à partir d'un flux SSE compatible OpenAI (llama.cpp)."""
    texte, appels = "", {}
    for ligne in lignes:
        ligne = ligne.strip()
        if not ligne.startswith("data:"):
            continue
        donnees = ligne[5:].strip()
        if donnees == "[DONE]":
            break
        try:
            delta = json.loads(donnees)["choices"][0].get("delta") or {}
        except (ValueError, KeyError, IndexError):
            continue
        if delta.get("content"):
            texte += delta["content"]
            visible = re.sub(r"<think>.*?(</think>|$)", "", texte, flags=re.S).lstrip()
            sur_texte(visible)
        for fragment in delta.get("tool_calls") or []:
            appel = appels.setdefault(fragment.get("index", 0),
                                      {"id": "", "type": "function",
                                       "function": {"name": "", "arguments": ""}})
            appel["id"] = fragment.get("id") or appel["id"]
            fonction = fragment.get("function") or {}
            appel["function"]["name"] += fonction.get("name") or ""
            appel["function"]["arguments"] += fonction.get("arguments") or ""
    message = {"role": "assistant", "content": texte}
    if appels:
        message["tool_calls"] = [appels[i] for i in sorted(appels)]
    return {"choices": [{"message": message}]}


LIBELLES_OUTILS = {
    "etat_du_site": "Consultation de l'état du site…",
    "fiche_equipement": "Consultation de la fiche de l'équipement…",
    "mesures_recentes": "Lecture des mesures récentes…",
    "fiche_alerte": "Lecture de la fiche d'alerte…",
    "historique": "Recherche dans l'historique des alertes et des bons…",
    "decisions_de_l_ia": "Lecture de la boîte noire…",
    "rechercher_documents": "Recherche dans les documents du site…",
}


class Rapporteur:
    """Envoie au serveur le texte en cours et l'étape, quatre fois par seconde au plus :
    assez pour un affichage mot à mot, sans noyer le serveur de requêtes."""

    PERIODE_S = 0.25

    def __init__(self, message_id):
        self.message_id = message_id
        self.dernier_envoi = 0.0
        self.texte = ""
        self.etape = None

    def _envoyer(self):
        try:
            serveur("/api/relais/morceau", {"message": self.message_id, "texte": self.texte,
                                            "etape": self.etape}, delai=10)
        except (urllib.error.URLError, OSError, ValueError):
            pass                            # le texte complet partira à la fin de toute façon
        self.dernier_envoi = time.monotonic()

    def texte_partiel(self, texte):
        self.texte = texte
        if time.monotonic() - self.dernier_envoi >= self.PERIODE_S:
            self._envoyer()

    def etape_en_cours(self, etape):
        self.etape, self.texte = etape, ""
        self._envoyer()


# ---------------------------------------------------------------- contrôle des chiffres
# Les renvois « [1] » sont retirés de la réponse avant contrôle ; les listes JSON
# des preuves (« [40, 70] ») doivent, elles, être lues.
_NOMBRE = re.compile(r"(?<![\w.,])[-+]?\d+(?:[,.]\d+)?(?![\w])")


def _normaliser(nombre):
    texte = nombre.replace(",", ".").lstrip("+")
    try:
        valeur = float(texte)
    except ValueError:
        return set()
    return {f"{valeur:g}", f"{valeur:.1f}", f"{valeur:.2f}", f"{round(valeur)}"}


def chiffres_non_retrouves(texte, preuves):
    """Les nombres de la réponse absents de tous les résultats d'outils."""
    connus = set()
    for nombre in _NOMBRE.findall(preuves):
        connus |= _normaliser(nombre)
    absents = []
    for nombre in _NOMBRE.findall(re.sub(r"\[\d+\]", "", texte)):
        if len(nombre.strip("+-").replace(",", "").replace(".", "")) < 2:
            continue                       # « 1 », « 3 » : rangs et petits nombres
        if not (_normaliser(nombre) & connus):
            absents.append(nombre)
    return sorted(set(absents))


def renvois_valides(texte, nombre_sources):
    """Retire les renvois « [n] » sans source correspondante : un renvoi inventé
    ferait croire à une preuve qui n'existe pas."""
    faux = sorted({int(n) for n in re.findall(r"\[(\d+)\]", texte) if not 1 <= int(n) <= nombre_sources})
    if not faux:
        return texte
    texte = re.sub(r"\s?\[(\d+)\]", lambda m: m.group(0) if 1 <= int(m.group(1)) <= nombre_sources
                   else "", texte)
    return texte + ("\n\nAttention : renvoi(s) sans source retiré(s) : "
                    + ", ".join(f"[{n}]" for n in faux) + ".")


# ---------------------------------------------------------------- une question
def traiter(travail, outils, rapport=None):
    site = travail.get("site", {}).get("nom", "SASI")
    messages = [{"role": "system", "content": CONSIGNES.format(site=site, absent=JE_NE_TROUVE_PAS)}]
    for message in travail["historique"]:
        messages.append({"role": "user" if message["role"] == "utilisateur" else "assistant",
                         "content": message["texte"]})
    # Le contexte va dans la question, pas dans les consignes : celles-ci restent
    # identiques d'une question à l'autre, et le LLM les garde en mémoire.
    contexte = travail.get("contexte") or {}
    if contexte and messages[-1]["role"] == "user":
        messages[-1]["content"] = ("(Contexte fixé par l'utilisateur : "
                                   + json.dumps(contexte, ensure_ascii=False) + ")\n"
                                   + messages[-1]["content"])

    sources, preuves = [], []
    for _ in range(TOURS_MAX):
        if rapport is not None:
            choix = llm(messages, outils, sur_texte=rapport.texte_partiel)["choices"][0]["message"]
        else:
            choix = llm(messages, outils)["choices"][0]["message"]
        appels = choix.get("tool_calls") or []
        if not appels:
            texte = re.sub(r"<think>.*?</think>", "", choix.get("content") or "", flags=re.S).strip()
            texte = renvois_valides(texte, len(sources))
            return texte, sources, chiffres_non_retrouves(texte, "\n".join(preuves))
        messages.append({"role": "assistant", "content": choix.get("content") or "",
                         "tool_calls": appels})
        for appel in appels:
            fonction = appel.get("function", {})
            try:
                arguments = json.loads(fonction.get("arguments") or "{}")
            except ValueError:
                arguments = {}
            if rapport is not None:
                rapport.etape_en_cours(LIBELLES_OUTILS.get(fonction.get("name"),
                                                           "Consultation des données du site…"))
            resultat = serveur("/api/relais/outil", {"nom": fonction.get("name"),
                                                     "arguments": arguments})
            print(f"  outil {fonction.get('name')}({json.dumps(arguments, ensure_ascii=False)})"
                  + (f" → {resultat.get('erreur')}" if isinstance(resultat, dict)
                     and resultat.get("erreur") else ""), flush=True)
            for source in resultat.pop("sources", []) if isinstance(resultat, dict) else []:
                deja = next((s for s in sources if s["titre"] == source.get("titre")), None)
                if deja is None:
                    deja = {**source, "n": len(sources) + 1}
                    sources.append(deja)
                resultat.setdefault("sources_numerotees", []).append(
                    {"n": deja["n"], "titre": deja["titre"]})
            contenu = json.dumps(resultat, ensure_ascii=False)[:RESULTAT_MAX]
            preuves.append(contenu)
            messages.append({"role": "tool", "tool_call_id": appel.get("id", ""),
                             "content": contenu})
    return ("Je n'ai pas pu conclure en un nombre raisonnable d'étapes. "
            "Reformulez la question, ou utilisez la recherche documentaire."), sources, []


def prechauffer(outils, site):
    """Fait lire une fois au LLM les consignes et la description des outils : il les
    garde en mémoire (cache du préfixe), et la première vraie question n'attend
    plus les vingt-cinq secondes de cette lecture."""
    debut = time.time()
    try:
        corps = {"model": MODELE, "max_tokens": 1, "temperature": 0,
                 "messages": [{"role": "system", "content": CONSIGNES.format(
                     site=site, absent=JE_NE_TROUVE_PAS)},
                     {"role": "user", "content": "Bonjour"}],
                 "tools": [{"type": "function", "function": o} for o in outils],
                 "chat_template_kwargs": {"enable_thinking": False}}
        _requete(f"{LLM_URL}/v1/chat/completions", corps, delai=300)
        print(f"LLM préchauffé en {time.time() - debut:.0f} s.", flush=True)
    except (urllib.error.URLError, OSError, ValueError) as souci:
        print(f"Préchauffage impossible ({souci}) : la première réponse sera lente.", flush=True)


# ---------------------------------------------------------------- scénarios du banc d'essai
CONSIGNES_SCENARIO = """Tu rédiges un scénario de panne pour le banc d'essai de SASI, sur le site {site}.
Le jumeau numérique jouera ce scénario ; SASI devra détecter la panne, et son analyse sera
comparée à ta solution de référence.

Règles :
1. Choisis uniquement des équipements de la liste, et pour chacun une panne de ses
   « pannes_possibles ». N'invente aucun équipement.
2. Une à trois pannes. « debut_min » et « duree_min » comptent depuis le début du scénario.
3. La gravité (legere, moyenne, severe) remplace l'intensité : le banc calcule lui-même
   la chaleur ajoutée. N'écris aucune température.
4. La cause de référence explique le mécanisme physique, en une ou deux phrases. Les
   actions sont concrètes et ordonnées. Les fausses pistes décrivent ce qui pourrait
   tromper un technicien (démarrage, ambiance, équipement voisin).
5. Rédige en français, sans détour.

Équipements (id, nom, zone, plage normale en °C, pannes possibles) :
{equipements}

Types de panne : {types}"""


def schema_scenario(travail):
    """Schéma JSON imposé au LLM : il ne peut nommer qu'un équipement et un type existants."""
    ids = [e["id"] for e in travail["equipements"]]
    texte = {"type": "string"}
    return {
        "type": "object", "additionalProperties": False,
        "required": ["titre", "resume", "duree_min", "pannes", "solution"],
        "properties": {
            "titre": texte, "resume": texte,
            "duree_min": {"type": "integer", "minimum": 60, "maximum": 600},
            "pannes": {"type": "array", "minItems": 1, "maxItems": 3, "items": {
                "type": "object", "additionalProperties": False,
                "required": ["equipement", "type", "debut_min", "duree_min", "gravite",
                             "description"],
                "properties": {
                    "equipement": {"type": "string", "enum": ids},
                    "type": {"type": "string", "enum": sorted(travail["types"])},
                    "debut_min": {"type": "integer", "minimum": 10, "maximum": 540},
                    "duree_min": {"type": "integer", "minimum": 10, "maximum": 480},
                    "gravite": {"type": "string", "enum": travail["gravites"]},
                    "description": texte}}},
            "solution": {"type": "object", "additionalProperties": False,
                         "required": ["cause", "actions", "fausses_pistes"],
                         "properties": {
                             "cause": texte,
                             "actions": {"type": "array", "minItems": 1, "maxItems": 6,
                                         "items": texte},
                             "fausses_pistes": {"type": "array", "maxItems": 4,
                                                "items": texte}}}},
    }


def rediger_scenario(travail):
    """Un scénario rédigé d'un seul tour, en JSON contraint par le schéma (grammaire de
    llama.cpp). Le banc le contrôle ensuite et en calcule la physique."""
    equipements = "\n".join(
        f"- {e['id']} | {e['nom']} | zone {e['zone']} | {e['plage'][0]}–{e['plage'][1]} °C | "
        f"{', '.join(e['pannes_possibles'])}" for e in travail["equipements"])
    types = "; ".join(f"{k} = {v}" for k, v in travail["types"].items())
    consigne = travail.get("consigne") or ("Invente un scénario réaliste et instructif, "
                                           "sur l'équipement de ton choix.")
    corps = {"model": MODELE, "temperature": 0.6, "max_tokens": 1400,
             "messages": [{"role": "system", "content": CONSIGNES_SCENARIO.format(
                 site=travail["site"]["nom"], equipements=equipements, types=types)},
                 {"role": "user", "content": consigne}],
             "response_format": {"type": "json_schema", "json_schema": {
                 "name": "scenario", "schema": schema_scenario(travail)}},
             "chat_template_kwargs": {"enable_thinking": False}}
    reponse = _requete(f"{LLM_URL}/v1/chat/completions", corps, delai=300)
    texte = reponse["choices"][0]["message"].get("content") or ""
    texte = re.sub(r"<think>.*?</think>", "", texte, flags=re.S).strip()
    return json.loads(texte)


def traiter_scenario(travail):
    debut = time.time()
    try:
        corps = {"id": travail["id"], "intention": rediger_scenario(travail)}
    except (urllib.error.URLError, OSError, KeyError, ValueError) as souci:
        corps = {"id": travail["id"], "erreur": f"rédaction impossible ({type(souci).__name__})"}
    try:
        retour = serveur("/api/relais/scenario", corps)
        print(f"{travail['id']} : scénario {retour.get('statut')} en {time.time() - debut:.0f} s"
              + (f" — {'; '.join(retour.get('erreurs') or [])}" if retour.get("erreurs") else ""),
              flush=True)
    except (urllib.error.URLError, OSError, ValueError) as souci:
        print(f"Scénario non transmis : {souci}", flush=True)


def boucle():
    if not JETON:
        sys.exit("SASI_RELAIS_JETON manquant : il doit être identique à celui du serveur.")
    attente = 2
    while True:                         # le serveur peut démarrer après le relais
        try:
            outils = serveur("/api/relais/outils")
            break
        except (urllib.error.URLError, OSError, ValueError) as souci:
            print(f"Serveur injoignable au démarrage ({souci}) : nouvel essai dans {attente} s",
                  flush=True)
            time.sleep(attente)
            attente = min(attente * 2, 60)
    try:
        nom_site = serveur("/api/relais/site")["nom"]
    except (urllib.error.URLError, OSError, ValueError, KeyError):
        nom_site = "SASI"
    prechauffer(outils, nom_site)
    print(f"Relais prêt : {SERVEUR} ↔ {LLM_URL} ({MODELE}), {len(outils)} outils.", flush=True)
    attente = 2
    while True:
        try:
            travail = serveur("/api/relais/travail", delai=40)
            attente = 2
        except (urllib.error.URLError, OSError, ValueError) as souci:
            print(f"Serveur injoignable ({souci}) : nouvel essai dans {attente} s", flush=True)
            time.sleep(attente)
            attente = min(attente * 2, 60)
            continue
        if not travail:
            continue
        if travail.get("type") == "scenario":
            traiter_scenario(travail)
            continue
        debut = time.time()
        try:
            rapport = Rapporteur(travail["message"])
            rapport.etape_en_cours("Lecture de la question…")
            texte, sources, douteux = traiter(travail, outils, rapport)
            if douteux:
                texte += ("\n\nAttention : ces nombres ne figurent pas dans les données "
                          f"consultées : {', '.join(douteux)}. Vérifiez-les.")
            statut = "terminee"
        except (urllib.error.URLError, OSError, KeyError, ValueError) as souci:
            texte, sources, statut = (f"L'IA du site n'a pas pu répondre ({type(souci).__name__}). "
                                      "Utilisez la recherche documentaire."), [], "echec"
        try:
            serveur("/api/relais/reponse", {"message": travail["message"], "texte": texte,
                                            "sources": sources, "statut": statut,
                                            "modele": MODELE})
        except (urllib.error.URLError, OSError) as souci:
            print(f"Réponse non transmise : {souci}", flush=True)
        print(f"{travail['message']} : {statut} en {time.time() - debut:.0f} s, "
              f"{len(sources)} source(s)", flush=True)


if __name__ == "__main__":
    boucle()
