"""Banc d'essai : jouer un scénario du jumeau depuis l'application, sans Blender.

Le moteur des scénarios (`jumeau_blender/scenarios.py`) ne dépend pas de
Blender : il calcule les mesures à partir de la physique du simulateur. Le
serveur peut donc jouer lui-même un scénario, en ligne, sur son propre serveur
de messages, puis confronter ce que SASI a signalé à la solution de référence.
Blender ne sert plus qu'à voir la maquette s'animer, sur un poste.

Le parcours :
  1. choisir un scénario du catalogue, en modifier les paramètres, ou en faire
     rédiger un par l'IA du site (LLM local, via le relais) ;
  2. regarder l'aperçu : la courbe que le jumeau publiera, minute par minute,
     et l'instant où les seuils fixes seraient franchis. Le déroulement est
     déterministe (graine) : l'aperçu est exactement ce qui sera envoyé ;
  3. lancer : mise en route de trois heures publiée d'une traite, puis le
     scénario au facteur d'accélération choisi ;
  4. lire le bilan : niveau atteint, délai de détection, cause proposée par
     SASI face à la cause de référence, fausses alertes.

Garde-fous :
  - un seul essai à la fois ;
  - refus si des mesures arrivent déjà sur le site (vraies caméras, jumeau en
    direct ou Blender) : l'essai ne doit jamais se mêler à une exploitation ;
  - pendant l'essai, le service des alertes retient les SMS et WhatsApp : il
    les écrit au journal des messages au lieu de les envoyer (alertes/service.py) ;
  - SASI_BANC_ESSAI=0 désactive le banc (site en exploitation réelle).
"""

import json
import os
import queue
import random
import re
import threading
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from integration import contrat
from jumeau_blender import scenarios
from outils.scenarios import REPERTOIRE, FROID, repertoire_de

RACINE = Path(__file__).resolve().parents[1]
DOSSIER = Path(os.environ.get("SASI_BANC", RACINE / "journaux" / "banc"))

IDENTIFIANT = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
FACTEUR_MIN, FACTEUR_MAX = 1, 240
DUREE_MIN, DUREE_MAX = 30, 600              # minutes simulées
VERIFICATION_S = 3.0                         # écoute préalable : le site est-il silencieux ?
ECOUTE_FINALE_S = 20.0                       # SASI a encore la parole après la fin
PAS_MISE_EN_ROUTE = 20                       # instantanés publiés d'une traite, puis une pause
GENERATION_DELAI_S = 300

# Unité de l'intensité, selon la signature (outils/simulateur.py, supplement_panne)
UNITES = {
    "derive_lente": "°C par heure",
    "montee_brutale": "°C par minute",
    "point_chaud_phase": "°C, atteints en 6 h",
    "chauffe_a_vide": "°C par minute, sans refroidissement",
    "defaut_refroidissement": "°C de plus, d'emblée",
    "derive_froid": "°C par heure",
    "colmatage_filtre": "°C × heures^1,6",
    "surchauffe_bruleur": "°C, atteints en 20 min",
    "rupture_calorifuge": "°C, d'un coup",
    "friction_roulement": "°C × heures^2,2",
}
LIBELLES = {
    "derive_lente": "dérive lente", "montee_brutale": "montée brutale",
    "point_chaud_phase": "point chaud sur une phase", "chauffe_a_vide": "chauffe à vide",
    "defaut_refroidissement": "défaut de refroidissement", "derive_froid": "perte de froid",
    "colmatage_filtre": "colmatage du filtre", "surchauffe_bruleur": "surchauffe du brûleur",
    "rupture_calorifuge": "rupture du calorifuge", "friction_roulement": "friction de roulement",
}
GRAVITES = {"legere": 0.7, "moyenne": 1.0, "severe": 1.5}
ORIGINES = {"reference": "scénario de référence", "personnalise": "variante personnalisée",
            "ia": "rédigé par l'IA du site"}


def actif():
    return os.environ.get("SASI_BANC_ESSAI", "1").strip().lower() not in ("0", "non", "false")


def _maintenant():
    return time.time()


def _sans_accents(texte):
    return "".join(c for c in unicodedata.normalize("NFKD", texte)
                   if not unicodedata.combining(c))


def _slug(texte, longueur=32):
    mots = re.sub(r"[^A-Za-z0-9]+", "-", _sans_accents(texte)).strip("-")
    return mots[:longueur].strip("-") or "scenario"


