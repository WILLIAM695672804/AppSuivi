"""Boîte noire : chaque décision de l'IA, enregistrée au moment où elle est prise.

Pourquoi au moment même : une IA rejouée après coup ne retrouve pas son état
(historique, confirmations en cours, contexte reçu). L'essai du 01/12/2026 l'a
montré : 12,9 °C d'écart entre la décision réelle et sa reconstitution.

Une trace est écrite à chaque changement de niveau, pour l'IA de température
et pour le moteur de risque SFPP. Elle contient :
  - le récit en français, phrase par phrase, avec les nombres du calcul ;
  - le calcul complet, en sections lisibles (entrées, influences, signaux,
    seuils, prévision, cause) ;
  - les mesures des six minutes qui précèdent ;
  - son empreinte SHA-256, recopiée par le serveur dans le journal d'audit :
    une trace modifiée après coup ne correspond plus à son scellé.

Fichier : preuves/traces/<site>.jsonl (une trace par ligne, ajout seul).
Bibliothèque standard seulement.
"""

import hashlib
import json
import os
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
SUJET_TRACES = "sasi/{site}/interne/traces"
POINTS_AVANT = 36                 # six minutes de mesures à 10 s
LECTURE_MAX_OCTETS = 20_000_000

NOMS_ENTREES = {
    "charge_pct": "Charge", "charge_moy_30min": "Charge moyenne sur 30 min",
    "etat_marche": "En marche", "t_ambiante": "Température ambiante",
    "minutes_depuis_demarrage": "Minutes depuis le démarrage",
    "minutes_depuis_arret": "Minutes depuis l'arrêt", "heure": "Heure (UTC)",
    "jour_semaine": "Jour de la semaine", "plage_basse": "Bas de la plage normale",
    "plage_haute": "Haut de la plage normale", "fraction_chauffe": "Montée en température faite",
    "fraction_refroidissement": "Refroidissement fait",
}
REGIMES = {"etabli": "établi", "transitoire": "transitoire"}
SOURCES = {"score": "le score des signaux", "risque": "la prévision de montée",
           "neta": "le critère NETA entre composants semblables",
           "seuil_fixe": "le seuil fixe de sécurité", None: "le retour au calme"}


def _f(valeur, decimales=1, signe=False):
    """Nombre à la française : virgule décimale."""
    if valeur is None:
        return "—"
    texte = f"{float(valeur):+.{decimales}f}" if signe else f"{float(valeur):.{decimales}f}"
    return texte.replace(".", ",")


def _nombre(valeur):
    """Valeur sérialisable (les types numpy ne le sont pas)."""
    if valeur is None or isinstance(valeur, (str, bool)):
        return valeur
    try:
        return round(float(valeur), 4)
    except (TypeError, ValueError):
        return str(valeur)


def _en_cours_de_phrase(nom):
    """« La chaudière » → « la chaudière », « L'élévateur » → « l'élévateur »."""
    return nom[0].lower() + nom[1:] if nom[:2] in ("La", "Le", "L'", "L’") else nom


def _heure(secondes):
    return datetime.fromtimestamp(secondes, tz=timezone.utc).strftime("%d/%m/%Y %H:%M:%S UTC")


# ---------------------------------------------------------------- mémoire courte
class Memoire:
    """Les dernières mesures jugées de chaque équipement, pour montrer l'avant."""

    def __init__(self, taille=POINTS_AVANT):
        self.points = defaultdict(lambda: deque(maxlen=taille))

    def noter(self, equipement, etat):
        self.points[equipement].append({
            "secondes": _nombre(etat["secondes"]), "t_mesuree": _nombre(etat["t_mesuree"]),
            "t_attendue": _nombre(etat["t_attendue"]), "score": _nombre(etat["score"]),
            "niveau": etat["niveau"], "risque": _nombre(etat.get("risque_pourcentage"))})

    def liste(self, equipement):
        return list(self.points.get(equipement, ()))


