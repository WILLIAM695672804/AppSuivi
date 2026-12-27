"""Service des alertes : reçoit les changements de niveau, prévient les équipes.

    python -m alertes.service

Il écoute l'IA, tient la vie de chaque alerte (chapitre 7 du cahier technique) et
envoie les notifications et les SMS.
"""

import json
import os
import time

from alertes.moteur import MoteurAlertes
from ia import retours
from ia.site import Site

SUJET_NIVEAUX = "sasi/{site}/interne/niveaux"
SUJET_COMMANDES = "sasi/{site}/commandes"
SUJET_ALERTES = "sasi/{site}/alertes"
SUJET_ETATS = "sasi/{site}/niveaux"
SUJET_SUSPENSIONS = "sasi/{site}/suspensions"
SUJET_HORLOGE = "sasi/{site}/jumeau/horloge"
SUJET_REINITIALISER = "sasi/{site}/interne/reinitialiser"
# Un scénario du jumeau (banc d'essai, Blender) annonce son nom par l'horloge :
# tant qu'il dure, aucun SMS ni WhatsApp ne part, ils sont écrits au journal.
# Sans annonce de fin (Blender fermé brutalement), les envois reprennent seuls.
DUREE_MAX_ESSAI_S = 8 * 3600
PERIODE_CONTROLE_S = 30