# ---------------------------------------------------------------- catalogue
def _dossier_scenarios():
    return DOSSIER / "scenarios"


def _dossier_resultats():
    return DOSSIER / "resultats"


def _fichiers():
    """(chemin, origine) : les scénarios de référence, puis ceux du banc."""
    for chemin in scenarios.chemins():
        yield chemin, "reference"
    if _dossier_scenarios().is_dir():
        for chemin in sorted(_dossier_scenarios().glob("*.json")):
            yield chemin, None


def _charger(chemin, origine):
    fiche = json.loads(chemin.read_text(encoding="utf-8"))
    fiche["origine"] = origine or fiche.get("origine") or "personnalise"
    fiche["_fichier"] = chemin
    return fiche


def _public(fiche):
    return {k: v for k, v in fiche.items() if not k.startswith("_")}


def resume(fiche, site):
    return {
        "id": fiche["id"], "titre": fiche["titre"], "resume": fiche["resume"],
        "origine": fiche.get("origine", "personnalise"),
        "origine_libelle": ORIGINES.get(fiche.get("origine"), "variante personnalisée"),
        "duree_min": fiche["duree_min"], "facteur": fiche["facteur"],
        "duree_reelle_min": round(fiche["duree_min"] / fiche["facteur"], 1),
        "pannes": [{"equipement": p["equipement"], "nom": site.nom_equipement(p["equipement"]),
                    "type": p["type"], "libelle": LIBELLES.get(p["type"], p["type"])}
                   for p in fiche["pannes"]],
        "niveau_attendu": fiche["solution"]["niveau_attendu"],
        "cree_par": fiche.get("cree_par"), "cree_le": fiche.get("cree_le"),
    }


def catalogue(site):
    """Scénarios jouables sur ce site : ceux qui passent le contrôle."""
    liste = []
    for chemin, origine in _fichiers():
        try:
            fiche = _charger(chemin, origine)
        except (OSError, ValueError):
            continue
        erreurs, _ = scenarios.controler(fiche, site)
        if not erreurs:
            liste.append(resume(fiche, site))
    return liste


def lire(identifiant, site):
    if not IDENTIFIANT.match(identifiant or ""):
        raise KeyError(identifiant)
    for chemin, origine in _fichiers():
        if chemin.stem == identifiant:
            fiche = _charger(chemin, origine)
            return _public(fiche)
    raise KeyError(identifiant)


def familles_de_pannes(site):
    """Pour l'éditeur et pour le LLM : signatures plausibles de chaque équipement."""
    sortie = {}
    for ident in site.liste():
        e = site.equipements[ident]
        inspection, urgence = site.seuils_fixes(ident)
        sortie[ident] = {
            "nom": site.nom_equipement(ident), "zone": e["zone"], "famille": e["famille"],
            "plage": [e["plage_basse"], e["plage_haute"]],
            "seuils": {"inspection": inspection, "urgence": urgence},
            "pannes_possibles": [t[0] for t in repertoire_de(e)],
        }
    return sortie


# ---------------------------------------------------------------- contrôle et aperçu
def nettoyer(fiche):
    """Garde les seuls champs d'un scénario, aux bons types : une fiche venue de
    l'interface ou du LLM n'introduit rien d'autre dans le banc."""
    pannes = []
    for rang, p in enumerate(fiche.get("pannes") or []):
        pannes.append({
            "id_panne": str(p.get("id_panne") or f"P-{rang + 1:02d}")[:40],
            "equipement": str(p.get("equipement", ""))[:40],
            "type": str(p.get("type", ""))[:40],
            "debut_min": float(p.get("debut_min", 0)),
            "duree_min": float(p.get("duree_min", 0)),
            "intensite": float(p.get("intensite", 0)),
            "description": str(p.get("description", ""))[:400],
        })
    solution = fiche.get("solution") or {}
    return {
        "id": str(fiche.get("id", ""))[:64],
        "titre": str(fiche.get("titre", ""))[:160],
        "resume": str(fiche.get("resume", ""))[:800],
        "zone": fiche.get("zone"),
        "debut": str(fiche.get("debut") or "2026-09-21T05:30:00Z"),
        "duree_min": float(fiche.get("duree_min", 0)),
        "facteur": int(fiche.get("facteur") or 60),
        "graine": int(fiche.get("graine") or 1),
        "pannes": pannes,
        "animations": [a for a in (fiche.get("animations") or []) if isinstance(a, dict)][:20],
        "solution": {
            "niveau_attendu": str(solution.get("niveau_attendu", "surveillance")),
            "detection_max_min": solution.get("detection_max_min"),
            "cause": str(solution.get("cause", ""))[:600],
            "actions": [str(a)[:300] for a in (solution.get("actions") or [])][:10],
            "fausses_pistes": [str(a)[:300] for a in (solution.get("fausses_pistes") or [])][:10],
        },
        "origine": fiche.get("origine", "personnalise"),
        **{k: fiche[k] for k in ("cree_par", "cree_le", "consigne", "derive_de") if k in fiche},
    }


