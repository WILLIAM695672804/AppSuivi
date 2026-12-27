"""Quel droit chaque appel exige-t-il ? (OWASP API1 et API5:2023)

La décision est prise ici, par le serveur, pour chaque appel. L'interface ne
fait que masquer les boutons inutiles : un visiteur qui appelle l'API à la main
rencontre la même règle.

Refus par défaut : une route modifiante absente de cette table est interdite.
Ajouter un service sans y déclarer son droit le rend donc inutilisable, ce qui
se voit tout de suite, plutôt qu'ouvert à tous, ce qui ne se voit pas.
"""

import re
import time

PUBLIC = "public"          # aucun compte requis
CONNECTE = "connecte"      # un compte, quel que soit son rôle

SENSIBLE = True           # identité à reconfirmer (phrase + code) juste avant

# (méthode, motif du chemin, droit, nom de l'action pour le journal d'audit[, sensible])
# La première règle qui correspond l'emporte : les plus précises d'abord.
REGLES = [
    ("GET", r"/api/sante", PUBLIC, None),
    ("GET", r"/api/etat", PUBLIC, None),
    ("POST", r"/api/session", PUBLIC, None),
    ("GET", r"/api/session", PUBLIC, None),
    ("DELETE", r"/api/session", PUBLIC, None),
    ("POST", r"/api/session/phrase", CONNECTE, "changer_sa_phrase"),
    # second facteur : le code se donne avant d'avoir une session
    ("POST", r"/api/session/code", PUBLIC, None),
    ("GET", r"/api/session/totp", CONNECTE, None),
    ("POST", r"/api/session/totp", CONNECTE, "activer_double_authentification"),
    ("POST", r"/api/session/confirmer", CONNECTE, "confirmer_identite"),
    # webhook des opérateurs : authentifié par un secret partagé, pas par un compte
    ("POST", r"/api/messages/entrant", PUBLIC, None),
    ("GET", r"/api/messages/whatsapp", PUBLIC, None),      # vérification par Meta
    ("GET", r"/api/messages/envois", "administrer", None),  # journal des envois, numéros masqués
    ("POST", r"/api/messages/whatsapp", PUBLIC, None),     # signé par Meta (HMAC)

    ("POST", r"/api/alertes/[^/]+/acquitter", "prendre_en_charge", "acquitter"),
    ("POST", r"/api/alertes/[^/]+/assigner", "assigner", "assigner"),
    ("POST", r"/api/alertes/[^/]+/cloturer", "cloturer", "cloturer"),
    ("POST", r"/api/alertes/[^/]+/intervention", "intervenir", "creer_intervention"),
    ("PATCH", r"/api/interventions/[^/]+", "intervenir", "modifier_intervention"),
    ("POST", r"/api/equipements/[^/]+/maintenance", "maintenance", "maintenance"),
    ("POST", r"/api/equipements/[^/]+/sommeil", "sommeil", "mise_en_sommeil"),
    ("DELETE", r"/api/equipements/[^/]+/sommeil", "sommeil", "fin_de_sommeil"),
    ("POST", r"/api/equipements/[^/]+/manque", "signaler", "signaler_manque"),
    ("POST", r"/api/permis-feu", "permis_feu", "ouvrir_permis_feu"),
    ("DELETE", r"/api/permis-feu/[^/]+", "permis_feu", "clore_permis_feu"),
    ("POST", r"/api/questions/[^/]+/reponse", "repondre_questions", "repondre_question"),
    ("POST", r"/api/assistant", "voir", "question_assistant"),
    ("POST", r"/api/sfpp/etiquettes", "signaler", "etiqueter_c0_c4"),

    ("POST", r"/api/modele/entrainer", "administrer", "entrainer"),
    ("POST", r"/api/modele/inspecter", "administrer", "inspecter"),
    ("POST", r"/api/modele/essai", "administrer", "essai"),
    ("POST", r"/api/modele/versions/[^/]+/en-service", "administrer", "mettre_en_service"),
    ("POST", r"/api/modele/seuils", "administrer", "calibrer_seuils"),
    ("PUT", r"/api/cameras/[^/]+/contours", "administrer", "enregistrer_contours"),

    ("GET", r"/api/utilisateurs", "comptes", None),
    ("POST", r"/api/utilisateurs", "comptes", "creer_compte", SENSIBLE),
    ("PATCH", r"/api/utilisateurs/[^/]+", "comptes", "modifier_compte", SENSIBLE),
    ("POST", r"/api/utilisateurs/[^/]+/phrase", "comptes", "reinitialiser_phrase", SENSIBLE),
    ("POST", r"/api/utilisateurs/[^/]+/double-authentification", "comptes",
     "reinitialiser_double_authentification", SENSIBLE),
    ("GET", r"/api/abonnements", "abonnements", None),
    ("PUT", r"/api/abonnements", "abonnements", "modifier_abonnements"),
    # Consulter le journal est une action journalisée (NIST 800-53 AU-9) ;
    # le super-administrateur le lit, mais personne ne peut l'écrire ni l'effacer.
    ("GET", r"/api/audit/export", "audit", "exporter_audit"),
    ("GET", r"/api/audit(/.*)?", "audit", None),

    # discussion avec l'IA (10B) : chacun ne voit que ses discussions
    ("GET", r"/api/discussions", "voir", None),
    ("POST", r"/api/discussions", "voir", "ouvrir_discussion"),
    ("GET", r"/api/discussions/etat", "voir", None),
    ("GET", r"/api/discussions/[^/]+/flux", "voir", None),
    ("GET", r"/api/discussions/[^/]+", "voir", None),
    ("POST", r"/api/discussions/[^/]+/messages", "voir", "question_a_l_ia"),
    ("POST", r"/api/discussions/[^/]+/interrompre", "voir", None),
    ("POST", r"/api/discussions/[^/]+/messages/[^/]+/avis", "voir", "avis_sur_reponse_ia"),
    # relais du LLM local : authentifié par jeton (SASI_RELAIS_JETON), pas par compte
    ("GET", r"/api/relais/travail", PUBLIC, None),
    ("POST", r"/api/relais/scenario", PUBLIC, None),
    # passerelle du jumeau Blender : jeton vérifié par la route elle-même
    ("GET", r"/api/passerelle/site", PUBLIC, None),
    ("GET", r"/api/passerelle/retours", PUBLIC, None),
    ("POST", r"/api/passerelle/messages", PUBLIC, None),
    # essais et présentation
    ("GET", r"/api/essais/mode", "voir", None),
    ("PUT", r"/api/essais/mode", "administrer", "changer_mode_essai"),
    ("GET", r"/api/essais/passerelle", "administrer", None),
    ("POST", r"/api/essais/reinitialiser", "administrer", "reinitialiser_donnees_essai",
     SENSIBLE),
    # banc d'essai : scénarios du jumeau joués depuis l'application
    ("GET", r"/api/banc", "banc_essai", None),
    ("GET", r"/api/banc/.*", "banc_essai", None),
    ("POST", r"/api/banc/apercu", "banc_essai", None),
    ("POST", r"/api/banc/scenarios", "banc_essai", "enregistrer_scenario_essai"),
    ("POST", r"/api/banc/generer", "banc_essai", "faire_rediger_scenario_essai"),
    ("POST", r"/api/banc/essais", "banc_essai", "lancer_essai"),
    ("POST", r"/api/banc/essai/arreter", "banc_essai", "arreter_essai"),
    ("GET", r"/api/relais/outils", PUBLIC, None),
    ("GET", r"/api/relais/site", PUBLIC, None),
    ("POST", r"/api/relais/outil", PUBLIC, None),
    ("POST", r"/api/relais/reponse", PUBLIC, None),
    ("POST", r"/api/relais/morceau", PUBLIC, None),

    # boîte noire : la décision de l'IA et son calcul ; lire une trace est journalisé
    ("GET", r"/api/boite-noire", "boite_noire", None),
    ("GET", r"/api/boite-noire/[^/]+", "boite_noire", "consulter_boite_noire"),

    # console du super-administrateur
    ("GET", r"/api/systeme/securite", "systeme", None),
    ("GET", r"/api/systeme/sante", "systeme", None),
    ("POST", r"/api/systeme/revue", "systeme", "revue_des_comptes", SENSIBLE),
    ("GET", r"/api/systeme/sessions", "sessions", None),
    ("DELETE", r"/api/systeme/sessions/[^/]+", "sessions", "fermer_session_distante"),
    ("GET", r"/api/systeme/journaux", "journaux_services", None),
    # journalisée par le serveur lui-même, une fois par 10 min et par service :
    # le suivi en direct relit toutes les 5 s et noierait le journal
    ("GET", r"/api/systeme/journaux/[^/]+", "journaux_services", None),
    ("GET", r"/api/systeme/reglages", "reglages_securite", None),
    ("PUT", r"/api/systeme/reglages", "reglages_securite", "modifier_reglages_securite",
     SENSIBLE),
]

