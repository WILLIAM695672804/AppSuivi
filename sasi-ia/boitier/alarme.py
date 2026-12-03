"""Alarme vocale sur place, en français puis en anglais (A-09).

Déclenchée par le boîtier, elle ne dépend ni d'internet ni du serveur central :
c'est elle qui prévient l'atelier pendant un délestage ou une coupure du réseau.

    SASI_ALARME_COMMANDE   commande de synthèse ou de lecture, {texte} remplacé
                           ex. : espeak-ng -v fr+f3 -s 140 {texte}
    SASI_SIRENE_COMMANDE   commande de la sirène ou du voyant (relais GPIO), sans texte
                           ex. : gpioset gpiochip0 17=1

Sans réglage, l'annonce est seulement écrite dans le journal : rien ne sonne
sur un poste de développement. La commande est lancée sans interpréteur de
commandes (pas de shell) : un nom d'équipement ne peut rien y injecter.

Règles d'annonce :
  - inspection : une annonce, répétée toutes les 10 minutes tant qu'elle dure ;
  - urgence : annonce immédiate et sirène, répétée toutes les 2 minutes ;
  - retour à la normale : une annonce de fin, sirène coupée.
"""

import os
import shlex
import subprocess
import time

REPETITION_S = {"inspection": 600, "urgence": 120}
NIVEAUX_ANNONCES = ("inspection", "urgence")

TEXTES = {
    "fr": {
        "inspection": "Attention. Alerte inspection. {nom}, zone {zone}. "
                      "Un technicien doit aller vérifier l'équipement.",
        "urgence": "Attention. Alerte urgence. {nom}, zone {zone}. "
                   "Prévenez le responsable sécurité et éloignez le personnel si nécessaire.",
        "fin": "Fin d'alerte. {nom}, zone {zone}, est revenu à la normale.",
    },
    "en": {
        "inspection": "Warning. Inspection alert. Equipment {identifiant}, zone {zone}. "
                      "A technician must check the equipment.",
        "urgence": "Warning. Emergency alert. Equipment {identifiant}, zone {zone}. "
                   "Inform the safety manager and move staff away if needed.",
        "fin": "Alert over. Equipment {identifiant}, zone {zone}, is back to normal.",
    },
}


def textes(niveau, nom, identifiant, zone, langues=("fr", "en")):
    cle = niveau if niveau in NIVEAUX_ANNONCES else "fin"
    return [TEXTES[langue][cle].format(nom=nom, identifiant=identifiant.replace("-", " "),
                                       zone=zone) for langue in langues]


def _executer(modele, texte=None):
    morceaux = shlex.split(modele)
    if texte is not None:
        morceaux = [texte if m == "{texte}" else m for m in morceaux]
    subprocess.run(morceaux, timeout=60, check=False, capture_output=True)


class AlarmeVocale:
    def __init__(self, commande=None, sirene=None, journal=print, horloge=time.time,
                 executer=_executer):
        self.commande = commande if commande is not None else os.environ.get(
            "SASI_ALARME_COMMANDE", "")
        self.sirene = sirene if sirene is not None else os.environ.get("SASI_SIRENE_COMMANDE", "")
        self.journal = journal
        self.horloge = horloge
        self.executer = executer
        self.actives = {}            # equipement -> {niveau, derniere}
        self.annonces = []           # trace, pour les tests et le diagnostic

    def _annoncer(self, phrases, sirene=False):
        for phrase in phrases:
            self.annonces.append(phrase)
            self.journal(f"[alarme] {phrase}")
            if self.commande:
                try:
                    self.executer(self.commande, phrase)
                except (OSError, subprocess.SubprocessError) as souci:
                    self.journal(f"[alarme] haut-parleur indisponible : {souci}")
        if sirene and self.sirene:
            try:
                self.executer(self.sirene)
            except (OSError, subprocess.SubprocessError) as souci:
                self.journal(f"[alarme] sirène indisponible : {souci}")

    def niveau(self, equipement, niveau, nom, zone):
        """À chaque changement de niveau d'un équipement."""
        maintenant = self.horloge()
        if niveau in NIVEAUX_ANNONCES:
            self.actives[equipement] = {"niveau": niveau, "derniere": maintenant,
                                        "nom": nom, "zone": zone}
            self._annoncer(textes(niveau, nom, equipement, zone), sirene=niveau == "urgence")
        elif equipement in self.actives:
            del self.actives[equipement]
            self._annoncer(textes("fin", nom, equipement, zone))

    def repeter(self):
        """À appeler régulièrement : rappelle les alertes encore actives."""
        maintenant = self.horloge()
        for equipement, fiche in self.actives.items():
            if maintenant - fiche["derniere"] >= REPETITION_S[fiche["niveau"]]:
                fiche["derniere"] = maintenant
                self._annoncer(textes(fiche["niveau"], fiche["nom"], equipement, fiche["zone"]),
                               sirene=fiche["niveau"] == "urgence")