def controler(fiche, site):
    erreurs, avertissements = scenarios.controler(fiche, site)
    if not erreurs:
        if not IDENTIFIANT.match(fiche["id"]):
            erreurs.append("identifiant : lettres, chiffres, tirets, 64 caractères au plus")
        if not DUREE_MIN <= fiche["duree_min"] <= DUREE_MAX:
            erreurs.append(f"durée simulée entre {DUREE_MIN} et {DUREE_MAX} min")
        if not FACTEUR_MIN <= fiche["facteur"] <= FACTEUR_MAX:
            erreurs.append(f"facteur d'accélération entre {FACTEUR_MIN} et {FACTEUR_MAX}")
        if len(fiche["pannes"]) > 4:
            erreurs.append("quatre pannes au plus")
    return erreurs, avertissements


def _suivis(fiche, site):
    """Équipements dont l'aperçu montre la courbe : ceux en panne, sinon ceux de la zone."""
    vises = list(dict.fromkeys(p["equipement"] for p in fiche["pannes"]))
    if vises:
        return vises
    zone = fiche.get("zone")
    return [e for e in site.liste() if zone is None or site.zone(e) == zone][:4]


def apercu(fiche, site):
    """Déroule le scénario hors ligne : la courbe exacte qui sera publiée, à la
    minute, et le franchissement des seuils fixes. Ni MQTT ni SASI."""
    erreurs, avertissements = controler(fiche, site)
    if erreurs:
        return {"erreurs": erreurs, "avertissements": avertissements}
    suivis = _suivis(fiche, site)
    deroulement = scenarios.Deroulement(fiche, site)
    courbes = {e: [] for e in suivis}
    releve = {e: {"t_max": -1e9, "inspection": None, "urgence": None} for e in site.liste()}
    pas = 0
    while not deroulement.fini:
        instant = deroulement.avancer()
        for ident, t in instant["temperatures"].items():
            r = releve[ident]
            r["t_max"] = max(r["t_max"], t)
            niveau = scenarios.niveau_par_seuils(site, ident, t)
            for seuil in ("inspection", "urgence"):
                if r[seuil] is None and scenarios._rang(niveau) >= scenarios._rang(seuil):
                    r[seuil] = round(instant["minute"], 1)
        if pas % 6 == 0:                                  # un point par minute simulée
            for e in suivis:
                courbes[e].append([round(instant["minute"], 1), instant["temperatures"][e]])
        pas += 1

    en_panne = {p["equipement"] for p in fiche["pannes"]}
    for ident, r in releve.items():
        if ident not in en_panne and r["inspection"] is not None:
            avertissements.append(
                f"{ident} franchit un seuil fixe sans panne ({r['t_max']:.1f} °C) : "
                "SASI y émettra sans doute une alerte, à ne pas compter comme une erreur du jumeau")
    pire = "normal"
    for ident in en_panne:
        r = releve[ident]
        n = "urgence" if r["urgence"] is not None else \
            "inspection" if r["inspection"] is not None else "normal"
        pire = max(pire, n, key=scenarios._rang)
    series = {}
    for e in suivis:
        inspection, urgence = site.seuils_fixes(e)
        fiche_e = site.equipements[e]
        series[e] = {"nom": site.nom_equipement(e), "points": courbes[e],
                     "plage": [fiche_e["plage_basse"], fiche_e["plage_haute"]],
                     "seuils": {"inspection": inspection, "urgence": urgence},
                     "t_max": round(releve[e]["t_max"], 1),
                     "franchissements": {"inspection": releve[e]["inspection"],
                                         "urgence": releve[e]["urgence"]}}
    return {"erreurs": [], "avertissements": avertissements, "series": series,
            "niveau_par_seuils": pire,
            "duree_reelle_s": round(fiche["duree_min"] * 60 / fiche["facteur"]),
            "debut": fiche["debut"]}