class ServiceAlertes:
    def __init__(self, site, moteur=None, publier=None, depot=None, envoyer_sms=None,
                 registre_retours=None):
        self.site = site
        self.moteur = moteur or MoteurAlertes()
        self.publier = publier or (lambda sujet, message: None)
        self.depot = depot
        # envoyer_sms(destinataire_logique, texte, alerte=…, zone=…) ; voir alertes/expedition.py
        self._expedier = envoyer_sms or (lambda destinataire, texte, **_: True)
        self.envoyer_sms = self._envoyer_ou_retenir
        self.essai = None                 # {"scenario", "jusqu_a"} pendant un scénario du jumeau
        self.niveaux = {equipement: "normal" for equipement in site.liste()}
        # Ce que les équipes constatent redescend vers l'IA : une alerte clôturée
        # « non justifiée » devient une période de fonctionnement normal à apprendre.
        self.retours = registre_retours if registre_retours is not None else retours.Registre(site)

    def reinitialiser(self):
        """Remise à zéro des essais, commandée depuis l'administration."""
        self.moteur.reinitialiser_alertes()
        self.niveaux = {equipement: "normal" for equipement in self.site.liste()}
        self.essai = None
        self.publier(SUJET_ETATS.format(site=self.site.identifiant),
                     json.dumps({"niveaux": self.niveaux}))

    def traiter_horloge(self, fiche, maintenant=None):
        """Début ou fin d'un scénario du jumeau : les messages sont retenus entre les deux."""
        maintenant = maintenant if maintenant is not None else time.time()
        scenario = fiche.get("scenario") if isinstance(fiche, dict) else None
        if scenario:
            self.essai = {"scenario": str(scenario)[:64],
                          "jusqu_a": maintenant + DUREE_MAX_ESSAI_S}
            print(f"Scénario du jumeau « {scenario} » : SMS et WhatsApp retenus", flush=True)
        elif self.essai:
            print(f"Fin du scénario « {self.essai['scenario']} » : envois rétablis", flush=True)
            self.essai = None

    def _envoyer_ou_retenir(self, destinataire, texte, **details):
        if self.essai and time.time() < self.essai["jusqu_a"]:
            from alertes.expedition import JOURNAL_MESSAGES
            ligne = (f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} [essai "
                     f"{self.essai['scenario']}, non envoyé] {destinataire} : {texte}")
            print(ligne, flush=True)
            try:
                JOURNAL_MESSAGES.parent.mkdir(parents=True, exist_ok=True)
                with JOURNAL_MESSAGES.open("a", encoding="utf-8") as fichier:
                    fichier.write(ligne + "\n")
            except OSError:
                pass
            from alertes.expedition import consigner_envoi, motif_du_texte
            alerte = details.get("alerte") or {}
            consigner_envoi({"alerte": alerte.get("id"), "motif": motif_du_texte(texte),
                             "destinataire": destinataire, "niveau": details.get("niveau"),
                             "canal": None, "resultat": f"retenu (essai {self.essai['scenario']})"})
            return True
        self.essai = None
        return self._expedier(destinataire, texte, **details)

    def traiter_niveau(self, fiche):
        """Reçoit un changement de niveau venant de l'IA."""
        equipement = fiche["equipement"]
        niveau = fiche["niveau"]
        self.niveaux[equipement] = niveau
        explication = {"raison": fiche.get("raison"), "action": fiche.get("action"),
                       "facteurs": fiche.get("facteurs", []),
                       "t_mesuree": fiche.get("t_mesuree"),
                       "t_attendue": fiche.get("t_attendue"),
                       "score": fiche.get("score"),
                       "risque": fiche.get("risque"),
                       "risque_horizon_min": fiche.get("risque_horizon_min"),
                       "risque_minutes_avant_seuil": fiche.get("risque_minutes_avant_seuil"),
                       "risque_seuil": fiche.get("risque_seuil"),
                       "risque_raison": fiche.get("risque_raison"),
                       # cause probable (I-02), norme NETA (I-03), fiabilité (I-06)
                       "cause": fiche.get("cause"),
                       "cause_probabilite": fiche.get("cause_probabilite"),
                       "causes": fiche.get("causes"),
                       "action_cause": fiche.get("action_cause"),
                       "neta": fiche.get("neta"),
                       "mesure_fiable": fiche.get("mesure_fiable", True),
                       "fiabilite": fiche.get("fiabilite")}

        envois = self.moteur.signaler(equipement, niveau, fiche.get("secondes", time.time()),
                                      explication,
                                      seuil_fixe_depasse=fiche.get("seuil_fixe") == "urgence")
        self._diffuser(equipement, envois, explication)
        return envois

    def _conserver(self, quoi, action):
        """Écrit en base sans jamais bloquer l'alerte.

        Une base indisponible, une colonne qui change, un horodatage inattendu :
        rien de tout cela ne doit empêcher de prévenir une équipe. On note
        l'incident et on continue.
        """
        if not self.depot:
            return False
        try:
            action()
            return True
        except Exception as souci:
            print(f"Base : {quoi} non enregistré ({type(souci).__name__} : {souci})",
                  flush=True)
            return False

    def _diffuser(self, equipement, envois, explication):
        alerte = self.moteur.ouvertes.get(equipement)
        if alerte is not None:
            resume = alerte.resume()
            self.publier(SUJET_ALERTES.format(site=self.site.identifiant),
                         json.dumps(resume))
            self._conserver("alerte", lambda: self.depot.enregistrer_alerte(
                {**resume, "debut": resume["debut"]}, explication))
        self.publier(SUJET_ETATS.format(site=self.site.identifiant),
                     json.dumps({"niveaux": self.niveaux}))
        for envoi in envois:
            if envoi["canal"] == "sms" and envoi.get("motif") == "inondation":
                envoi["reussie"] = bool(self.envoyer_sms(envoi["destinataire"], (
                    "SASI INONDATION D'ALERTES — plus de 10 alertes en 10 minutes. "
                    "Consultez la liste des alertes ; les SMS individuels sont suspendus, "
                    "sauf urgence."), niveau="urgence", zone=None))
            elif envoi["canal"] == "sms":
                texte = self._texte_sms(equipement, explication)
                envoi["reussie"] = bool(self.envoyer_sms(
                    envoi["destinataire"], texte, alerte=alerte.resume() if alerte else None,
                    zone=self.site.zone(equipement) if equipement in self.site.equipements
                    else None))
            self._conserver("notification", lambda: self.depot.enregistrer_alerte_technique(
                {"type": "notification", "message": json.dumps(envoi),
                 "horodatage": None, "camera": None}))

    def _texte_sms(self, equipement, explication):
        """Message court : niveau, équipement, écart, et comment prendre en charge (A-04)."""
        from alertes.expedition import texte_alerte
        alerte = self.moteur.ouvertes.get(equipement)
        nom = self.site.nom_equipement(equipement)
        if alerte is None:
            return f"SASI ALERTE — {nom} ({equipement})."
        return texte_alerte(alerte.resume(), nom, os.environ.get("SASI_ADRESSE_PUBLIQUE", ""))

    # ---------- commandes venues de l'application ----------
    def traiter_commande(self, fiche):
        """Applique une action demandée par l'application (chapitre 7 du cahier technique).

        fiche : {action, equipement, par, a_qui, constat, justifiee}
        Renvoie l'alerte modifiée, ou None si la commande ne s'applique pas.
        """
        action = fiche.get("action")
        equipement = fiche.get("equipement")
        maintenant = fiche.get("secondes", time.time())
        par = fiche.get("par", "inconnu")

        if action == "acquitter":
            alerte = self.moteur.acquitter(equipement, maintenant, par)
        elif action == "assigner":
            alerte = self.moteur.assigner(equipement, maintenant, par, fiche.get("a_qui"))
        elif action == "cloturer":
            try:
                alerte = self.moteur.cloturer(equipement, maintenant, par,
                                              fiche.get("constat"), fiche.get("justifiee"),
                                              fiche.get("cause_constatee"))
            except ValueError as erreur:
                self.publier(SUJET_ALERTES.format(site=self.site.identifiant),
                             json.dumps({"erreur": str(erreur), "equipement": equipement}))
                return None
        elif action in ("maintenance", "sommeil", "permis_feu", "lever"):
            self._suspendre(action, fiche, maintenant, par)
            return None
        else:
            return None

        if alerte is None:
            return None

        if action == "cloturer":
            self._enregistrer_retour(alerte, fiche)

        resume = alerte.resume()
        self.publier(SUJET_ALERTES.format(site=self.site.identifiant), json.dumps(resume))
        self._conserver("alerte", lambda: self.depot.enregistrer_alerte(
            resume, alerte.explication))
        self._conserver("événement", lambda: self.depot.enregistrer_evenement(
            alerte.identifiant, alerte.evenements[-1]))
        if action == "cloturer":
            self._conserver("intervention",
                            lambda: self.depot.enregistrer_intervention(alerte))
        return alerte

    def _suspendre(self, action, fiche, maintenant, par):
        """Maintenance, mise en sommeil, permis de feu, levée (A-02, A-12)."""
        try:
            if action == "lever":
                self.moteur.lever(fiche.get("reference") or fiche.get("equipement"),
                                  maintenant, par)
            elif action == "maintenance" and not fiche.get("en_maintenance", True):
                self.moteur.mettre_en_maintenance(fiche["equipement"], False, maintenant, par)
            else:
                equipements = fiche.get("equipements") or [fiche.get("equipement")]
                self.moteur.suspendre(equipements, action, maintenant, par,
                                      fiche.get("motif") or "Maintenance",
                                      fiche.get("duree_s"), fiche.get("reference"))
        except ValueError as erreur:
            self.publier(SUJET_ALERTES.format(site=self.site.identifiant),
                         json.dumps({"erreur": str(erreur), "equipement": fiche.get("equipement")}))
        self.publier_suspensions(maintenant)
        for equipement in (fiche.get("equipements") or [fiche.get("equipement")]):
            alerte = self.moteur.ouvertes.get(equipement)
            if alerte is not None:
                self.publier(SUJET_ALERTES.format(site=self.site.identifiant),
                             json.dumps(alerte.resume()))

    def publier_suspensions(self, maintenant=None):
        maintenant = time.time() if maintenant is None else maintenant
        self.publier(SUJET_SUSPENSIONS.format(site=self.site.identifiant), json.dumps({
            "actives": self.moteur.suspensions_actives(maintenant),
            "journal": self.moteur.journal_suspensions[-200:],
            "inondation": self.moteur.inondation}))

    def _enregistrer_retour(self, alerte, fiche):
        """Transforme la réponse « alerte justifiée ? » en leçon pour l'IA."""
        if self.retours is None:
            return None
        motif = fiche.get("constat") or "Sans compte rendu"
        par = fiche.get("par", "inconnu")
        debut, fin = alerte.debut, alerte.fin or fiche.get("secondes", time.time())
        try:
            if fiche.get("justifiee"):
                return self.retours.ajouter_confirme(alerte.equipement, debut, fin,
                                                     motif, par, alerte.identifiant,
                                                     fiche.get("cause_constatee"))
            return self.retours.ajouter_fausse_alerte(alerte.equipement, debut, fin,
                                                      motif, par, alerte.identifiant)
        except (ValueError, OSError) as souci:      # un retour raté ne bloque pas la clôture
            print(f"Retour non enregistré : {souci}")
            return None

    def controler(self, maintenant=None):
        maintenant = maintenant if maintenant is not None else time.time()
        avant = len(self.moteur.suspensions)
        inondation = self.moteur.inondation
        envois = self.moteur.controler(maintenant)
        if len(self.moteur.suspensions) != avant or self.moteur.inondation is not inondation:
            self.publier_suspensions(maintenant)       # échéance ou fin d'inondation
        for envoi in envois:
            if envoi["canal"] == "sms":
                alerte = next((a for a in self.moteur.ouvertes.values()
                               if a.identifiant == envoi["alerte"]), None)
                nom = self.site.nom_equipement(alerte.equipement) if alerte else ""
                texte = (f"SASI RELANCE — {envoi['alerte']} {nom} non pris en charge. "
                         f"Répondez OK {envoi['alerte']} pour le prendre en charge.")
                envoi["reussie"] = bool(self.envoyer_sms(
                    envoi["destinataire"], texte, alerte=alerte.resume() if alerte else None,
                    zone=self.site.zone(alerte.equipement) if alerte else None))
        return envois


