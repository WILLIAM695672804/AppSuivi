"""Moteur IA de prédiction SFPP : assemble les niveaux 3, 4 et 5, équipement par équipement.

    Entrées synchronisées (température, courant, vibration, gaz, humidité,
    image thermique)
        → prétraitement (variables dérivées, écart au normal, normalisation)
        → module A : autoencodeur          → A(t)
        → module B : forêt adaptative       → classe C0–C3, C(t), incertitude
        → module C : LSTM                   → prévisions +5/+15/+30 min, T(t)
        → fusion : R(t), P5, P15, P30, incertitude, confiance
        → scénario probable (seconde forêt adaptative) et action recommandée

Le moteur travaille à la minute : les mesures (10 s pour le jumeau, jusqu'à
plusieurs hertz pour les capteurs) sont moyennées par minute avant d'entrer.
"""

import json
import pickle
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from sfpp import pretraitement
from sfpp.fusion import Fusion
from sfpp.grandeurs import HORIZONS_MIN, grandeurs_de
from sfpp.modeles.autoencodeur import AutoencodeurEnLigne
from sfpp.modeles.foret import CLASSES, VERS_RISQUE, ForetAdaptative, echantillon_equilibre
from sfpp.modeles.lstm import LONGUEUR, PrevisionLSTM, derive_temporelle, sequences

RACINE = Path(__file__).resolve().parents[1]
RESOLUTION_S = 60
SEUIL_CLASSE = 0.5                 # la classe affichée est celle de probabilité maximale
VARIABLES_LSTM = ("temperature_critique", "temperature_critique_pente", "charge", "etat",
                  "t_ambiante", "courant_variation", "desequilibre_courant", "vibration_rms",
                  "energie_bande_3", "co", "humidite")
CONTEXTE_FUSION = ("charge", "t_ambiante", "regime_transitoire")
ORDRE_CLASSES = {"C0": 0, "C4": 0, "C1": 1, "C2": 2, "C3": 3}


def temperature_critique(tableau, famille):
    """Grandeur que le LSTM prévoit : point chaud observable de l'équipement."""
    if famille == "SIL":
        colonnes = [c for c in ("temperature_haut", "temperature_milieu", "temperature_bas")
                    if c in tableau]
        return tableau[colonnes].max(axis=1)
    return tableau["temperature_thermique"]