def completer_solution(fiche, site, apercu_calcule=None):
    """Niveau attendu et délai de détection tirés de la physique, pas d'une opinion :
    au plus tard, SASI doit voir la panne quand le seuil fixe la verrait."""
    calcul = apercu_calcule or apercu(fiche, site)
    if calcul.get("erreurs"):
        return calcul
    pire = calcul["niveau_par_seuils"]
    solution = fiche["solution"]
    if not fiche["pannes"]:
        solution["niveau_attendu"], solution["detection_max_min"] = "normal", None
        return calcul
    solution["niveau_attendu"] = pire if pire != "normal" else "surveillance"
    delais = []
    for p in fiche["pannes"]:
        franchi = calcul["series"].get(p["equipement"], {}).get("franchissements", {})
        if franchi.get("inspection") is not None:
            delais.append(max(franchi["inspection"] - p["debut_min"], 5))
        else:
            delais.append(p["duree_min"])
    solution["detection_max_min"] = round(max(delais))
    return calcul


def enregistrer(fiche, site, auteur):
    """Range une variante ou un scénario rédigé par l'IA dans le banc."""
    fiche = nettoyer(fiche)
    if fiche["origine"] == "reference":
        fiche["origine"] = "personnalise"
    references = {c.stem for c in scenarios.chemins()}
    base = _slug(fiche["id"] or fiche["titre"], 40)
    if base in references or not fiche["id"] or fiche["id"] in references:
        base = f"{base}-v"
    identifiant, rang = base, 1
    while (_dossier_scenarios() / f"{identifiant}.json").exists() or identifiant in references:
        rang += 1
        identifiant = f"{base}{rang}"
    fiche["id"] = identifiant
    fiche.setdefault("cree_par", auteur)
    fiche.setdefault("cree_le", round(_maintenant()))
    erreurs, avertissements = controler(fiche, site)
    if erreurs:
        return None, erreurs, avertissements
    _dossier_scenarios().mkdir(parents=True, exist_ok=True)
    (_dossier_scenarios() / f"{identifiant}.json").write_text(
        json.dumps(fiche, ensure_ascii=False, indent=2), encoding="utf-8")
    return fiche, [], avertissements


