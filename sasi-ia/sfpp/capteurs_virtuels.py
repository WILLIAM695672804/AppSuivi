"""Capteurs virtuels : les grandeurs multiples d'un site simulé, en service.

Les sources de mesures simulées (jumeau en direct, banc d'essai, maquette
Blender) publient la trame thermique des caméras, le contexte de marche et,
pour les scénarios, le journal des pannes. Ce module en déduit, équipement par
équipement, les grandeurs qu'auraient mesurées les autres capteurs (courant,
tension, vibrations, pression, CO, gaz, fumée) et les publie sur
sasi/<site>/<équipement>/grandeurs, exactement comme une passerelle réelle.

Une seule physique : celle des campagnes d'entraînement (sfpp/physique_plage.py).
La température de la caméra n'est pas recalculée : c'est celle que reçoit
l'IA de température. La sévérité du défaut en est déduite,
    s = (mesure − température attendue) / chaleur qui mène au feu,
et le type du défaut vient du journal des pannes s'il est connu (sinon, le
premier défaut de la famille). Ainsi les deux moteurs d'IA voient la même usine.

Sur un site réellement instrumenté, ce module reste éteint
(SASI_CAPTEURS_VIRTUELS=0) : les passerelles publient les vraies grandeurs.
"""

import json
from collections import defaultdict, deque
from datetime import datetime, timezone

import numpy as np

from sfpp import physique_plage
from sfpp.grandeurs import grandeurs_de

FENETRE_S = 90 * 60            # trois constantes de temps du plus lent des équipements
SEUIL_SEVERITE = 0.08          # en deçà, l'écart est du bruit de mesure

# Type de panne du simulateur thermique → défaut multigrandeurs, par famille.
CORRESPONDANCE = {
    "friction_roulement": {"MOT": "defaut_roulement", "POM": "defaut_roulement"},
    "point_chaud_phase": {"ARM": "mauvais_contact", "RES": "mauvais_contact"},
    "surchauffe_bruleur": {"CHD": "surchauffe_bruleur"},
    "colmatage_filtre": {"CHD": "colmatage_filtre"},
    "rupture_calorifuge": {"CHD": "rupture_calorifuge"},
    "chauffe_a_vide": {"CHD": "chauffe_a_vide", "POM": "marche_a_sec",
                       "RES": "emballement_resistance"},
    "defaut_refroidissement": {"POM": "defaut_refroidissement"},
    "derive_froid": {"POM": "fuite_fluide"},
    "montee_brutale": {"MOT": "frottement", "CHD": "surchauffe_bruleur",
                       "RES": "emballement_resistance", "ARM": "surcharge", "POM": "marche_a_sec"},
    "derive_lente": {"MOT": "surcharge_moteur", "ARM": "surcharge", "CHD": "colmatage_filtre",
                     "POM": "defaut_refroidissement", "RES": "mauvais_contact"},
}


def secondes(horodatage):
    if isinstance(horodatage, (int, float)):
        return float(horodatage)
    texte = str(horodatage).replace("Z", "+00:00")
    instant = datetime.fromisoformat(texte)
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    return instant.timestamp()


def defaut_de(type_panne, famille):
    """Défaut multigrandeurs correspondant à une panne du simulateur (None si inconnu)."""
    return CORRESPONDANCE.get(type_panne, {}).get(famille)


class _Severite:
    """Défaut dont la sévérité est imposée (déduite de la mesure), au format du jumeau."""

    def __init__(self, type_, severite):
        self.type, self.vers_feu, self.perturbation = type_, True, False
        self._severite = severite

    def s(self, t):
        return self._severite