def principal():
    import messagerie

    site = Site.charger(os.environ.get("SASI_SITE", "brasserie"))

    depot = None
    if os.environ.get("SASI_BASE"):
        from connecteur.depot import Depot
        depot = Depot(os.environ["SASI_BASE"])

    # La numérotation reprend après la dernière alerte connue de la base.
    premier = 1
    if depot:
        try:
            premier = depot.dernier_numero_alerte() + 1
            if premier > 1:
                print(f"Numérotation reprise à A-{premier:04d}")
        except Exception as souci:
            print(f"Base : dernier numéro illisible ({souci}), reprise à A-0001")

    client = messagerie.client("sasi-alertes")
    service = ServiceAlertes(site, moteur=MoteurAlertes(premier_numero=premier),
                             depot=depot,
                             publier=lambda sujet, msg: client.publish(sujet, msg, qos=1),
                             envoyer_sms=expediteur_du_site().envoyer_en_arriere_plan)
    print(f"Retours du terrain : {service.retours.resume()['total']} déjà enregistrés")

    def a_la_connexion(client, donnees, drapeaux, code, proprietes=None):
        client.subscribe(SUJET_NIVEAUX.format(site=site.identifiant), qos=1)
        client.subscribe(SUJET_COMMANDES.format(site=site.identifiant), qos=1)
        client.subscribe(SUJET_HORLOGE.format(site=site.identifiant), qos=1)
        client.subscribe(SUJET_REINITIALISER.format(site=site.identifiant), qos=1)
        print(f"Service des alertes prêt — site {site.identifiant}, "
              f"serveur {messagerie.resume()}")

    def a_la_reception(client, donnees, message):
        fiche = json.loads(message.payload)
        if message.topic.endswith("/commandes"):
            service.traiter_commande(fiche)
        elif message.topic.endswith("/jumeau/horloge"):
            service.traiter_horloge(fiche)
        elif message.topic.endswith("/interne/reinitialiser"):
            service.reinitialiser()
            client.publish(f"sasi/{site.identifiant}/interne/reinitialise",
                           json.dumps({"service": "alertes", "id": fiche.get("id")}), qos=1)
            print("Remise à zéro des essais : alertes effacées, numérotation reprise", flush=True)
        else:
            service.traiter_niveau(fiche)

    client.on_connect = a_la_connexion
    client.on_message = a_la_reception
    messagerie.connecter(client)

    client.loop_start()
    try:
        while True:
            service.controler()
            time.sleep(PERIODE_CONTROLE_S)
    finally:
        client.loop_stop()


def expediteur_du_site():
    """Expéditeur réel : abonnements et comptes relus à chaque envoi, image figée jointe.

    Les fichiers sont relus à chaque message : un abonnement modifié dans
    l'application vaut dès l'alerte suivante, sans redémarrer le service.
    """
    from pathlib import Path

    from alertes.abonnements import RegistreAbonnements, destinataires
    from alertes.expedition import Expediteur
    from api.comptes import Comptes

    captures = Path(os.environ.get("SASI_PREUVES", Path(__file__).resolve().parents[1]
                                   / "preuves")) / "captures"

    def annuaire(destinataire, niveau, zone):
        return destinataires(destinataire, niveau, zone, RegistreAbonnements().tous(), Comptes())

    def image_de(identifiant):
        chemin = captures / f"{identifiant}.png"
        return chemin.read_bytes() if identifiant and chemin.exists() else None

    return Expediteur(annuaire, image_de=image_de)


if __name__ == "__main__":
    principal()