# ---------------------------------------------------------------- scénario rédigé par l'IA
def fiche_depuis_intention(intention, site, consigne="", auteur=None):
    """Le LLM décrit la panne en mots et en ordres de grandeur ; le banc en fait un
    scénario jouable. L'intensité vient du répertoire des pannes (gravité × plancher
    physique), jamais d'un nombre inventé : le LLM ignore l'échelle de chaque type.
    Renvoie (fiche, ajustements)."""
    ajustements = []
    pannes, fin_max = [], 0.0
    for rang, p in enumerate((intention.get("pannes") or [])[:3]):
        ident = p.get("equipement")
        if ident not in site.equipements:
            ajustements.append(f"équipement inconnu « {ident} » écarté")
            continue
        e = site.equipements[ident]
        possibles = {t[0]: t for t in repertoire_de(e)}
        type_panne = p.get("type")
        if type_panne not in possibles:
            remplacant = next(iter(possibles))
            ajustements.append(f"{ident} : « {type_panne} » n'existe pas pour cette famille, "
                               f"remplacé par « {remplacant} »")
            type_panne = remplacant
        _, part, plancher, h_min, h_max = possibles[type_panne]
        amplitude = max(e["plage_haute"] - e["plage_basse"], 5)
        gravite = p.get("gravite") if p.get("gravite") in GRAVITES else "moyenne"
        intensite = round(max(amplitude * part, plancher) * GRAVITES[gravite], 2)
        duree = float(p.get("duree_min") or h_min * 60)
        borne_basse, borne_haute = max(h_min * 60 * 0.5, 20), min(h_max * 60, 480)
        if not borne_basse <= duree <= borne_haute:
            nouvelle = min(max(duree, borne_basse), borne_haute)
            ajustements.append(f"{ident} : durée de panne ramenée de {duree:.0f} à "
                               f"{nouvelle:.0f} min (plage plausible pour ce type)")
            duree = nouvelle
        debut = max(float(p.get("debut_min") or 30), 10)
        pannes.append({"id_panne": f"P-{rang + 1:02d}", "equipement": ident, "type": type_panne,
                       "debut_min": round(debut), "duree_min": round(duree),
                       "intensite": intensite,
                       "description": str(p.get("description") or
                                          f"{LIBELLES.get(type_panne, type_panne)}, "
                                          f"gravité {gravite}")[:400]})
        fin_max = max(fin_max, debut + duree)
    duree_scenario = float(intention.get("duree_min") or 240)
    if duree_scenario < fin_max + 30:
        ajustements.append(f"durée du scénario portée à {fin_max + 30:.0f} min pour contenir "
                           "les pannes et leur suite")
        duree_scenario = fin_max + 30
    duree_scenario = min(max(round(duree_scenario), 60), DUREE_MAX)
    for p in pannes:                                   # rien ne déborde du scénario
        p["duree_min"] = min(p["duree_min"], duree_scenario - p["debut_min"])
    solution = intention.get("solution") or {}
    titre = str(intention.get("titre") or "Scénario rédigé par l'IA")[:160]
    fiche = {
        "id": f"IA-{_slug(titre, 40)}", "titre": titre,
        "resume": str(intention.get("resume") or "")[:800],
        "zone": site.zone(pannes[0]["equipement"]) if pannes else None,
        "debut": "2026-09-21T05:30:00Z", "duree_min": duree_scenario, "facteur": 60,
        "graine": random.randint(1, 10 ** 6), "pannes": pannes, "animations": [],
        "solution": {"niveau_attendu": "surveillance", "detection_max_min": None,
                     "cause": str(solution.get("cause") or "")[:600]
                     or "Cause non précisée par l'IA.",
                     "actions": [str(a)[:300] for a in (solution.get("actions") or [])][:8]
                     or ["Inspecter l'équipement."],
                     "fausses_pistes": [str(a)[:300] for a in
                                        (solution.get("fausses_pistes") or [])][:6]},
        "origine": "ia", "consigne": consigne[:600], "cree_par": auteur,
    }
    return fiche, ajustements


class Generations:
    """File des scénarios à faire rédiger par le LLM local, servie au relais."""

    def __init__(self):
        self.verrou = threading.Lock()
        self.demandes = {}
        self.numero = 0

    def demander(self, consigne, auteur):
        with self.verrou:
            self.numero += 1
            identifiant = f"G-{int(_maintenant())}-{self.numero}"
            self.demandes[identifiant] = {"id": identifiant, "consigne": consigne[:600],
                                          "auteur": auteur, "statut": "en_attente",
                                          "cree_le": _maintenant(), "fiche": None,
                                          "erreurs": [], "ajustements": []}
            for ancien in sorted(self.demandes)[:-50]:
                self.demandes.pop(ancien, None)
            return dict(self.demandes[identifiant])

    def lire(self, identifiant, auteur=None):
        with self.verrou:
            demande = self.demandes.get(identifiant)
            if demande is None or (auteur and demande["auteur"] != auteur):
                raise KeyError(identifiant)
            if demande["statut"] in ("en_attente", "en_cours") \
                    and _maintenant() - demande["cree_le"] > GENERATION_DELAI_S:
                demande.update(statut="erreur", erreurs=[
                    "le poste de l'IA n'a pas répondu à temps : est-il allumé et relié ?"])
            return dict(demande)

    def prendre(self):
        with self.verrou:
            for demande in self.demandes.values():
                if demande["statut"] == "en_attente" \
                        and _maintenant() - demande["cree_le"] <= GENERATION_DELAI_S:
                    demande["statut"] = "en_cours"
                    return dict(demande)
        return None

    def rendre(self, identifiant, site, intention=None, erreur=None):
        with self.verrou:
            demande = self.demandes.get(identifiant)
            if demande is None or demande["statut"] != "en_cours":
                raise KeyError(identifiant)
        if erreur or not isinstance(intention, dict):
            resultat = {"statut": "erreur", "erreurs": [erreur or "réponse illisible du LLM"]}
        else:
            try:
                fiche, ajustements = fiche_depuis_intention(intention, site, demande["consigne"],
                                                            demande["auteur"])
                fiche = nettoyer(fiche)
                calcul = completer_solution(fiche, site)
                fiche, erreurs, avertissements = (enregistrer(fiche, site, demande["auteur"])
                                                  if not calcul.get("erreurs")
                                                  else (None, calcul["erreurs"], []))
                resultat = ({"statut": "pret", "fiche": fiche, "ajustements": ajustements,
                             "avertissements": avertissements}
                            if fiche else {"statut": "erreur", "erreurs": erreurs})
            except (TypeError, ValueError, KeyError) as souci:
                resultat = {"statut": "erreur", "erreurs": [f"scénario inexploitable : {souci}"]}
        with self.verrou:
            demande.update(resultat)
            return dict(demande)