def a_la_minute(tableau):
    """Agrège un tableau horodaté (pas quelconque) à la minute."""
    cases = (tableau.index.to_numpy(dtype=float) // RESOLUTION_S) * RESOLUTION_S
    numeriques = tableau.select_dtypes("number").drop(columns=["exclu"], errors="ignore")
    agrege = numeriques.groupby(cases).mean()
    for h in HORIZONS_MIN:
        if f"y{h}" in tableau:
            agrege[f"y{h}"] = tableau[f"y{h}"].groupby(cases).max()
    if "classe" in tableau:
        rang = tableau["classe"].map(ORDRE_CLASSES).fillna(0)
        # la classe la plus grave de la minute ; C4 seulement si rien de plus grave
        plus_grave = tableau.assign(_r=rang.values).groupby(cases)
        agrege["classe"] = plus_grave.apply(
            lambda g: g.loc[g["_r"].idxmax(), "classe"] if g["_r"].max() > 0
            else ("C4" if (g["classe"] == "C4").any() else "C0"))
        agrege["scenario"] = tableau["scenario"].groupby(cases).last()
    if "exclu" in tableau:
        agrege["exclu"] = tableau["exclu"].astype(bool).groupby(cases).any()
    if "t_feu" in tableau:
        agrege["t_feu"] = tableau["t_feu"].groupby(cases).first()
    agrege.index.name = "horodatage"
    agrege.attrs.update(tableau.attrs)
    return agrege


class ModeleEquipement:
    """Les modèles d'un équipement : prétraitement, A, B, C, fusion, scénario."""

    def __init__(self, site, identifiant):
        self.identifiant = identifiant
        self.fiche = site.equipements[identifiant]
        self.famille = self.fiche["famille"]
        self.grandeurs = grandeurs_de(self.fiche)
        self.haute = float(self.fiche["plage_haute"])
        self.critere = float(self.fiche["critere_feu"]["seuil"])
        self.normal = None
        self.normaliseur = None
        self.colonnes_lstm = []
        self.normaliseur_lstm = None
        self.ae = self.foret = self.lstm = self.fusion = self.causes = None
        self.seuils = {}
        self.informations = {}

    # ------------------------------------------------------------ variables
    def variables(self, minute, alarmes=None):
        propre = pretraitement.nettoyer(minute, self.grandeurs)
        propre["temperature_critique"] = temperature_critique(propre, self.famille)
        variables = pretraitement.variables_derivees(
            propre, self.grandeurs + ["temperature_critique"], RESOLUTION_S, self.normal, alarmes)
        valides = propre[self.grandeurs].notna().all(axis=1).to_numpy()
        return variables, valides

    def _lstm_entrees(self, variables):
        return self.normaliseur_lstm.transformer(variables[self.colonnes_lstm])

    # ------------------------------------------------------------ apprentissage
    def apprendre(self, entrainement, validation, journal=print, graine=0):
        """entrainement, validation : listes de tableaux à la minute (une par campagne)."""
        debut = time.time()
        tout = pd.concat(entrainement)
        self.normal = pretraitement.ModeleNormal().apprendre(
            tout.assign(temperature_critique=temperature_critique(tout, self.famille)),
            self.grandeurs + ["temperature_critique"])
        app = [self._preparer(m) for m in entrainement]
        val = [self._preparer(m) for m in validation]
        v_app = pd.concat([p["variables"] for p in app])
        e_app = np.concatenate([p["classes"] for p in app])
        x_app_ok = np.concatenate([p["garde"] for p in app])
        self.normaliseur = pretraitement.Normaliseur().apprendre(v_app[x_app_ok])
        x_app = self.normaliseur.transformer(v_app)

        # Module A : comportement normal (C0 seulement, hors exclusion)
        normal = x_app_ok & (e_app == "C0")
        self.ae = AutoencodeurEnLigne(x_app.shape[1], graine=graine).apprendre(
            x_app[normal], epoques=15, graine=graine)
        x_val = self.normaliseur.transformer(pd.concat([p["variables"] for p in val]))
        e_val = np.concatenate([p["classes"] for p in val])
        g_val = np.concatenate([p["garde"] for p in val])
        self.ae.calibrer(x_val[g_val & (e_val == "C0")])

        # Module B : classe de risque, apprentissage en flux équilibré
        a_app = self.ae.score(x_app)
        xb_app = np.column_stack([x_app, np.log1p(a_app)])
        colonnes_b = self.normaliseur.colonnes + ["score_anomalie"]
        indices = [i for i in echantillon_equilibre(e_app, graine=graine) if x_app_ok[i]]
        self.foret = ForetAdaptative(colonnes_b, graine=42 + graine).apprendre(
            xb_app, e_app, ordre=indices)

        # Scénario probable : forêt adaptative sur les seuls défauts (C1, C2, C3)
        s_app = np.concatenate([p["scenarios"] for p in app])
        defauts = [i for i in indices if e_app[i] in ("C1", "C2", "C3") and s_app[i]]
        self.causes = ForetAdaptative(colonnes_b, arbres=5, graine=7 + graine)
        for i in defauts:
            self.causes.modele.learn_one(dict(zip(colonnes_b, map(float, xb_app[i]))), s_app[i])

        # Module C : LSTM sur les variables utiles disponibles
        self.colonnes_lstm = [c for c in VARIABLES_LSTM if c in v_app]
        self.normaliseur_lstm = pretraitement.Normaliseur().apprendre(
            v_app.loc[x_app_ok, self.colonnes_lstm])
        fenetres, futurs = [], []
        for p in app:
            f, y, _ = sequences(self._lstm_entrees(p["variables"]),
                                p["variables"]["temperature_critique"].to_numpy(),
                                valides=p["garde"])
            fenetres.append(f)
            futurs.append(y)
        fenetres, futurs = np.concatenate(fenetres), np.concatenate(futurs)
        # les montées rares pèsent autant que les longues périodes calmes
        actives = np.abs(futurs).max(axis=1) > 0.5
        retenues = np.r_[np.nonzero(actives)[0],
                         np.random.default_rng(graine).choice(
                             np.nonzero(~actives)[0], min((~actives).sum(), 4 * actives.sum() + 1000),
                             replace=False)]
        self.lstm = PrevisionLSTM(len(self.colonnes_lstm), graine=graine).apprendre(
            fenetres[retenues], futurs[retenues], epoques=10, graine=graine)

        # Fusion : calibrée sur la validation
        sorties_val = [self._modules(p) for p in val]
        a = np.concatenate([s["A"] for s in sorties_val])
        c = np.concatenate([s["C"] for s in sorties_val])
        t = np.concatenate([s["T"] for s in sorties_val])
        contexte = np.concatenate([s["contexte"] for s in sorties_val])
        cibles = {h: np.concatenate([p["y"][h] for p in val]) for h in HORIZONS_MIN}
        self.fusion = Fusion().apprendre(a[g_val], c[g_val], t[g_val], contexte[g_val],
                                         {h: y[g_val] for h, y in cibles.items()})
        self.informations = {
            "lignes_entrainement": int(len(e_app)), "lignes_validation": int(len(e_val)),
            "flux_foret": len(indices), "exemples_scenarios": len(defauts),
            "sequences_lstm": int(len(retenues)), "variables": len(colonnes_b),
            "poids_fusion": [round(w, 3) for w in self.fusion.poids],
            "duree_s": round(time.time() - debut, 1)}
        journal(f"  {self.identifiant} : {self.informations}")
        return self

    def _preparer(self, minute):
        variables, valides = self.variables(minute)
        exclu = minute["exclu"].to_numpy(dtype=bool) if "exclu" in minute else np.zeros(len(minute), bool)
        return {"variables": variables, "valides": valides, "garde": valides & ~exclu,
                "classes": minute["classe"].to_numpy() if "classe" in minute else None,
                "scenarios": minute["scenario"].fillna("").astype(str).to_numpy()
                if "scenario" in minute else None,
                "y": {h: minute[f"y{h}"].to_numpy() for h in HORIZONS_MIN if f"y{h}" in minute},
                "instants": minute.index.to_numpy(dtype=float),
                "minute": minute}

    def _modules(self, p, incertitude=False):
        x = self.normaliseur.transformer(p["variables"])
        a = self.ae.score(x)
        xb = np.column_stack([x, np.log1p(a)])
        if incertitude == "derniere":
            # En service, seule la dernière minute est publiée : la dispersion
            # entre arbres n'est calculée que pour elle, ce qui reste léger.
            probas, ecart = self._probas_rapides(xb), np.zeros(len(xb))
            if len(xb):
                p_der, e_der = self.foret.probabilites(xb[-1:])
                probas[-1], ecart[-1] = p_der[0], e_der[0]
        elif incertitude:
            probas, ecart = self.foret.probabilites(xb)
        else:
            probas, ecart = self._probas_rapides(xb), np.zeros(len(xb))
        c = ForetAdaptative.risque(probas)
        entrees = self._lstm_entrees(p["variables"])
        critique = p["variables"]["temperature_critique"].to_numpy()
        variations = np.zeros((len(x), len(HORIZONS_MIN)))
        f, _, indices = sequences(np.r_[entrees, np.zeros((max(HORIZONS_MIN), entrees.shape[1]))],
                                  np.r_[critique, np.zeros(max(HORIZONS_MIN))])
        if len(indices):
            variations[indices] = self.lstm.prevoir(f)
        t = derive_temporelle(critique, variations, self.haute, self.critere)
        t[:LONGUEUR - 1] = 0.0
        contexte = p["variables"].reindex(columns=list(CONTEXTE_FUSION)).fillna(0).to_numpy()
        return {"A": a, "probas": probas, "C": c, "incertitude": ecart, "T": t,
                "variations": variations, "contexte": contexte, "xb": xb}

    def _probas_rapides(self, xb):
        colonnes = self.foret.colonnes
        probas = np.zeros((len(xb), len(CLASSES)))
        for i, ligne in enumerate(xb):
            p = self.foret.modele.predict_proba_one(dict(zip(colonnes, map(float, ligne))))
            total = sum(p.values()) or 1.0
            probas[i] = [p.get(k, 0.0) / total for k in CLASSES]
        return probas

    def _scenarios(self, xb, classes):
        resultat = np.array([None] * len(xb), dtype=object)
        colonnes = self.foret.colonnes
        for i in np.nonzero(np.isin(classes, ("C1", "C2", "C3")))[0]:
            p = self.causes.modele.predict_proba_one(dict(zip(colonnes, map(float, xb[i]))))
            if p:
                resultat[i] = max(p, key=p.get)
        return resultat

    # ------------------------------------------------------------ prédiction
    def predire(self, minute, incertitude=False, alarmes=None):
        """Prédiction finale pour chaque minute : DataFrame."""
        variables, valides = self.variables(minute, alarmes)
        p = {"variables": variables, "valides": valides}
        m = self._modules(p, incertitude)
        classes = np.array(CLASSES)[m["probas"].argmax(axis=1)]
        scenarios = self._scenarios(m["xb"], classes)
        finale = self.fusion.evaluer(m["A"], m["C"], m["T"], m["contexte"], m["incertitude"],
                                     scenarios)
        sortie = pd.DataFrame(finale, index=minute.index)
        sortie.insert(0, "score_anomalie", m["A"])
        sortie.insert(1, "classe", classes)
        sortie.insert(2, "proba_classe", m["probas"].max(axis=1))
        sortie.insert(3, "risque_classe", m["C"])
        sortie.insert(4, "derive", m["T"])
        for k, h in enumerate(HORIZONS_MIN):
            sortie[f"prevision_{h}min"] = variables["temperature_critique"].to_numpy() + m["variations"][:, k]
        sortie["valide"] = valides
        return sortie

    def expliquer(self, minute, rang=-1):
        """Variables qui contribuent le plus au score d'anomalie à un instant."""
        variables, _ = self.variables(minute)
        x = self.normaliseur.transformer(variables)
        return self.ae.contributions(x[rang], self.normaliseur.colonnes)

    def apprendre_en_ligne(self, minute, classes_validees):
        """Mise à jour contrôlée : seules les minutes étiquetées par un humain."""
        variables, valides = self.variables(minute)
        x = self.normaliseur.transformer(variables)
        a = self.ae.score(x)
        xb = np.column_stack([x, np.log1p(a)])
        normales = []
        for i, classe in enumerate(classes_validees):
            if classe is None or not valides[i]:
                continue
            self.foret.apprendre_un(xb[i], classe)
            if VERS_RISQUE.get(classe) == "C0" and classe == "C0":
                normales.append(i)
        if normales:
            self.ae.partial_fit(x[normales])
        return len([c for c in classes_validees if c is not None])

    # ------------------------------------------------------------ persistance
    def etat(self):
        return {"identifiant": self.identifiant, "normal": self.normal.vers_json(),
                "normaliseur": self.normaliseur.vers_dict(),
                "colonnes_lstm": self.colonnes_lstm,
                "normaliseur_lstm": self.normaliseur_lstm.vers_dict(),
                "ae": self.ae.etat(), "foret": self.foret.etat(), "causes": self.causes.etat(),
                "lstm": self.lstm.etat(), "fusion": self.fusion.etat(),
                "seuils": self.seuils, "informations": self.informations}

    @classmethod
    def depuis_etat(cls, site, etat):
        modele = cls(site, etat["identifiant"])
        modele.normal = pretraitement.ModeleNormal.depuis_json(etat["normal"])
        modele.normaliseur = pretraitement.Normaliseur.depuis_dict(etat["normaliseur"])
        modele.colonnes_lstm = etat["colonnes_lstm"]
        modele.normaliseur_lstm = pretraitement.Normaliseur.depuis_dict(etat["normaliseur_lstm"])
        modele.ae = AutoencodeurEnLigne.depuis_etat(etat["ae"])
        modele.foret = ForetAdaptative.depuis_etat(etat["foret"])
        modele.causes = ForetAdaptative.depuis_etat(etat["causes"])
        modele.lstm = PrevisionLSTM.depuis_etat(etat["lstm"])
        modele.fusion = Fusion.depuis_etat(etat["fusion"])
        modele.seuils, modele.informations = etat["seuils"], etat["informations"]
        return modele


class MoteurPredictif:
    """Les modèles de tous les équipements d'un site, versionnés sur disque."""

    def __init__(self, site, modeles=None, version=None, racine=None):
        self.site = site
        self.modeles = modeles or {}
        self.version = version
        self.racine = Path(racine) if racine else RACINE

    @staticmethod
    def _dossier(site, racine):
        return Path(racine or RACINE) / "modeles" / f"{site.identifiant.lower()}_sfpp"

    def dossier(self):
        return self._dossier(self.site, self.racine)

    def enregistrer(self, rapport=None):
        dossier = self.dossier()
        dossier.mkdir(parents=True, exist_ok=True)
        existantes = sorted(int(p.stem[1:]) for p in dossier.glob("v*.pkl") if p.stem[1:].isdigit())
        numero = (existantes[-1] + 1) if existantes else 1
        self.version = f"v{numero}"
        with open(dossier / f"{self.version}.pkl", "wb") as f:
            pickle.dump({e: m.etat() for e, m in self.modeles.items()}, f)
        registre = dossier / "versions.json"
        versions = json.loads(registre.read_text("utf-8")) if registre.exists() else []
        versions.append({"version": self.version, "le": datetime.now(timezone.utc).isoformat(),
                         "en_service": False, "rapport": rapport or {}})
        registre.write_text(json.dumps(versions, ensure_ascii=False, indent=2), "utf-8")
        return self.version

    def mettre_en_service(self, version):
        registre = self.dossier() / "versions.json"
        versions = json.loads(registre.read_text("utf-8"))
        if not any(v["version"] == version for v in versions):
            raise KeyError(version)
        for v in versions:
            v["en_service"] = v["version"] == version
        registre.write_text(json.dumps(versions, ensure_ascii=False, indent=2), "utf-8")

    @classmethod
    def charger(cls, site, version=None, racine=None):
        dossier = cls._dossier(site, racine)
        registre = dossier / "versions.json"
        if not registre.exists():
            return None
        versions = json.loads(registre.read_text("utf-8"))
        choisie = version or next((v["version"] for v in versions if v["en_service"]), None)
        if choisie is None:
            return None
        with open(dossier / f"{choisie}.pkl", "rb") as f:
            etats = pickle.load(f)
        return cls(site, {e: ModeleEquipement.depuis_etat(site, s) for e, s in etats.items()},
                   choisie, racine)

    def versions(self):
        registre = self.dossier() / "versions.json"
        return json.loads(registre.read_text("utf-8")) if registre.exists() else []