# ---------------------------------------------------------------- empreinte et archive
def _canonique(trace):
    return json.dumps({k: v for k, v in trace.items() if k not in ("empreinte", "integre")},
                      sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def empreinte(trace):
    return hashlib.sha256(_canonique(trace).encode("utf-8")).hexdigest()


def dossier_traces():
    return Path(os.environ.get("SASI_PREUVES", RACINE / "preuves")) / "traces"


class Archive:
    """Traces d'un site, en ajout seul. Plusieurs services peuvent écrire : une
    ligne complète par écriture, sous verrou dans chaque processus."""

    def __init__(self, site, dossier=None):
        self.site = site
        self.chemin = Path(dossier or dossier_traces()) / f"{site.identifiant.lower()}.jsonl"
        self._verrou = threading.Lock()

    def ajouter(self, trace):
        trace = dict(trace)
        trace["id"] = (f"{trace['equipement']}-{int(trace['secondes'] * 1000)}"
                       f"-{trace['moteur'][0]}")
        trace["empreinte"] = empreinte(trace)
        ligne = json.dumps(trace, ensure_ascii=False) + "\n"
        with self._verrou:
            try:
                self.chemin.parent.mkdir(parents=True, exist_ok=True)
                with self.chemin.open("a", encoding="utf-8") as fichier:
                    fichier.write(ligne)
                    fichier.flush()
                    os.fsync(fichier.fileno())
            except OSError as souci:           # tracer ne doit jamais empêcher d'alerter
                print(f"Boîte noire : trace non écrite ({souci})", flush=True)
        return trace

    def _toutes(self):
        if not self.chemin.exists():
            return []
        taille = self.chemin.stat().st_size
        with self.chemin.open("rb") as fichier:
            fichier.seek(max(taille - LECTURE_MAX_OCTETS, 0))
            lignes = fichier.read().decode("utf-8", errors="replace").splitlines()
        if taille > LECTURE_MAX_OCTETS:
            lignes = lignes[1:]
        traces = []
        for ligne in lignes:
            try:
                traces.append(json.loads(ligne))
            except ValueError:
                continue
        return traces

    def liste(self, nombre=100, equipement=None, depuis=None):
        """Résumés, la plus récente d'abord : de quoi choisir sans tout charger."""
        resumes = []
        for trace in reversed(self._toutes()):
            if equipement and trace.get("equipement") != equipement:
                continue
            if depuis and trace.get("secondes", 0) < depuis:
                continue
            resumes.append({c: trace.get(c) for c in (
                "id", "moteur", "equipement", "nom", "secondes", "niveau", "niveau_precedent",
                "source", "resume")})
            if len(resumes) >= nombre:
                break
        return resumes

    def lire(self, identifiant):
        """La trace complète, avec la vérification de son empreinte."""
        for trace in reversed(self._toutes()):
            if trace.get("id") == identifiant:
                return {**trace, "integre": trace.get("empreinte") == empreinte(trace)}
        return None


# ---------------------------------------------------------------- IA de température
def trace_temperature(site, equipement, etat, entrees, noms_entrees, contributions,
                      detecteur, regime, qualite, message, points):
    """Trace d'un changement de niveau de l'IA de température, récit compris."""
    nom = site.nom_equipement(equipement)
    famille = site.famille(equipement)
    basse, haute = site.plage(equipement)
    inspection, urgence = site.seuils_fixes(equipement)
    ecart = etat["t_mesuree"] - etat["t_attendue"]
    from ia.detection import CONFIRMATION_S, FACTEUR_CRITICITE, PENTE_REFERENCE, \
        SEUIL_PRISE_EN_COMPTE_PENTE
    facteur_criticite = FACTEUR_CRITICITE.get(detecteur.criticite, 1.0)

    influences = []
    base = None
    if contributions is not None and noms_entrees:
        base = float(contributions[-1])
        influences = sorted(({"entree": n, "libelle": NOMS_ENTREES.get(n, n),
                              "valeur": _nombre(entrees.get(n)),
                              "influence_c": _nombre(contributions[i])}
                             for i, n in enumerate(noms_entrees)),
                            key=lambda x: -abs(x["influence_c"]))

    recit = []
    recit.append(f"À {_heure(etat['secondes'])}, la caméra {site.camera(equipement)} mesure "
                 f"{_f(etat['t_mesuree'])} °C sur {_en_cours_de_phrase(nom)}"
                 + ("" if qualite.get("fiable", True)
                    else f" (mesure peu fiable : {qualite.get('motif')})") + ".")
    marche = (f"en marche depuis {_f(entrees.get('minutes_depuis_demarrage'), 0)} min"
              if entrees.get("etat_marche") else
              f"à l'arrêt depuis {_f(entrees.get('minutes_depuis_arret'), 0)} min")
    phrase = (f"Le modèle de la famille {famille} attend {_f(etat['t_attendue'])} °C : charge "
              f"{_f(entrees.get('charge_pct'), 0)} % (moyenne 30 min "
              f"{_f(entrees.get('charge_moy_30min'), 0)} %), ambiance "
              f"{_f(entrees.get('t_ambiante'))} °C, {marche}.")
    if influences:
        phrase += (f" Partant de {_f(base)} °C, les plus fortes influences sont : "
                   + " ; ".join(f"{i['libelle'].lower()} {_f(i['influence_c'], 1, True)} °C"
                                for i in influences[:3]) + ".")
    recit.append(phrase)
    recit.append(f"Écart à l'attendu : {_f(ecart, 1, True)} °C. Retranché du décalage habituel "
                 f"({_f(detecteur.biais, 2, True)} °C) et rapporté à l'écart normal de cet "
                 f"équipement en régime {REGIMES.get(regime, regime)} "
                 f"({_f(detecteur.dispersion)} °C), le signal "
                 f"d'écart vaut {_f(etat['s1_ecart_normalise'], 2)}.")
    pente = etat.get("s2_pente") or 0.0
    if etat.get("s2_signal", 0) > 0:
        recit.append(f"La température monte de {_f(pente, 2)} °C/min, plus vite que prévu : "
                     f"signal de pente {_f(etat['s2_signal'], 2)} (0,5 °C/min de trop vaut 1).")
    elif abs(pente) >= 0.05:
        recit.append(f"Elle varie de {_f(pente, 2, True)} °C/min, mais la pente ne compte qu'au-delà "
                     f"d'un signal d'écart de {_f(SEUIL_PRISE_EN_COMPTE_PENTE)} : ignorée ici.")
    if etat.get("neta"):
        n = etat["neta"]
        recit.append(f"Comparaison NETA avec les composants semblables : écart "
                     f"{_f(n.get('ecart'))} °C, classe {n.get('classe')}"
                     + ("" if n.get("charge_suffisante", True)
                        else ", plafonnée car la charge est sous 40 %") + ".")
    elif etat.get("s3_signal", 0) > 0:
        recit.append(f"Écart avec les équipements identiques : {_f(etat['s3_ecart_jumeau'])} °C, "
                     f"signal {_f(etat['s3_signal'], 2)}.")
    seuils = detecteur.seuils_entree
    recit.append(f"Score : plus fort des signaux × criticité {_f(facteur_criticite, 2)} = "
                 f"{_f(etat['score'], 2)}. Seuils de cet équipement : information "
                 f"{_f(seuils['information'], 2)}, surveillance {_f(seuils['surveillance'], 2)}, "
                 f"inspection {_f(seuils['inspection'], 2)}, urgence {_f(seuils['urgence'], 2)}"
                 f" (facteur de zone {_f(detecteur.facteur_seuils, 2)}).")
    if message.get("risque_raison"):
        recit.append(message["risque_raison"])
    recit.append(f"Décision : {etat['niveau_precedent']} → {etat['niveau']}, fixée par "
                 f"{SOURCES.get(etat.get('source_niveau'), etat.get('source_niveau'))}. "
                 f"Seuils fixes, indépendants de l'IA : inspection {inspection} °C, "
                 f"urgence {urgence} °C.")
    if message.get("cause"):
        recit.append(f"Cause proposée : {message['cause']}"
                     + (f" ({_f(100 * message['cause_probabilite'], 0)} %)"
                        if message.get("cause_probabilite") is not None else "") + ".")
    if message.get("action"):
        recit.append(f"Action conseillée : {message['action']}")

    calcul = [
        {"titre": "Mesure", "lignes": [
            ["Température mesurée", _nombre(etat["t_mesuree"]), "°C"],
            ["Mesure fiable", "oui" if qualite.get("fiable", True) else "non", ""],
            ["Plage normale", f"{basse} à {haute}", "°C"]]},
        {"titre": "Entrées du modèle", "lignes": [
            [NOMS_ENTREES.get(n, n), _nombre(v), ""] for n, v in entrees.items()]},
        {"titre": "Influence de chaque entrée sur la température attendue", "lignes": (
            [["Valeur de départ du modèle", _nombre(base), "°C"]] if base is not None else [])
            + [[i["libelle"], i["influence_c"], "°C"] for i in influences]
            + [["Température attendue (somme)", _nombre(etat["t_attendue"]), "°C"]]},
        {"titre": "Signaux", "lignes": [
            ["Écart brut", _nombre(ecart), "°C"],
            ["Décalage habituel (biais)", _nombre(detecteur.biais), "°C"],
            ["Écart normal (dispersion)", _nombre(detecteur.dispersion), "°C"],
            ["Régime", regime, ""],
            ["S1 — écart normalisé", _nombre(etat["s1_ecart_normalise"]), ""],
            ["Pente mesurée", _nombre(pente), "°C/min"],
            ["S2 — pente retenue", _nombre(etat.get("s2_signal")), ""],
            ["S3 — jumeaux retenu", _nombre(etat.get("s3_signal")), ""],
            ["Pente de référence", PENTE_REFERENCE, "°C/min"],
            ["Facteur de criticité", facteur_criticite, ""],
            ["Score", _nombre(etat["score"]), ""]]},
        {"titre": "Seuils et confirmation", "lignes": [
            [f"Entrée en {n}", _nombre(v), f"confirmé après {CONFIRMATION_S[n]} s"]
            for n, v in seuils.items()]
            + [["Seuil fixe d'inspection", inspection, "°C"],
               ["Seuil fixe d'urgence", urgence, "°C"],
               ["Niveau visé par le score", etat.get("niveau_par_le_score"), ""],
               ["Niveau visé par la prévision", etat.get("niveau_par_le_risque"), ""],
               ["Niveau par seuil fixe", etat.get("niveau_seuil_fixe"), ""],
               ["Source du niveau", SOURCES.get(etat.get("source_niveau")), ""]]},
        {"titre": "Prévision", "lignes": [
            [cle, _nombre(valeur), ""] for cle, valeur in (etat.get("risque_detail") or {}).items()]},
    ]
    if message.get("causes"):
        calcul.append({"titre": "Causes comparées", "lignes": [
            [c["libelle"], _nombre(c["probabilite"]),
             f"erreur de forme {_f(100 * c.get('erreur_relative', 0))} %"]
            for c in message["causes"]]})

    return {
        "moteur": "temperature", "site": site.identifiant, "equipement": equipement,
        "nom": nom, "secondes": _nombre(etat["secondes"]), "niveau": etat["niveau"],
        "niveau_precedent": etat["niveau_precedent"], "source": etat.get("source_niveau"),
        "resume": (f"{etat['niveau_precedent']} → {etat['niveau']} : écart "
                   f"{_f(ecart, 1, True)} °C, score {_f(etat['score'], 2)}"),
        "recit": recit, "calcul": calcul, "points": points,
        "explication_publiee": {c: message.get(c) for c in ("raison", "action", "facteurs")},
    }


# ---------------------------------------------------------------- moteur de risque SFPP
def trace_risque(site, equipement, niveau, precedent, prediction, modele, tableau, raison,
                 modules=None, facteurs=()):
    """Trace d'un changement de niveau du moteur SFPP : modules, fusion, seuils."""
    nom = site.nom_equipement(equipement)
    seuils = getattr(modele, "seuils", {}) or {}
    pct = lambda p: _f(100 * float(p), 2 if float(p) < 0.1 else 0) + " %"
    recit = [f"À {_heure(prediction['horodatage'])}, minute de mesures agrégée pour "
             f"{_en_cours_de_phrase(nom)}."]
    if facteurs:
        recit.append("Autoencodeur : score d'anomalie A = "
                     f"{_f(prediction['score_anomalie'], 2)} ; grandeurs les plus en cause : "
                     + ", ".join(f"{v.replace('_', ' ')} ({_f(100 * p, 0)} %)"
                                 for v, p in facteurs[:3]) + ".")
    else:
        recit.append(f"Autoencodeur : score d'anomalie A = {_f(prediction['score_anomalie'], 2)}.")
    recit.append(f"Forêt adaptative : classe {prediction['classe']} à "
                 f"{pct(prediction['proba_classe'])} ; risque de classe C = "
                 f"{_f(prediction['risque_classe'], 3)} ; incertitude entre arbres "
                 f"{_f(prediction['incertitude'], 3)} (confiance {prediction['confiance']}).")
    recit.append(f"LSTM : température prévue {_f(prediction.get('prevision_5min'))} °C à 5 min, "
                 f"{_f(prediction.get('prevision_30min'))} °C à 30 min ; indicateur de dérive "
                 f"T = {_f(prediction['derive'], 3)}.")
    poids = getattr(getattr(modele, "fusion", None), "poids", None)
    recit.append("Fusion : P5 = " + pct(prediction["p5"]) + ", P15 = " + pct(prediction["p15"])
                 + ", P30 = " + pct(prediction["p30"])
                 + (f" ; poids appris A / C / T = {' / '.join(_f(w, 2) for w in poids)}"
                    if poids else "") + ".")
    if seuils:
        recit.append("Seuils de ce modèle : " + ", ".join(
            f"{h[1:]} min {pct(v)}" for h, v in sorted(seuils.items(), key=lambda s: int(s[0][1:])))
            + ".")
    recit.append(f"Décision : {precedent} → {niveau}. {raison}")
    if prediction.get("action"):
        recit.append(f"Action conseillée : {prediction['action']}")

    calcul = [
        {"titre": "Modules", "lignes": [
            ["A — score d'anomalie", _nombre(prediction["score_anomalie"]), ""],
            ["Classe", prediction["classe"], ""],
            ["Probabilité de la classe", _nombre(prediction["proba_classe"]), ""],
            ["C — risque de classe (C2 + C3)", _nombre(prediction["risque_classe"]), ""],
            ["T — dérive temporelle", _nombre(prediction["derive"]), ""],
            ["Incertitude", _nombre(prediction["incertitude"]), prediction["confiance"]]]},
        {"titre": "Probabilités et seuils", "lignes": [
            [f"P{h}", _nombre(prediction[f"p{h}"]), f"seuil {_nombre(seuils.get(f'p{h}'))}"]
            for h in (5, 15, 30)]},
        {"titre": "Prévision du LSTM", "lignes": [
            [f"Dans {h} min", _nombre(prediction.get(f"prevision_{h}min")), "°C"]
            for h in (5, 15, 30)]},
        {"titre": "Grandeurs les plus en cause (autoencodeur)", "lignes": [
            [v.replace("_", " "), _nombre(p), "part"] for v, p in facteurs]},
    ]
    if modules is not None:
        calcul.append({"titre": "Fusion, horizon par horizon", "lignes": modules})
    derniere = tableau.iloc[-1].to_dict() if tableau is not None and len(tableau) else {}
    calcul.append({"titre": "Dernière minute mesurée", "lignes": [
        [g.replace("_", " "), _nombre(v), ""] for g, v in derniere.items()]})
    return {
        "moteur": "risque", "site": site.identifiant, "equipement": equipement, "nom": nom,
        "secondes": _nombre(prediction["horodatage"]), "niveau": niveau,
        "niveau_precedent": precedent, "source": "fusion",
        "resume": f"{precedent} → {niveau} : P30 {pct(prediction['p30'])}, classe "
                  f"{prediction['classe']}",
        "recit": recit, "calcul": calcul, "points": [],
    }