class CapteursVirtuels:
    def __init__(self, site, graine=11, fenetre_s=FENETRE_S):
        self.site = site
        self.graine = graine
        self.fenetre_s = fenetre_s
        self.reinitialiser()

    def reinitialiser(self):
        self.contexte = {}                       # équipement → (en marche, charge %)
        self.ambiance = {}                       # zone → (t_ambiante, humidité)
        self.pannes = {}                         # équipement → type de panne en cours
        self.tampons = defaultdict(deque)        # équipement → (t, t_max, marche, charge, t_amb, hum)
        self.compteur = 0

    # ------------------------------------------------------------ réception
    def recevoir(self, sujet, charge):
        """Message MQTT reçu → liste de (sujet, message) de grandeurs à publier."""
        try:
            donnees = json.loads(charge) if isinstance(charge, (str, bytes)) else charge
        except (ValueError, TypeError):
            return []
        if not isinstance(donnees, dict):
            return []
        if sujet.endswith("/interne/reinitialiser"):
            self.reinitialiser()
            return []
        if sujet.endswith("/contexte"):
            self._contexte(donnees)
            return []
        if sujet.endswith("/jumeau/pannes"):
            self._panne(donnees)
            return []
        if sujet.endswith("/mesures"):
            return self._mesures(donnees)
        return []

    def _contexte(self, donnees):
        for e in donnees.get("equipements", []):
            ident = e.get("equipement") or e.get("id")
            if ident in self.site.equipements:
                marche = e.get("etat") in ("marche", 1, True, "1")
                self.contexte[ident] = (marche, float(e.get("charge_pct") or 0))
        for a in donnees.get("ambiance", []):
            self.ambiance[str(a.get("zone"))] = (float(a.get("t_ambiante", 28.0)),
                                                 float(a.get("humidite_pct", 80)))

    def _panne(self, donnees):
        ident = donnees.get("equipement")
        if ident not in self.site.equipements:
            return
        if donnees.get("evenement") == "fin":
            self.pannes.pop(ident, None)
        else:
            self.pannes[ident] = donnees.get("type")

    def _mesures(self, donnees):
        try:
            instant = secondes(donnees["horodatage"])
        except (KeyError, ValueError, TypeError):
            return []
        sortie = []
        for zone in donnees.get("zones", []):
            ident = zone.get("equipement")
            fiche = self.site.equipements.get(ident)
            if fiche is None or zone.get("t_max") is None:
                continue
            marche, charge = self.contexte.get(ident, (True, 70.0))
            t_amb, hum = self.ambiance.get(str(fiche.get("zone")), (28.0, 80.0))
            tampon = self.tampons[ident]
            if tampon and instant <= tampon[-1][0]:
                continue                                  # doublon ou retour dans le temps
            tampon.append((instant, float(zone["t_max"]), float(marche), charge, t_amb, hum))
            while tampon and tampon[0][0] < instant - self.fenetre_s:
                tampon.popleft()
            valeurs = self.grandeurs(ident)
            if valeurs:
                self.compteur += 1
                sortie.append((f"sasi/{self.site.identifiant}/{ident}/grandeurs", {
                    "equipement": ident, "horodatage": instant, "source": "jumeau",
                    "id_message": f"virtuel-{ident}-{int(instant)}", "valeurs": valeurs}))
        return sortie

    # ------------------------------------------------------------ physique
    def grandeurs(self, ident):
        """Grandeurs de l'équipement au dernier instant reçu."""
        fiche = self.site.equipements[ident]
        tableau = np.array(self.tampons[ident], dtype=float)
        t, camera, marche, charge, t_amb, hum = tableau.T
        famille = fiche["famille"]
        normale = physique_plage.temperature_attendue(self.site, fiche, marche, charge, t_amb,
                                                       initial=camera[0])
        chaleur_feu = physique_plage.seuil_feu(fiche) - fiche["plage_haute"]
        severite = np.clip((camera - normale) / (1.15 * max(chaleur_feu, 1.0)), 0, 2)
        type_ = defaut_de(self.pannes.get(ident), famille)
        if type_ is None and severite[-1] >= SEUIL_SEVERITE:
            type_ = physique_plage.DEFAUTS[famille][0]
        defauts = [_Severite(type_, severite)] if type_ else []
        alea = np.random.default_rng([self.graine, len(self.tampons[ident]), int(t[-1]) % 100000])
        mesures, _, _ = physique_plage.simuler(self.site, fiche, t, marche, charge, t_amb, hum,
                                               defauts, [], alea, ambiance_de_zone=True)
        valeurs = {}
        for g in grandeurs_de(fiche):
            if g in mesures:
                valeurs[g] = round(float(mesures[g][-1]), 3)
        valeurs["temperature_thermique"] = round(float(camera[-1]), 2)
        # au-delà du critère d'inflammation : fumée et monoxyde de carbone, comme au jumeau
        depassement = camera[-1] - physique_plage.seuil_feu(fiche)
        if depassement > 0:
            if "fumee" in valeurs:
                valeurs["fumee"] = round(min(12.0, 0.5 + depassement / 4), 3)
            if "co" in valeurs:
                valeurs["co"] = round(valeurs["co"] + min(400.0, 20 + 4 * depassement), 3)
        return valeurs