_COMPILEES = [(r[0], re.compile(f"^{r[1]}/?$"), r[2], r[3], len(r) > 4 and r[4])
              for r in REGLES]

# Une session « inscription » (phrase juste, second facteur pas encore activé)
# n'ouvre que ces portes.
INSCRIPTION = {("GET", "/api/session"), ("DELETE", "/api/session"),
               ("GET", "/api/session/totp"), ("POST", "/api/session/totp")}

CONFIRMATION_REQUISE = "Confirmez votre identité pour cette action."


def _regle(methode, chemin):
    methode = methode.upper()
    for m, motif, droit, nom, sensible in _COMPILEES:
        if m == methode and motif.match(chemin):
            return droit, nom, sensible
    if methode in ("GET", "HEAD"):
        return "voir", None, False
    return None, None, False


def droit_requis(methode, chemin):
    """Renvoie (droit, action) ; droit None = refus, faute de règle.

    Toute lecture (GET) non répertoriée exige le droit « voir » ; toute autre
    méthode non répertoriée est refusée.
    """
    droit, nom, _ = _regle(methode, chemin)
    return droit, nom


def est_sensible(methode, chemin):
    return _regle(methode, chemin)[2]


def decider(methode, chemin, session, consultation_libre=False, instant=None):
    """Renvoie (code, message).

    200 si permis, 401 s'il faut un compte, 403 si le rôle l'interdit, 428 si
    l'action est sensible et l'identité n'a pas été reconfirmée récemment.
    """
    droit, _, sensible = _regle(methode, chemin)
    if droit == PUBLIC:
        return 200, None
    if droit is None:
        return 403, "Action non répertoriée : refusée par défaut."
    if session is None:
        if droit == "voir" and consultation_libre:
            return 200, None
        return 401, "Connexion requise."
    if session.get("etape", "complete") != "complete":
        if (methode.upper(), chemin.rstrip("/")) in INSCRIPTION:
            return 200, None
        return 403, "Activez d'abord la double authentification."
    if not (droit == CONNECTE or droit in session.get("droits", [])):
        return 403, "Votre rôle ne permet pas cette action."
    if sensible and session.get("confirme_jusqua", 0) < (instant or time.time()):
        return 428, CONFIRMATION_REQUISE
    return 200, None