def travail_pour_le_relais(demande, site):
    """Ce que le relais transmet au LLM : la consigne et le site, en abrégé."""
    equipements = familles_de_pannes(site)
    return {"type": "scenario", "id": demande["id"], "consigne": demande["consigne"],
            "site": {"identifiant": site.identifiant, "nom": site.nom},
            "equipements": [{"id": i, "nom": e["nom"], "zone": e["zone"],
                             "plage": e["plage"], "pannes_possibles": e["pannes_possibles"]}
                            for i, e in equipements.items()],
            "types": {t: LIBELLES[t] for t in sorted({t[0] for liste in REPERTOIRE.values()
                                                      for t in liste} | {t[0] for t in FROID})},
            "gravites": list(GRAVITES)}


# ---------------------------------------------------------------- déroulement en direct
class Essai(threading.Thread):
    """Un scénario joué sur le serveur de messages du site, et la réponse de SASI."""

    def __init__(self, fiche, site, facteur, auteur, client_mqtt=None):
        super().__init__(daemon=True, name="sasi-banc")
        self.fiche = fiche
        self.site = site
        self.facteur = facteur
        self.auteur = auteur
        self.identifiant = f"E-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
        self.client = client_mqtt
        self.recus = queue.Queue()
        self.comparaison = scenarios.Comparaison(fiche)
        self.statut = "verification"
        self.minute = -scenarios.PRECHAUFFAGE_MIN
        self.erreur = None
        self.debut_reel = _maintenant()
        self.fin_reelle = None
        self.arret_demande = threading.Event()
        self.niveaux = {}                     # équipement → [[minute, niveau]]
        self.suivis = _suivis(fiche, site)
        self.courbes = {e: [] for e in self.suivis}
        self.etrangers = 0
        self.verrou = threading.RLock()       # l'état est lu pendant que le fil l'écrit

    # ----- liaison
    def _connecter(self):
        if self.client is not None:
            return
        import messagerie
        self.client = messagerie.client(f"sasi-banc-{os.getpid()}")
        site = self.site.identifiant

        def a_la_connexion(client, donnees, drapeaux, code, proprietes=None):
            for sujet in (f"sasi/{site}/alertes", f"sasi/{site}/niveaux",
                          f"sasi/{site}/jumeau/horloge", f"sasi/{site}/+/mesures"):
                client.subscribe(sujet, qos=1)

        self.client.on_connect = a_la_connexion
        self.client.on_message = lambda client, donnees, m: self.recus.put((m.topic, m.payload))
        messagerie.connecter(self.client)
        self.client.loop_start()

    def publier(self, sujet, charge):
        self.client.publish(sujet, json.dumps(charge, ensure_ascii=False), qos=1)

    def _lire_recus(self):
        while True:
            try:
                sujet, charge = self.recus.get_nowait()
            except queue.Empty:
                return
            with self.verrou:
                self._traiter(sujet, charge)

    def _traiter(self, sujet, charge):
        if True:
            try:
                fiche = json.loads(charge)
            except (ValueError, TypeError):
                return
            if sujet.endswith("/mesures"):
                if self.statut == "verification":
                    self.etrangers += 1
            elif sujet.endswith("/jumeau/horloge"):
                autre = fiche.get("scenario")
                if autre and autre != self.fiche["id"] and self.statut != "verification":
                    raise RuntimeError(f"un autre jumeau a lancé « {autre} » pendant l'essai")
            elif sujet.endswith("/alertes") and self.statut != "verification":
                self.comparaison.noter_alerte(fiche, max(self.minute, 0.0))
                self._dater_niveaux(fiche)
            elif sujet.endswith("/niveaux") and self.statut != "verification":
                niveaux = fiche.get("niveaux") or {}
                self.comparaison.noter_niveaux(niveaux, self.minute)
                for e in self.suivis:
                    niveau = niveaux.get(e)
                    historique = self.niveaux.setdefault(e, [])
                    if niveau and (not historique or historique[-1][1] != niveau):
                        historique.append([round(max(self.minute, 0.0), 1), niveau])

    def _dater_niveaux(self, alerte):
        """Chaque montée de niveau porte sa date, à l'horloge des données : elle prime
        sur l'instant de réception, qui retarde quand SASI peine à suivre un facteur
        d'accélération élevé."""
        identifiant = alerte.get("id") or alerte.get("id_alerte")
        if identifiant in self.comparaison.heritees:
            return
        debut_s = self.comparaison.debut_s
        for evenement in alerte.get("evenements") or []:
            niveau, secondes = evenement.get("niveau"), evenement.get("secondes")
            if niveau and isinstance(secondes, (int, float)) and evenement.get("type") in (
                    "creation", "montee_de_niveau"):
                minute = (secondes - debut_s) / 60.0
                if -1 <= minute <= self.fiche["duree_min"] + 60:
                    cle = (alerte.get("equipement"), niveau)
                    connue = self.comparaison.premiers.get(cle)
                    if connue is None or minute < connue:
                        self.comparaison.premiers[cle] = max(minute, 0.0)

    # ----- déroulement
    def run(self):
        try:
            self._connecter()
            fin_verification = _maintenant() + VERIFICATION_S
            while _maintenant() < fin_verification and not self.arret_demande.is_set():
                time.sleep(0.2)
                self._lire_recus()
            if self.etrangers:
                raise RuntimeError(
                    f"{self.etrangers} mesure(s) reçue(s) en {VERIFICATION_S:.0f} s : des caméras, "
                    "le jumeau en direct ou Blender publient déjà sur ce site. Arrêtez-les "
                    "avant l'essai, pour ne pas mêler ses mesures à d'autres.")
            self.client.unsubscribe(f"sasi/{self.site.identifiant}/+/mesures")
            time.sleep(0.3)                    # nos propres mesures ne doivent plus revenir
            self._lire_recus()
            deroulement = scenarios.Deroulement(self.fiche, self.site, prechauffer=False)
            self.publier(*deroulement.horloge("accelere", self.facteur))

            self.statut = "mise_en_route"
            for rang, instant in enumerate(deroulement.prechauffage()):
                for sujet, charge in deroulement.messages(instant):
                    self.publier(sujet, charge)
                self.minute = instant["minute"]
                if rang % PAS_MISE_EN_ROUTE == 0:
                    time.sleep(0.02)
                    self._lire_recus()
                if self.arret_demande.is_set():
                    raise InterruptedError

            self.statut = "deroulement"
            periode, depart, pas = scenarios.PAS_S / self.facteur, _maintenant(), 0
            while not deroulement.fini and not self.arret_demande.is_set():
                du = int((_maintenant() - depart) / periode) + 1
                rattrapage = 0
                while pas < du and not deroulement.fini and rattrapage < 200:
                    instant = deroulement.avancer()
                    for sujet, charge in deroulement.messages(instant):
                        self.publier(sujet, charge)
                    self.minute = instant["minute"]
                    if pas % 6 == 0:
                        with self.verrou:
                            for e in self.suivis:
                                self.courbes[e].append([round(self.minute, 1),
                                                        instant["temperatures"][e]])
                    pas += 1
                    rattrapage += 1
                self._lire_recus()
                time.sleep(min(periode, 0.2))
            if self.arret_demande.is_set():
                raise InterruptedError

            self.statut = "ecoute"
            fin = _maintenant() + ECOUTE_FINALE_S
            while _maintenant() < fin and not self.arret_demande.is_set():
                self._lire_recus()
                time.sleep(0.2)
            self.statut = "termine"
        except InterruptedError:
            self.statut = "arrete"
        except Exception as souci:             # le bilan est écrit, quoi qu'il arrive
            self.statut, self.erreur = "erreur", str(souci)
        finally:
            self.fin_reelle = _maintenant()
            try:
                self._lire_recus()
            except RuntimeError:
                pass
            if self.client is not None:
                try:                           # fin de l'essai : SMS rétablis
                    self.publier(f"sasi/{self.site.identifiant}/jumeau/horloge", {
                        "site": self.site.identifiant, "mode": "reel", "facteur": 1,
                        "scenario": None, "fin_essai": self.fiche["id"]})
                    time.sleep(0.2)
                    self.client.loop_stop()
                    self.client.disconnect()
                except Exception:
                    pass
            self._archiver()

    def arreter(self):
        self.arret_demande.set()

    # ----- lecture
    def etat(self):
        with self.verrou:
            return json.loads(json.dumps(self._etat(), default=str))

    def _etat(self):
        en_cours = self.statut in ("verification", "mise_en_route", "deroulement", "ecoute")
        duree = self.fiche["duree_min"]
        alertes = sorted(self.comparaison.alertes.values(), key=lambda a: a["_minute"])
        return {
            "id": self.identifiant, "scenario": self.fiche["id"], "titre": self.fiche["titre"],
            "statut": self.statut, "en_cours": en_cours, "erreur": self.erreur,
            "facteur": self.facteur, "lance_par": self.auteur,
            "debut_reel": self.debut_reel, "fin_reelle": self.fin_reelle,
            "minute": round(self.minute, 1), "duree_min": duree,
            "progression": round(min(max(self.minute, 0) / duree, 1.0), 3) if duree else 1.0,
            "reste_s": (round(max(duree - max(self.minute, 0), 0) * 60 / self.facteur)
                        if self.statut in ("mise_en_route", "deroulement", "verification")
                        else 0),
            "courbes": self.courbes, "niveaux": self.niveaux,
            "alertes": [{"id": a.get("id") or a.get("id_alerte"), "equipement": a.get("equipement"),
                         "niveau": a.get("niveau"), "minute": round(a["_minute"], 1),
                         "etat": a.get("etat"),
                         "cause": a.get("cause") or a.get("raison")} for a in alertes],
            "bilan": self.comparaison.bilan(),
        }

    def _archiver(self):
        try:
            _dossier_resultats().mkdir(parents=True, exist_ok=True)
            (_dossier_resultats() / f"{self.identifiant}.json").write_text(json.dumps(
                {**self.etat(), "fiche": self.fiche}, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8")
        except OSError:
            pass


class Banc:
    """Un essai à la fois ; les bilans passés restent consultables."""

    def __init__(self, site, fabrique_essai=Essai):
        self.site = site
        self.fabrique = fabrique_essai
        self.essai = None
        self.verrou = threading.Lock()

    def lancer(self, fiche, facteur, auteur):
        with self.verrou:
            if self.essai is not None and self.essai.is_alive():
                raise RuntimeError(f"un essai est déjà en cours ({self.essai.fiche['id']})")
            erreurs, _ = controler(fiche, self.site)
            if erreurs:
                raise ValueError("; ".join(erreurs))
            facteur = int(min(max(facteur or fiche["facteur"], FACTEUR_MIN), FACTEUR_MAX))
            self.essai = self.fabrique(fiche, self.site, facteur, auteur)
            self.essai.start()
            return self.essai.etat()

    def courant(self):
        return self.essai.etat() if self.essai is not None else None

    def arreter(self):
        if self.essai is None or not self.essai.is_alive():
            return None
        self.essai.arreter()
        self.essai.join(timeout=5)
        return self.essai.etat()

    def historique(self, nombre=30):
        if not _dossier_resultats().is_dir():
            return []
        liste = []
        for chemin in sorted(_dossier_resultats().glob("E-*.json"), reverse=True)[:nombre]:
            try:
                fiche = json.loads(chemin.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            liste.append({k: fiche.get(k) for k in ("id", "scenario", "titre", "statut",
                                                    "facteur", "lance_par", "debut_reel",
                                                    "erreur")}
                         | {"verdict": (fiche.get("bilan") or {}).get("verdict")})
        return liste

    def resultat(self, identifiant):
        if not re.match(r"^E-\d{8}-\d{6}$", identifiant or ""):
            raise KeyError(identifiant)
        if self.essai is not None and self.essai.identifiant == identifiant:
            return {**self.essai.etat(), "fiche": self.essai.fiche}
        chemin = _dossier_resultats() / f"{identifiant}.json"
        if not chemin.exists():
            raise KeyError(identifiant)
        return json.loads(chemin.read_text(encoding="utf-8"))
