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


def llm(messages, outils):
    corps = {"model": MODELE, "messages": messages, "temperature": 0.2, "max_tokens": 900,
             "tools": [{"type": "function", "function": o} for o in outils],
             "tool_choice": "auto",
             # Qwen3.5 « réfléchit » à voix haute par défaut : inutile et lent ici
             "chat_template_kwargs": {"enable_thinking": False}}
    return _requete(f"{LLM_URL}/v1/chat/completions", corps, delai=300)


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
def traiter(travail, outils):
    site = travail.get("site", {}).get("nom", "SASI")
    messages = [{"role": "system", "content": CONSIGNES.format(site=site, absent=JE_NE_TROUVE_PAS)}]
    contexte = travail.get("contexte") or {}
    if contexte:
        messages.append({"role": "system", "content": "Contexte fixé par l'utilisateur : "
                         + json.dumps(contexte, ensure_ascii=False)})
    for message in travail["historique"]:
        messages.append({"role": "user" if message["role"] == "utilisateur" else "assistant",
                         "content": message["texte"]})

    sources, preuves = [], []
    for _ in range(TOURS_MAX):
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


def boucle():
    if not JETON:
        sys.exit("SASI_RELAIS_JETON manquant : il doit être identique à celui du serveur.")
    outils = serveur("/api/relais/outils")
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
        debut = time.time()
        try:
            texte, sources, douteux = traiter(travail, outils)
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
