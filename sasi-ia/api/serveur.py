"""Serveur de l'application (cahier des charges technique, chapitre 8).

    uvicorn api.serveur:app --host 0.0.0.0 --port 8000

Rôle : fournir les données à l'interface, transmettre les actions des équipes au
service des alertes, et diffuser les changements en direct.

Qui décide de quoi :
  - le service des alertes tient l'état des alertes (création, escalade, clôture) ;
  - ce serveur en garde une copie pour répondre vite, et lui transmet les actions
    par le serveur de messages ;
  - la base de données conserve l'historique.

La documentation des services est produite automatiquement à l'adresse /docs.
"""

import asyncio
import json
import os
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from api import autorisation
from api.audit import JournalAudit
from api import systeme as module_systeme
from api import totp as module_totp
from api.comptes import (Comptes, Defis, LimiteurTentatives, ROLES, ROLES_PRIVILEGIES,
                         double_authentification_active,
                         Sessions)
from api.registre import Registre, reduire
from ia.site import Site

RACINE = Path(__file__).resolve().parents[1]
WEB = RACINE / "frontend" / "dist"
WEB_SIMPLE = RACINE / "web"

# Le nom du fichier de site (« brasserie ») et son identifiant (« SIM01 ») sont
# deux choses différentes : on garde le premier pour tout rechargement.
NOM_SITE = os.environ.get("SASI_SITE", "brasserie")
SITE = Site.charger(NOM_SITE)
ADRESSE_BASE = os.environ.get("SASI_BASE")
ADRESSE_MQTT = os.environ.get("SASI_MQTT")

SUJET_ALERTES = f"sasi/{SITE.identifiant}/alertes"
SUJET_NIVEAUX = f"sasi/{SITE.identifiant}/niveaux"
SUJET_COMMANDES = f"sasi/{SITE.identifiant}/commandes"
SUJET_TECHNIQUE = f"sasi/{SITE.identifiant}/interne/alertes_techniques"
SUJET_JUGEMENTS = f"sasi/{SITE.identifiant}/interne/jugements"
SUJET_TRACES = f"sasi/{SITE.identifiant}/interne/traces"


REGISTRE = Registre(SITE)
from api.contours import RegistreContours  # noqa: E402
CONTOURS = RegistreContours(SITE)
ABONNES = set()
BOUCLE = None
CLIENT_MQTT = None

# ---------------------------------------------------------------- preuves (A-03, A-11)
# Captures thermiques et rapports d'incident figés : hors de Git, dans un volume.
PREUVES = Path(os.environ.get("SASI_PREUVES", RACINE / "preuves"))
CAPTURES = PREUVES / "captures"
RAPPORTS_INCIDENT = PREUVES / "rapports"
# Minimisation (loi n° 2024/017) : une capture n'est gardée que ce temps.
CONSERVATION_CAPTURES_J = int(os.environ.get("SASI_CAPTURES_JOURS", "90"))
FRAICHEUR_IMAGE_S = 120
SUJET_IMAGES = f"sasi/{SITE.identifiant}/+/image"

# ---------------------------------------------------------------- sécurité (A-06)
COMPTES = Comptes()
SESSIONS = Sessions()
DEFIS = Defis()
LIMITEUR = LimiteurTentatives()
AUDIT = JournalAudit()
REGLAGES = module_systeme.Reglages(COMPTES.dossier)
DEMARRE_LE = time.time()
COOKIE = "sasi_session"
# Le cookie n'est envoyé qu'en HTTPS. Chrome et Firefox acceptent « Secure » sur
# http://localhost ; seuls les tests, en http://testserver, le désactivent.
COOKIE_SECURISE = os.environ.get("SASI_COOKIE_SECURE", "1") != "0"
# Consultation sans compte : les écrans se lisent, mais toute action reste
# attachée à un compte. Désactivée par défaut.
CONSULTATION_LIBRE = os.environ.get("SASI_CONSULTATION_LIBRE", "0") == "1"
# Derrière le frontal Caddy, l'adresse du client arrive dans X-Forwarded-For.
PROXY_DE_CONFIANCE = os.environ.get("SASI_PROXY_DE_CONFIANCE", "0") == "1"

EN_TETES_SECURITE = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; img-src 'self' data: blob:; "
        "connect-src 'self' ws: wss:; frame-ancestors 'none'; base-uri 'self'; "
        "form-action 'self'"),
}


# ---------------------------------------------------------------- données reçues
# « par » n'est plus cru sur parole : le serveur prend le nom du compte connecté.
# Le champ reste accepté pour ne pas casser les anciens clients, et ignoré.
class Acquittement(BaseModel):
    par: str = ""


class Assignation(BaseModel):
    par: str = ""
    a_qui: str = Field(max_length=80)


class Cloture(BaseModel):
    par: str = ""
    constat: str = Field(max_length=4000)
    travaux: str = Field("", max_length=4000)
    justifiee: bool
    # cause constatée sur place, choisie dans la bibliothèque (I-02)
    cause_constatee: str = Field("", max_length=60)
    # clore l'alerte alors qu'un bon d'intervention reste ouvert : il faut le dire (A-05)
    bon_ouvert_assume: bool = False


class ReponseQuestion(BaseModel):
    reponse: str = Field(max_length=20)


class NouvelleEtiquette(BaseModel):
    equipement: str = Field(max_length=40)
    debut: float
    fin: float
    classe: str = Field(pattern=r"^C[0-4]$")
    origine: str = Field("operateur", max_length=20)
    scenario: str | None = Field(None, max_length=40)
    alerte: str | None = Field(None, max_length=20)
    commentaire: str = Field("", max_length=1000)


class NouveauBon(BaseModel):
    assigne_a: str = Field("", max_length=80)
    consigne: str = Field("", max_length=2000)


class Abonnement(BaseModel):
    utilisateur: str = Field(max_length=40)
    zone: int | None = None
    niveau_min: str = Field("surveillance", max_length=20)
    heure_debut: int = Field(0, ge=0, le=24)
    heure_fin: int = Field(24, ge=0, le=24)
    ordre: int = Field(1, ge=1, le=3)
    canaux: list[str] = Field(default_factory=lambda: ["sms"], max_length=2)


class QuestionAssistant(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    equipement: str | None = Field(None, max_length=40)


class MessageEntrant(BaseModel):
    """Réponse reçue d'un opérateur ou d'un agrégateur : « OK A-0012 »."""
    de: str = Field(max_length=30)
    texte: str = Field(max_length=500)


class ModificationBon(BaseModel):
    statut: str | None = Field(None, max_length=20)
    assigne_a: str | None = Field(None, max_length=80)
    travaux: str | None = Field(None, max_length=4000)
    pieces: str | None = Field(None, max_length=2000)
    duree_min: float | None = Field(None, ge=0, le=10000)


class DemandeEntrainement(BaseModel):
    par: str = ""
    lot_normal: str = Field("A", max_length=4)
    lot_essai: str = Field("B", max_length=4)


class MiseEnService(BaseModel):
    par: str = ""


class DemandeConnexion(BaseModel):
    identifiant: str = Field(max_length=40)
    phrase: str = Field(max_length=128)


class NouveauCompte(BaseModel):
    identifiant: str = Field(max_length=40)
    nom: str = Field(max_length=80)
    role: str = Field(max_length=20)
    telephone: str = Field("", max_length=20)
    phrase: str = Field(max_length=128)


class ModificationCompte(BaseModel):
    nom: str | None = Field(None, max_length=80)
    role: str | None = Field(None, max_length=20)
    telephone: str | None = Field(None, max_length=20)
    actif: bool | None = None


class DemandeSuspension(BaseModel):
    """Mise en sommeil ou maintenance : motif obligatoire, durée bornée par le moteur."""
    motif: str = Field(min_length=3, max_length=500)
    duree_min: float = Field(240, gt=0, le=7 * 24 * 60)


class DemandePermisFeu(BaseModel):
    """Travaux par points chauds : soudure, découpage, meulage (A-12)."""
    equipements: list[str] = Field(min_length=1, max_length=50)
    motif: str = Field(min_length=3, max_length=500)
    responsable: str = Field("", max_length=80)
    duree_min: float = Field(240, gt=0, le=12 * 60)


class NouvellePhrase(BaseModel):
    phrase: str = Field(max_length=128)
    ancienne: str = Field("", max_length=128)


class DemandeCode(BaseModel):
    defi: str = Field(max_length=100)
    code: str = Field(max_length=20)


class CodeSeul(BaseModel):
    code: str = Field(max_length=20)


class DemandeConfirmation(BaseModel):
    phrase: str = Field(max_length=128)
    code: str = Field(max_length=20)


class DemandeRevue(BaseModel):
    remarque: str = Field("", max_length=500)


class DemandeReglages(BaseModel):
    reglages: dict[str, int]


class DemandeEssai(BaseModel):
    """Une situation soumise à l'IA, pour voir comment elle réagit."""
    equipement: str
    situation: str = "montee"
    vitesse: float = 1.0
    duree: float = 40.0


class SignalementManque(BaseModel):
    """Un échauffement réel que l'IA n'a pas signalé, déclaré après coup."""
    par: str = ""
    debut: float                 # secondes depuis 1970
    fin: float
    motif: str = Field(max_length=2000)


# ---------------------------------------------------------------- temps réel
async def diffuser(message):
    """Envoie un message à toutes les interfaces ouvertes."""
    morts = []
    for connexion in ABONNES:
        try:
            await connexion.send_text(json.dumps(message))
        except Exception:
            morts.append(connexion)
    for connexion in morts:
        ABONNES.discard(connexion)


def _diffuser_depuis_mqtt(message):
    if BOUCLE is not None:
        asyncio.run_coroutine_threadsafe(diffuser(message), BOUCLE)


def sur_message_mqtt(client, donnees, message):
    """Reçoit les niveaux, les alertes et les alertes techniques."""
    if message.topic == SUJET_TRACES:
        sceller_trace(message.payload)
        return
    if message.topic == SUJET_REINITIALISE:
        try:
            fiche = json.loads(message.payload)
            ACCUSES.setdefault(fiche.get("id"), set()).add(fiche.get("service"))
        except (ValueError, TypeError, AttributeError):
            pass
        return
    if message.topic in (SUJET_ALERTES, SUJET_NIVEAUX):
        # l'avis de SASI redescend vers le jumeau Blender d'une présentation
        _passerelle().noter_retour(message.topic, message.payload)
    sortie = REGISTRE.appliquer(message.topic, message.payload)
    if sortie:
        _diffuser_depuis_mqtt(sortie)


def sceller_trace(charge):
    """Boîte noire : l'empreinte de chaque décision entre au journal d'audit chaîné.

    Une trace modifiée après coup ne correspond plus à son scellé : la preuve tient
    même si le fichier des traces est touché.
    """
    try:
        fiche = json.loads(charge)
        AUDIT.ajouter("trace_decision", utilisateur="ia", cible=fiche["id"],
                      details={"empreinte": fiche["empreinte"], "moteur": fiche.get("moteur"),
                               "equipement": fiche.get("equipement"),
                               "niveau": f"{fiche.get('niveau_precedent')} → {fiche.get('niveau')}"})
    except (ValueError, KeyError, TypeError) as souci:
        print(f"Trace non scellée : {souci}", flush=True)


def publier_commande(action, equipement, **details):
    """Transmet une action au service des alertes.

    Sans serveur de messages, elle est appliquée localement pour que
    l'application reste utilisable en démonstration.
    """
    fiche = REGISTRE.commande(action, equipement, **details)
    if CLIENT_MQTT is not None and REGISTRE.connecte:
        CLIENT_MQTT.publish(SUJET_COMMANDES, json.dumps(fiche), qos=1)
        return None
    return REGISTRE.appliquer_localement(fiche)


@asynccontextmanager
async def cycle_de_vie(app):
    """Ouvre la liaison avec le serveur de messages et relit la base au démarrage."""
    global BOUCLE, CLIENT_MQTT
    BOUCLE = asyncio.get_running_loop()

    if ADRESSE_BASE:
        try:
            from connecteur.depot import Depot
            depot = Depot(ADRESSE_BASE)
            for fiche in depot.lire_alertes():
                fiche["debut"] = fiche["debut"].timestamp() if fiche.get("debut") else None
                fiche["fin"] = fiche["fin"].timestamp() if fiche.get("fin") else None
                REGISTRE.appliquer(SUJET_ALERTES, fiche)
            depot.fermer()
            print(f"Base relue : {len(REGISTRE.alertes)} alertes")
        except Exception as erreur:
            print(f"Base injoignable : {erreur}")

    if ADRESSE_MQTT:
        try:
            import messagerie
            CLIENT_MQTT = messagerie.client("sasi-api")
            CLIENT_MQTT.on_message = sur_message_mqtt
            messagerie.connecter(CLIENT_MQTT)
            for sujet in (SUJET_NIVEAUX, SUJET_ALERTES, SUJET_TECHNIQUE, SUJET_JUGEMENTS,
                          SUJET_TRACES, SUJET_REINITIALISE,
                          f"sasi/{SITE.identifiant}/suspensions", SUJET_IMAGES,
                          f"sasi/{SITE.identifiant}/+/risque"):
                CLIENT_MQTT.subscribe(sujet, qos=1)
            CLIENT_MQTT.loop_start()
            REGISTRE.connecte = True
            print(f"Serveur de messages : {messagerie.resume()}")
        except Exception as erreur:              # l'application reste consultable
            print(f"Serveur de messages injoignable : {erreur}")

    yield

    if CLIENT_MQTT:
        CLIENT_MQTT.loop_stop()


app = FastAPI(title="SASI — application de surveillance", lifespan=cycle_de_vie)


# ---------------------------------------------------------------- garde (A-06)
def adresse_client(requete):
    if PROXY_DE_CONFIANCE:
        transmise = requete.headers.get("x-forwarded-for", "")
        if transmise:
            return transmise.split(",")[0].strip()
    return requete.client.host if requete.client else None


def session_de(requete):
    return SESSIONS.lire(requete.cookies.get(COOKIE))


def auteur(requete):
    """Nom affiché de la personne connectée : seul « par » que le serveur croit."""
    session = getattr(requete.state, "session", None)
    return session["nom"] if session else "visiteur"


def _origine_etrangere(requete):
    """Contre la falsification de requête : une écriture doit venir de notre page.

    Le cookie « SameSite=Strict » suffit dans les navigateurs récents ; ce
    contrôle couvre les autres. Sans en-tête Origin (outil en ligne de
    commande), rien n'est refusé ici : le cookie reste exigé.
    """
    origine = requete.headers.get("origin")
    if not origine:
        return False
    hote = requete.headers.get("x-forwarded-host") if PROXY_DE_CONFIANCE else None
    hote = hote or requete.headers.get("host", "")
    return origine.split("://", 1)[-1].rstrip("/") != hote


@app.middleware("http")
async def garde(requete: Request, suite):
    chemin = requete.url.path
    requete.state.session = None
    if chemin.startswith("/api/"):
        methode = requete.method
        if methode not in ("GET", "HEAD", "OPTIONS") and _origine_etrangere(requete):
            reponse = JSONResponse({"detail": "Origine refusée."}, status_code=403)
        else:
            session = session_de(requete)
            requete.state.session = session
            code, message = autorisation.decider(methode, chemin, session, CONSULTATION_LIBRE)
            if code != 200:
                corps = {"detail": message}
                if code == 428:
                    corps["confirmation_requise"] = True
                reponse = JSONResponse(corps, status_code=code)
            else:
                reponse = await suite(requete)
            _auditer(requete, methode, chemin, session, reponse.status_code)
    else:
        reponse = await suite(requete)
    for nom, valeur in EN_TETES_SECURITE.items():
        reponse.headers.setdefault(nom, valeur)
    if chemin.startswith("/api/"):
        reponse.headers.setdefault("Cache-Control", "no-store")
    return reponse


def _auditer(requete, methode, chemin, session, code):
    """Toute action modifiante entre au journal, réussie ou refusée."""
    _, action = autorisation.droit_requis(methode, chemin)
    if action is None and not (code in (401, 403) and methode not in ("GET", "HEAD")):
        return
    AUDIT.ajouter(action or f"{methode} {chemin}",
                  utilisateur=session["identifiant"] if session else None,
                  role=session["role"] if session else None,
                  adresse=adresse_client(requete), cible=chemin,
                  details={"code": code}, reussi=200 <= code < 300)


# ---------------------------------------------------------------- session
@app.get("/api/sante")
def sante():
    """Le serveur répond : seule adresse qui ne dit rien du site."""
    return {"ok": True}


def _poser_session(reponse, compte, adresse, etape="complete", second_facteur=None):
    """Ouvre la session et pose le cookie, avec les durées propres au rôle."""
    inactivite, duree = REGLAGES.durees(compte["role"] in ROLES_PRIVILEGIES)
    jeton = SESSIONS.ouvrir(compte, adresse, etape=etape, inactivite_s=inactivite,
                            duree_absolue_s=duree, second_facteur=second_facteur)
    reponse.set_cookie(COOKIE, jeton, httponly=True, secure=COOKIE_SECURISE,
                       samesite="strict", path="/", max_age=duree)
    return jeton


@app.post("/api/session")
def ouvrir_session(demande: DemandeConnexion, requete: Request, reponse: Response):
    """Première étape : la phrase de passe.

    Compte ordinaire : la session s'ouvre. Compte privilégié : il faut ensuite
    le code de l'application d'authentification (« etape »: « code »), ou, s'il
    n'est pas encore activé, une session sans droits qui ne sert qu'à l'activer.
    """
    COMPTES.recharger_si_modifie()
    identifiant = demande.identifiant.strip().lower()
    adresse = adresse_client(requete)
    cles = (f"compte:{identifiant}", f"adresse:{adresse}")
    attente = LIMITEUR.attente(*cles)
    if attente:
        AUDIT.ajouter("connexion_bloquee", utilisateur=identifiant, adresse=adresse,
                      details={"attente_s": attente}, reussi=False)
        raise HTTPException(429, f"Trop d'essais : réessayez dans {attente} secondes.",
                            headers={"Retry-After": str(attente)})
    compte = COMPTES.authentifier(identifiant, demande.phrase)
    if compte is None:
        LIMITEUR.echec(*cles)
        AUDIT.ajouter("connexion", utilisateur=identifiant, adresse=adresse, reussi=False)
        raise HTTPException(401, "Identifiant ou phrase de passe incorrect.")
    if COMPTES.second_facteur_exige(compte["role"]):
        if COMPTES.second_facteur_actif(identifiant):
            # pas encore de réussite : le compteur d'échecs reste en place
            AUDIT.ajouter("connexion_premier_facteur", utilisateur=identifiant,
                          role=compte["role"], adresse=adresse)
            return {"etape": "code", "defi": DEFIS.creer(identifiant, adresse),
                    "urgence": compte["urgence"]}
        if compte["urgence"]:
            raise HTTPException(403, "Ce compte d'urgence n'a plus de code de secours : "
                                     "régénérez-les en ligne de commande.")
        LIMITEUR.succes(*cles)
        _poser_session(reponse, compte, adresse, etape="inscription")
        AUDIT.ajouter("connexion_inscription_second_facteur", utilisateur=identifiant,
                      role=compte["role"], adresse=adresse)
        return {**compte, "etape": "inscription", "droits": []}
    LIMITEUR.succes(*cles)
    _poser_session(reponse, compte, adresse)
    COMPTES.noter_connexion(identifiant)
    AUDIT.ajouter("connexion", utilisateur=identifiant, role=compte["role"],
                  adresse=adresse)
    return {**compte, "etape": "complete"}


@app.post("/api/session/code")
def valider_code(demande: DemandeCode, requete: Request, reponse: Response):
    """Seconde étape : le code à six chiffres, ou un code de secours."""
    adresse = adresse_client(requete)
    identifiant = DEFIS.lire(demande.defi)
    if identifiant is None:
        raise HTTPException(401, "Délai dépassé ou trop d'essais : reprenez la connexion.")
    cles = (f"compte:{identifiant}", f"adresse:{adresse}")
    attente = LIMITEUR.attente(*cles)
    if attente:
        raise HTTPException(429, f"Trop d'essais : réessayez dans {attente} secondes.",
                            headers={"Retry-After": str(attente)})
    facteur = COMPTES.verifier_second_facteur(identifiant, demande.code)
    if facteur is None:
        LIMITEUR.echec(*cles)
        AUDIT.ajouter("connexion_code", utilisateur=identifiant, adresse=adresse,
                      reussi=False)
        raise HTTPException(401, "Code incorrect ou déjà utilisé.")
    DEFIS.consommer(demande.defi)
    LIMITEUR.succes(*cles)
    compte = COMPTES.public(identifiant)
    _poser_session(reponse, compte, adresse, second_facteur=facteur)
    COMPTES.noter_connexion(identifiant)
    AUDIT.ajouter("connexion", utilisateur=identifiant, role=compte["role"],
                  adresse=adresse, details={"second_facteur": facteur,
                                            "codes_secours_restants":
                                                compte["codes_secours_restants"]})
    if compte["urgence"]:
        _alerte_securite("connexion_urgence", identifiant,
                         f"Compte d'urgence « {identifiant} » utilisé depuis {adresse}. "
                         "Si personne ne l'a ouvert volontairement, changez immédiatement "
                         "les phrases de passe et fermez ses sessions.", adresse=adresse)
    elif facteur == "secours":
        _alerte_securite("code_de_secours_utilise", identifiant,
                         f"« {identifiant} » s'est connecté avec un code de secours "
                         f"({compte['codes_secours_restants']} restants).", adresse=adresse)
    return {**compte, "etape": "complete"}


@app.get("/api/session/totp")
def preparer_double_authentification(requete: Request):
    """Secret à enregistrer dans l'application d'authentification du téléphone."""
    session = requete.state.session
    if COMPTES.second_facteur_actif(session["identifiant"]):
        raise HTTPException(409, "La double authentification est déjà active. Pour changer "
                                 "de téléphone, demandez sa réinitialisation.")
    try:
        secret = COMPTES.preparer_totp(session["identifiant"])
    except ValueError as souci:
        raise HTTPException(400, str(souci))
    return {"secret": module_totp.presenter(secret),
            "adresse": module_totp.adresse(secret, session["identifiant"]),
            "emetteur": module_totp.EMETTEUR, "compte": session["identifiant"],
            "chiffres": module_totp.CHIFFRES, "periode_s": module_totp.PAS_S}


@app.post("/api/session/totp")
def activer_double_authentification(demande: CodeSeul, requete: Request):
    """Premier code juste : le second facteur est actif, la session reçoit ses droits."""
    session = requete.state.session
    try:
        codes = COMPTES.activer_totp(session["identifiant"], demande.code)
    except ValueError as souci:
        raise HTTPException(400, str(souci))
    SESSIONS.completer(requete.cookies.get(COOKIE), second_facteur="totp")
    COMPTES.noter_connexion(session["identifiant"])
    return {"active": True, "codes_secours": codes,
            "session": COMPTES.public(session["identifiant"])}


@app.post("/api/session/confirmer")
def confirmer_identite(demande: DemandeConfirmation, requete: Request):
    """Reconfirmer son identité avant une action sensible (OWASP, ASVS 5.0)."""
    session = requete.state.session
    identifiant = session["identifiant"]
    cles = (f"compte:{identifiant}", f"adresse:{adresse_client(requete)}")
    attente = LIMITEUR.attente(*cles)
    if attente:
        raise HTTPException(429, f"Trop d'essais : réessayez dans {attente} secondes.")
    bon = COMPTES.authentifier(identifiant, demande.phrase) is not None
    if bon and COMPTES.second_facteur_exige(session["role"]):
        bon = COMPTES.verifier_second_facteur(identifiant, demande.code) is not None
    if not bon:
        LIMITEUR.echec(*cles)
        raise HTTPException(403, "Phrase de passe ou code incorrect.")
    LIMITEUR.succes(*cles)
    duree = REGLAGES.valeurs()["confirmation_min"] * 60
    SESSIONS.confirmer(requete.cookies.get(COOKIE), duree)
    return {"confirme": True, "valable_s": duree}


@app.get("/api/session")
def lire_session(requete: Request):
    """La personne connectée, ou 401. Indique aussi si aucun compte n'existe encore."""
    COMPTES.recharger_si_modifie()
    session = session_de(requete)
    if session is None:
        detail = ("Aucun compte : créez le super-administrateur sur le serveur avec "
                  "« ./venv/bin/python outils/comptes.py creer <identifiant> --nom \"<Nom>\" "
                  "--role superadmin »."
                  if not COMPTES.existe() else "Connexion requise.")
        return JSONResponse({"detail": detail, "consultation_libre": CONSULTATION_LIBRE,
                             "premier_compte_a_creer": not COMPTES.existe()},
                            status_code=401)
    compte = COMPTES.public(session["identifiant"]) or {}
    return {**compte, "droits": session["droits"], "etape": session.get("etape"),
            "session_expire_inactivite_s": session.get("inactivite_s")}


@app.delete("/api/session")
def fermer_session(requete: Request, reponse: Response):
    session = session_de(requete)
    SESSIONS.fermer(requete.cookies.get(COOKIE))
    reponse.delete_cookie(COOKIE, path="/")
    if session:
        AUDIT.ajouter("deconnexion", utilisateur=session["identifiant"],
                      role=session["role"], adresse=adresse_client(requete))
    return {"ferme": True}


@app.post("/api/session/phrase")
def changer_sa_phrase(demande: NouvellePhrase, requete: Request):
    session = requete.state.session
    if COMPTES.authentifier(session["identifiant"], demande.ancienne) is None:
        raise HTTPException(403, "Phrase de passe actuelle incorrecte.")
    try:
        COMPTES.changer_phrase(session["identifiant"], demande.phrase)
    except ValueError as souci:
        raise HTTPException(400, str(souci))
    SESSIONS.fermer_compte(session["identifiant"])
    return {"change": True, "reconnexion": True}


# ---------------------------------------------------------------- comptes
def _peut_gerer(session, role_vise):
    """Un administrateur gère les comptes ordinaires ; les comptes privilégiés
    relèvent du super-administrateur (séparation des tâches, ISO 27001 A.8.2)."""
    if role_vise == "superadmin":
        raise HTTPException(403, "Un super-administrateur ne se crée et ne se modifie qu'en "
                                 "ligne de commande, sur le serveur.")
    if role_vise in ROLES_PRIVILEGIES and "comptes_privilegies" not in session["droits"]:
        raise HTTPException(403, "Seul le super-administrateur gère les comptes "
                                 "privilégiés.")


def _compte_existant(identifiant):
    fiche = COMPTES.lire(identifiant)
    if fiche is None:
        raise HTTPException(404, "Compte inconnu")
    return fiche


@app.get("/api/utilisateurs")
def lire_utilisateurs():
    return COMPTES.liste()


@app.post("/api/utilisateurs")
def creer_utilisateur(demande: NouveauCompte, requete: Request):
    _peut_gerer(requete.state.session, demande.role)
    try:
        fiche = COMPTES.creer(demande.identifiant, demande.nom, demande.role,
                              demande.phrase, demande.telephone)
    except (ValueError, PermissionError) as souci:
        raise HTTPException(400, str(souci))
    if fiche["privilegie"]:
        _alerte_securite("compte_privilegie_cree", requete.state.session["identifiant"],
                         f"Compte privilégié créé : « {fiche['identifiant']} » "
                         f"({ROLES[fiche['role']]['libelle']}).")
    return fiche


@app.patch("/api/utilisateurs/{identifiant}")
def modifier_utilisateur(identifiant: str, demande: ModificationCompte, requete: Request):
    session = requete.state.session
    fiche = _compte_existant(identifiant)
    _peut_gerer(session, fiche["role"])
    if demande.role is not None:
        _peut_gerer(session, demande.role)
    if identifiant == session["identifiant"] and (demande.role or demande.actif is False):
        raise HTTPException(400, "On ne modifie pas son propre rôle ni ne se désactive soi-même.")
    try:
        fiche = COMPTES.modifier(identifiant, nom=demande.nom, role=demande.role,
                                 telephone=demande.telephone, actif=demande.actif)
    except (ValueError, PermissionError) as souci:
        raise HTTPException(400, str(souci))
    if demande.role is not None or demande.actif is not None:
        SESSIONS.fermer_compte(identifiant)       # nouveaux droits = nouvelle session
    if fiche["privilegie"] and (demande.role is not None or demande.actif is not None):
        _alerte_securite("compte_privilegie_modifie", session["identifiant"],
                         f"Compte privilégié « {identifiant} » modifié "
                         f"(rôle : {fiche['role']}, actif : {'oui' if fiche['actif'] else 'non'}).")
    return fiche


@app.post("/api/utilisateurs/{identifiant}/phrase")
def reinitialiser_phrase(identifiant: str, demande: NouvellePhrase, requete: Request):
    _peut_gerer(requete.state.session, _compte_existant(identifiant)["role"])
    try:
        COMPTES.changer_phrase(identifiant, demande.phrase)
    except ValueError as souci:
        raise HTTPException(400, str(souci))
    SESSIONS.fermer_compte(identifiant)
    return {"change": True}


@app.post("/api/utilisateurs/{identifiant}/double-authentification")
def reinitialiser_double_authentification(identifiant: str, requete: Request):
    """Téléphone perdu : le compte réactivera son second facteur à la prochaine connexion."""
    session = requete.state.session
    fiche = _compte_existant(identifiant)
    _peut_gerer(session, fiche["role"])
    COMPTES.reinitialiser_second_facteur(identifiant)
    SESSIONS.fermer_compte(identifiant)
    if fiche["role"] in ROLES_PRIVILEGIES:
        _alerte_securite("double_authentification_reinitialisee", session["identifiant"],
                         f"Double authentification de « {identifiant} » réinitialisée.")
    return COMPTES.public(identifiant)


# ---------------------------------------------------------------- audit
@app.get("/api/audit")
def lire_audit(nombre: int = 200, action: str | None = None,
               utilisateur: str | None = None):
    return AUDIT.lire(min(max(nombre, 1), 2000), action, utilisateur)


@app.get("/api/audit/verification")
def verifier_audit():
    """Recalcule toute la chaîne et renvoie le sceau à recopier hors du serveur."""
    bilan = AUDIT.verifier()
    if not bilan["intact"]:
        _alerte_securite("journal_audit_altere", "systeme",
                         f"Journal d'audit altéré à l'entrée {bilan['rupture']['n']} : "
                         f"{bilan['rupture']['motif']}.")
    return bilan


@app.get("/api/audit/export")
def exporter_audit():
    """Le journal complet et son sceau, pour une copie hors du serveur."""
    contenu = AUDIT.chemin.read_bytes() if AUDIT.chemin.exists() else b""
    sceau = AUDIT.sceau()
    nom = f"audit-{SITE.identifiant}-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}.jsonl"
    return Response(contenu, media_type="application/x-ndjson", headers={
        "Content-Disposition": f'attachment; filename="{nom}"',
        "X-Sasi-Sceau": json.dumps(sceau, ensure_ascii=True)})


# ---------------------------------------------------------------- discussion avec l'IA (10B)
RELAIS_JETON = os.environ.get("SASI_RELAIS_JETON", "")
RELAIS = {"vu_le": 0.0, "modele": None}          # dernier contact du poste de l'IA
# Réponses en cours de rédaction, en mémoire : {message: {texte, etape, maj}}. Écrire
# le fichier des discussions quatre fois par seconde serait inutile ; seule la
# réponse finale y est rangée.
PARTIELS = {}
RELAIS_EN_LIGNE_S = 90
ATTENTE_RELAIS_S = 25


class NouvelleDiscussion(BaseModel):
    equipement: str | None = Field(None, max_length=40)
    alerte: str | None = Field(None, max_length=40)


class QuestionIA(BaseModel):
    texte: str = Field(max_length=4000)
    equipement: str | None = Field(None, max_length=40)
    alerte: str | None = Field(None, max_length=40)


class AvisReponse(BaseModel):
    avis: str = Field(max_length=20)
    motif: str = Field("", max_length=500)


class RendreReponse(BaseModel):
    message: str = Field(max_length=40)
    texte: str = Field(max_length=12000)
    sources: list[dict] = Field(default_factory=list, max_length=20)
    statut: str = Field("terminee", max_length=20)
    modele: str | None = Field(None, max_length=120)


class MorceauReponse(BaseModel):
    message: str = Field(max_length=40)
    texte: str = Field("", max_length=12000)
    etape: str | None = Field(None, max_length=200)


class AppelOutil(BaseModel):
    nom: str = Field(max_length=60)
    arguments: dict = Field(default_factory=dict)


def _discussions():
    from api.discussions import Discussions
    return Discussions(SITE)


def _contexte(equipement, alerte):
    contexte = {}
    if equipement and equipement in SITE.equipements:
        contexte["equipement"] = equipement
    if alerte and REGISTRE.alerte(alerte) is not None:
        contexte["alerte"] = alerte
        contexte.setdefault("equipement", REGISTRE.alerte(alerte).get("equipement"))
    return contexte


def _relais_en_ligne():
    return bool(RELAIS_JETON) and time.time() - RELAIS["vu_le"] < RELAIS_EN_LIGNE_S


@app.get("/api/discussions/etat")
def etat_ia_du_site():
    """L'IA du site est-elle joignable ? Sinon, l'écran se replie sur la recherche."""
    return {"configuree": bool(RELAIS_JETON), "en_ligne": _relais_en_ligne(),
            "vu_le": RELAIS["vu_le"] or None, "modele": RELAIS["modele"]}


@app.get("/api/discussions")
def lire_discussions(requete: Request):
    return _discussions().liste(requete.state.session["identifiant"])


@app.post("/api/discussions")
def ouvrir_discussion(demande: NouvelleDiscussion, requete: Request):
    return _discussions().creer(requete.state.session["identifiant"],
                                _contexte(demande.equipement, demande.alerte))


def _avec_partiels(discussion):
    """La réponse en cours de rédaction porte son texte partiel et son étape."""
    for message in discussion["messages"]:
        partiel = PARTIELS.get(message["id"])
        if partiel and message["role"] == "ia" and message["statut"] == "en_cours":
            message.update(texte=partiel["texte"], etape=partiel["etape"])
    return discussion


@app.get("/api/discussions/{identifiant}")
def lire_discussion(identifiant: str, requete: Request):
    try:
        return _avec_partiels(_discussions().lire(identifiant,
                                                  requete.state.session["identifiant"]))
    except KeyError:
        raise HTTPException(404, "Discussion introuvable")


@app.get("/api/discussions/{identifiant}/flux")
async def flux_discussion(identifiant: str, requete: Request):
    """Réponse en direct, mot à mot (server-sent events) : un événement à chaque
    changement du texte ou de l'étape, « fin » quand la réponse est rangée."""
    auteur_session = requete.state.session["identifiant"]
    try:
        _discussions().lire(identifiant, auteur_session)
    except KeyError:
        raise HTTPException(404, "Discussion introuvable")

    async def evenements():
        dernier, fin = None, time.time() + 600
        while time.time() < fin:
            if await requete.is_disconnected():
                return
            discussion = _avec_partiels(_discussions().lire(identifiant, auteur_session))
            reponse = next((m for m in reversed(discussion["messages"]) if m["role"] == "ia"), None)
            if reponse is None:
                return
            etat = (reponse["statut"], reponse.get("texte"), reponse.get("etape"))
            if etat != dernier:
                dernier = etat
                termine = reponse["statut"] not in ("en_attente", "en_cours")
                donnees = json.dumps({"message": reponse["id"], "statut": reponse["statut"],
                                      "texte": reponse.get("texte") or "",
                                      "etape": reponse.get("etape")}, ensure_ascii=False)
                yield f"event: {'fin' if termine else 'morceau'}\ndata: {donnees}\n\n"
                if termine:
                    return
            await asyncio.sleep(0.2)

    from fastapi.responses import StreamingResponse
    return StreamingResponse(evenements(), media_type="text/event-stream", headers={
        "Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.post("/api/discussions/{identifiant}/messages")
def poser_question(identifiant: str, demande: QuestionIA, requete: Request):
    contexte = (_contexte(demande.equipement, demande.alerte)
                if demande.equipement or demande.alerte else None)
    try:
        return _discussions().poser(identifiant, requete.state.session["identifiant"],
                                    demande.texte, contexte)
    except KeyError:
        raise HTTPException(404, "Discussion introuvable")
    except ValueError as souci:
        raise HTTPException(400, str(souci))


@app.post("/api/discussions/{identifiant}/interrompre")
def interrompre_reponse(identifiant: str, requete: Request):
    try:
        return _discussions().interrompre(identifiant, requete.state.session["identifiant"])
    except KeyError:
        raise HTTPException(404, "Discussion introuvable")


@app.post("/api/discussions/{identifiant}/messages/{message}/avis")
def donner_avis(identifiant: str, message: str, demande: AvisReponse, requete: Request):
    try:
        return _discussions().avis(identifiant, requete.state.session["identifiant"], message,
                                   demande.avis, demande.motif)
    except KeyError:
        raise HTTPException(404, "Réponse introuvable")
    except ValueError as souci:
        raise HTTPException(400, str(souci))


def _verifier_relais(requete):
    """Le poste de l'IA présente le jeton partagé ; comparaison en temps constant."""
    import hmac as module_hmac
    if not RELAIS_JETON:
        raise HTTPException(503, "Relais de l'IA non configuré (SASI_RELAIS_JETON).")
    fourni = requete.headers.get("authorization", "").removeprefix("Bearer ").strip()
    if not module_hmac.compare_digest(fourni.encode(), RELAIS_JETON.encode()):
        AUDIT.ajouter("relais_refuse", adresse=adresse_client(requete), reussi=False)
        raise HTTPException(401, "Jeton du relais refusé.")
    RELAIS["vu_le"] = time.time()
    RELAIS["modele"] = requete.headers.get("x-sasi-modele", RELAIS["modele"])


def _outils():
    from alertes.interventions import RegistreInterventions
    from api.outils_ia import Outils
    from ia import assistant as module_assistant
    from ia import causes
    from ia import retours as module_retours
    from ia.boite_noire import Archive

    def corpus():
        return module_assistant.corpus(
            SITE, REGISTRE.liste_alertes(), RegistreInterventions(SITE).tous(),
            module_retours.Registre(SITE).retours, causes.BIBLIOTHEQUE)
    return Outils(SITE, REGISTRE, Archive(SITE), lambda: RegistreInterventions(SITE).tous(),
                  corpus, module_assistant.rechercher)


@app.get("/api/relais/travail")
async def relais_travail(requete: Request):
    """Attente longue : renvoie la prochaine question dès qu'il y en a une (25 s au plus)."""
    _verifier_relais(requete)
    fin = time.time() + ATTENTE_RELAIS_S
    while True:
        travail = _discussions().prendre()
        if travail is not None:
            travail["site"] = {"identifiant": SITE.identifiant, "nom": SITE.nom}
            return travail
        module, _, generations = _banc()
        demande = generations.prendre()
        if demande is not None:
            return module.travail_pour_le_relais(demande, SITE)
        if time.time() >= fin:
            return Response(status_code=204)
        RELAIS["vu_le"] = time.time()
        await asyncio.sleep(1.0)


@app.get("/api/relais/outils")
def relais_outils(requete: Request):
    from api.outils_ia import OUTILS
    _verifier_relais(requete)
    return OUTILS


@app.get("/api/relais/site")
def relais_site(requete: Request):
    """Nom du site, pour que le relais prépare le LLM avec les consignes exactes."""
    _verifier_relais(requete)
    return {"identifiant": SITE.identifiant, "nom": SITE.nom}


@app.post("/api/relais/outil")
def relais_outil(demande: AppelOutil, requete: Request):
    """Un outil en lecture seule, exécuté ici, sur les données du site."""
    _verifier_relais(requete)
    return _outils().executer(demande.nom, demande.arguments)


@app.post("/api/relais/morceau")
def relais_morceau(demande: MorceauReponse, requete: Request):
    """Texte en cours de rédaction, et ce que l'IA consulte : pour l'affichage mot à mot."""
    _verifier_relais(requete)
    PARTIELS[demande.message] = {"texte": demande.texte, "etape": demande.etape,
                                 "maj": time.time()}
    for ancien in [m for m, p in PARTIELS.items() if time.time() - p["maj"] > 900]:
        PARTIELS.pop(ancien, None)
    return {"recu": True}


@app.post("/api/relais/reponse")
def relais_reponse(demande: RendreReponse, requete: Request):
    _verifier_relais(requete)
    PARTIELS.pop(demande.message, None)
    try:
        message = _discussions().rendre(demande.message, demande.texte, demande.sources,
                                        demande.statut, demande.modele)
    except KeyError:
        raise HTTPException(404, "Réponse inconnue")
    except ValueError as souci:
        raise HTTPException(400, str(souci))
    return {"statut": message["statut"]}


# ---------------------------------------------------------------- boîte noire
def _archive_traces():
    from ia.boite_noire import Archive
    return Archive(SITE)


# ---------------------------------------------------------------- banc d'essai
BANC = {"banc": None, "generations": None}


def _banc():
    from api import banc_essai
    if BANC["banc"] is None:
        BANC["banc"] = banc_essai.Banc(SITE)
        BANC["generations"] = banc_essai.Generations()
    return banc_essai, BANC["banc"], BANC["generations"]


def _banc_actif():
    module, banc, generations = _banc()
    if not module.actif():
        raise HTTPException(403, "Banc d'essai désactivé sur ce serveur (SASI_BANC_ESSAI=0)")
    return module, banc, generations


class FicheScenario(BaseModel):
    fiche: dict


class LancerEssai(BaseModel):
    scenario: str = Field(max_length=64)
    facteur: int | None = Field(None, ge=1, le=240)


class DemandeScenario(BaseModel):
    consigne: str = Field("", max_length=600)


class ScenarioRedige(BaseModel):
    id: str = Field(max_length=40)
    intention: dict | None = None
    erreur: str | None = Field(None, max_length=500)


@app.get("/api/banc")
def banc_accueil():
    module, banc, _ = _banc()
    from api.essais import lire_mode
    return {"actif": module.actif(), "ia_en_ligne": _relais_en_ligne(),
            "mode": lire_mode()["mode"],
            "catalogue": module.catalogue(SITE) if module.actif() else [],
            "essai": banc.courant(), "historique": banc.historique(),
            "equipements": module.familles_de_pannes(SITE),
            "unites": module.UNITES, "libelles": module.LIBELLES,
            "bornes": {"duree": [module.DUREE_MIN, module.DUREE_MAX],
                       "facteur": [module.FACTEUR_MIN, module.FACTEUR_MAX]}}


@app.get("/api/banc/scenarios/{identifiant}")
def banc_scenario(identifiant: str):
    module, _, _ = _banc_actif()
    try:
        return module.lire(identifiant, SITE)
    except KeyError:
        raise HTTPException(404, "Scénario introuvable")


def _fiche_propre(module, brute):
    try:
        return module.nettoyer(brute)
    except (TypeError, ValueError) as souci:
        raise HTTPException(422, f"Scénario illisible : {souci}")


@app.post("/api/banc/apercu")
def banc_apercu(demande: FicheScenario):
    module, _, _ = _banc_actif()
    return module.apercu(_fiche_propre(module, demande.fiche), SITE)


@app.post("/api/banc/scenarios")
def banc_enregistrer(demande: FicheScenario, requete: Request):
    module, _, _ = _banc_actif()
    fiche = _fiche_propre(module, demande.fiche)
    fiche["derive_de"] = fiche.get("derive_de") or demande.fiche.get("id")
    fiche["origine"] = "personnalise" if fiche.get("origine") != "ia" else "ia"
    fiche.pop("cree_par", None)
    fiche.pop("cree_le", None)
    enregistree, erreurs, avertissements = module.enregistrer(
        fiche, SITE, requete.state.session["identifiant"])
    if erreurs:
        raise HTTPException(422, "; ".join(erreurs))
    return {"fiche": enregistree, "avertissements": avertissements}


@app.post("/api/banc/generer")
def banc_generer(demande: DemandeScenario, requete: Request):
    _, _, generations = _banc_actif()
    if not RELAIS_JETON:
        raise HTTPException(503, "IA du site non configurée sur ce serveur")
    return generations.demander(demande.consigne.strip(), requete.state.session["identifiant"])


@app.get("/api/banc/generations/{identifiant}")
def banc_generation(identifiant: str, requete: Request):
    _, _, generations = _banc_actif()
    try:
        return generations.lire(identifiant, requete.state.session["identifiant"])
    except KeyError:
        raise HTTPException(404, "Demande introuvable")


@app.post("/api/banc/essais")
def banc_lancer(demande: LancerEssai, requete: Request):
    module, banc, _ = _banc_actif()
    from api.essais import lire_mode
    if lire_mode()["mode"] != "banc":
        raise HTTPException(409, "Le banc d'essai n'est pas le mode actif : choisissez-le dans "
                                 "Administration › Essais et présentation")
    if not ADRESSE_MQTT:
        raise HTTPException(503, "Pas de serveur de messages : l'essai ne peut pas être joué")
    try:
        fiche = module.lire(demande.scenario, SITE)
        return banc.lancer(module.nettoyer(fiche), demande.facteur,
                           requete.state.session["identifiant"])
    except KeyError:
        raise HTTPException(404, "Scénario introuvable")
    except ValueError as souci:
        raise HTTPException(422, str(souci))
    except RuntimeError as souci:
        raise HTTPException(409, str(souci))


@app.get("/api/banc/essai")
def banc_courant():
    _, banc, _ = _banc()
    return banc.courant() or {}


@app.post("/api/banc/essai/arreter")
def banc_arreter():
    _, banc, _ = _banc_actif()
    etat = banc.arreter()
    if etat is None:
        raise HTTPException(409, "Aucun essai en cours")
    return etat


@app.get("/api/banc/essais/{identifiant}")
def banc_resultat(identifiant: str):
    _, banc, _ = _banc()
    try:
        return banc.resultat(identifiant)
    except KeyError:
        raise HTTPException(404, "Essai introuvable")


@app.post("/api/relais/scenario")
def relais_scenario(demande: ScenarioRedige, requete: Request):
    """Le relais rend le scénario rédigé par le LLM : le banc le contrôle et le range."""
    _verifier_relais(requete)
    _, _, generations = _banc()
    try:
        resultat = generations.rendre(demande.id, SITE, demande.intention, demande.erreur)
    except KeyError:
        raise HTTPException(404, "Demande inconnue ou déjà traitée")
    return {"statut": resultat["statut"], "erreurs": resultat.get("erreurs", [])}


# ---------------------------------------------------------------- essais et présentation
SUJET_REINITIALISER = f"sasi/{SITE.identifiant}/interne/reinitialiser"
SUJET_REINITIALISE = f"sasi/{SITE.identifiant}/interne/reinitialise"
PASSERELLE_JETON = os.environ.get("SASI_PASSERELLE_JETON", "")
PASSERELLE = {"instance": None}
ACCUSES = {}                          # remise à zéro → services qui l'ont faite
SERVICES_A_REMETTRE = ("connecteur", "ia", "alertes")


def _passerelle():
    if PASSERELLE["instance"] is None:
        from api.essais import Passerelle
        PASSERELLE["instance"] = Passerelle(SITE)
    return PASSERELLE["instance"]


def _essai_en_cours():
    banc = BANC.get("banc")
    return bool(banc and banc.essai is not None and banc.essai.is_alive())


def _verifier_passerelle(requete):
    from hmac import compare_digest
    fourni = requete.headers.get("authorization", "").removeprefix("Bearer ").strip()
    if not PASSERELLE_JETON or not compare_digest(fourni, PASSERELLE_JETON):
        raise HTTPException(401, "Jeton de passerelle absent ou invalide")


class ChoixMode(BaseModel):
    mode: str = Field(max_length=20)


class MessagesJumeau(BaseModel):
    messages: list[dict] = Field(default_factory=list, max_length=600)


@app.get("/api/essais/mode")
def essais_mode():
    """Pour le tableau de bord : d'où viennent les mesures d'essai, et en ce moment ?"""
    from api.essais import MODES, lire_mode
    fiche = lire_mode()
    passerelle = _passerelle().etat()
    en_direct = (fiche["mode"] == "banc" and _essai_en_cours()) or \
        (fiche["mode"] == "blender" and passerelle["active"])
    scenario = None
    if fiche["mode"] == "banc" and _essai_en_cours():
        scenario = BANC["banc"].essai.fiche["titre"]
    elif fiche["mode"] == "blender":
        scenario = passerelle["scenario"]
    return {**fiche, "libelle": MODES[fiche["mode"]], "en_direct": en_direct,
            "scenario": scenario}


@app.put("/api/essais/mode")
def essais_changer_mode(demande: ChoixMode, requete: Request):
    from api.essais import changer_mode
    try:
        changer_mode(demande.mode, requete.state.session["identifiant"],
                     essai_en_cours=_essai_en_cours(),
                     passerelle_active=_passerelle().active())
    except ValueError as souci:
        raise HTTPException(422, str(souci))
    except PermissionError as souci:
        raise HTTPException(403, str(souci))
    except RuntimeError as souci:
        raise HTTPException(409, str(souci))
    return essais_mode()


@app.get("/api/essais/passerelle")
def essais_passerelle():
    return {**_passerelle().etat(), "configuree": bool(PASSERELLE_JETON),
            "site": SITE.identifiant}


@app.post("/api/essais/reinitialiser")
async def essais_reinitialiser(requete: Request):
    """Efface les données des essais (copie gardée), puis remet chaque service à zéro."""
    from api.essais import effacer_base, effacer_fichiers
    if _essai_en_cours():
        raise HTTPException(409, "Un essai du banc est en cours : arrêtez-le d'abord")
    if _passerelle().active():
        raise HTTPException(409, "Le jumeau Blender envoie encore des mesures : "
                                 "arrêtez la présentation d'abord")
    copie, effaces = effacer_fichiers(SITE)
    erreur_base = effacer_base(ADRESSE_BASE)
    REGISTRE.reinitialiser()
    if BANC.get("banc") is not None:
        BANC["banc"].essai = None
    identifiant = f"R-{int(time.time())}"
    services = {}
    if CLIENT_MQTT is not None:
        CLIENT_MQTT.publish(SUJET_REINITIALISER, json.dumps(
            {"id": identifiant, "par": requete.state.session["identifiant"]}), qos=1)
        fin = time.time() + 5
        while time.time() < fin and len(ACCUSES.get(identifiant, ())) < len(SERVICES_A_REMETTRE):
            await asyncio.sleep(0.2)
        recus = ACCUSES.pop(identifiant, set())
        services = {s: s in recus for s in SERVICES_A_REMETTRE}
    return {"id": identifiant, "effaces": effaces, "copie": copie,
            "base": "videe" if ADRESSE_BASE and not erreur_base else
            ("absente" if not ADRESSE_BASE else erreur_base),
            "services": services}


@app.get("/api/passerelle/site")
def passerelle_site(requete: Request):
    _verifier_passerelle(requete)
    from api.essais import lire_mode
    return {"identifiant": SITE.identifiant, "nom": SITE.nom, "mode": lire_mode()["mode"]}


@app.post("/api/passerelle/messages")
def passerelle_messages(demande: MessagesJumeau, requete: Request):
    """Mesures du jumeau Blender d'un poste, relayées vers le serveur de messages."""
    _verifier_passerelle(requete)
    from api.essais import lire_mode
    if lire_mode()["mode"] != "blender":
        raise HTTPException(409, "Mode présentation inactif : choisissez « Présentation avec "
                                 "Blender » dans Administration › Essais et présentation")
    if _essai_en_cours():
        raise HTTPException(409, "Un essai du banc est en cours sur ce serveur")
    if CLIENT_MQTT is None:
        raise HTTPException(503, "Pas de serveur de messages sur ce serveur")
    admis = _passerelle().trier(demande.messages)
    for sujet, texte in admis:
        CLIENT_MQTT.publish(sujet, texte, qos=1)
    return {"acceptes": len(admis), "refuses": len(demande.messages) - len(admis)}


@app.get("/api/passerelle/retours")
async def passerelle_retours(requete: Request, depuis: int = -1):
    """Attente longue : l'avis de SASI (alertes, niveaux) à redescendre vers Blender.
    depuis=-1 : seulement le dernier numéro, pour partir de maintenant."""
    _verifier_passerelle(requete)
    passerelle = _passerelle()
    if depuis < 0:
        return {"numero": passerelle.retours_depuis(10 ** 12)[0], "messages": []}
    fin = time.time() + 20
    while True:
        numero, messages = passerelle.retours_depuis(depuis)
        if messages or time.time() >= fin or await requete.is_disconnected():
            return {"numero": numero, "messages": messages}
        await asyncio.sleep(0.3)


@app.get("/api/boite-noire")
def lire_boite_noire(equipement: str | None = None, nombre: int = 100, heures: int = 0):
    """Les dernières décisions de l'IA, la plus récente d'abord."""
    depuis = time.time() - heures * 3600 if heures > 0 else None
    return _archive_traces().liste(min(max(nombre, 1), 500), equipement, depuis)


@app.get("/api/boite-noire/{identifiant}")
def lire_trace(identifiant: str):
    """Une décision complète : récit, calcul, mesures d'avant, empreinte et scellé."""
    trace = _archive_traces().lire(identifiant)
    if trace is None:
        raise HTTPException(404, "Décision introuvable dans la boîte noire.")
    # tout le journal : une décision ancienne doit retrouver son scellé
    scelles = [e for e in AUDIT.lire(10 ** 9, action="trace_decision")
               if e.get("cible") == identifiant]
    trace["scelle"] = ({"n": scelles[0]["n"], "horodatage": scelles[0]["horodatage"],
                        "conforme": (scelles[0].get("details") or {}).get("empreinte")
                        == trace.get("empreinte")} if scelles else None)
    return trace


# ---------------------------------------------------------------- console système
SUJET_SECURITE_TYPE = "securite"


def _alerte_securite(action, auteur_action, message, adresse=None):
    """Événement de sécurité : journal d'audit, bandeau technique, message aux
    super-administrateurs (sauf le compte d'urgence)."""
    AUDIT.ajouter(action, utilisateur=auteur_action, adresse=adresse,
                  details={"message": message, "alerte_securite": True})
    fiche = {"type": SUJET_SECURITE_TYPE, "evenement": action, "equipement": None,
             "camera": None, "message": message,
             "horodatage": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    try:
        if CLIENT_MQTT is not None and REGISTRE.connecte:
            CLIENT_MQTT.publish(SUJET_TECHNIQUE, json.dumps(fiche), qos=1)
        else:
            REGISTRE.appliquer(SUJET_TECHNIQUE, json.dumps(fiche))
    except Exception as souci:                     # alerter ne doit jamais bloquer
        print(f"Alerte de sécurité non diffusée : {souci}", flush=True)
    try:
        from alertes.expedition import Expediteur
        destinataires = [{"nom": f["nom"], "telephone": f["telephone"], "canaux": ["sms"]}
                         for f in COMPTES.liste()
                         if f["role"] == "superadmin" and f["actif"] and not f["urgence"]
                         and f["telephone"]]
        if destinataires:
            Expediteur(lambda *_: destinataires).envoyer_en_arriere_plan(
                "superadmin", f"SASI SÉCURITÉ — {message}")
    except Exception as souci:
        print(f"Message de sécurité non envoyé : {souci}", flush=True)


def _evenements_recents(heures=24):
    limite = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - heures * 3600))
    return [e for e in AUDIT.lire(2000) if (e.get("horodatage") or "") >= limite]


@app.get("/api/systeme/securite")
def vue_de_securite():
    """Tableau de bord du super-administrateur."""
    COMPTES.recharger_si_modifie()
    comptes = COMPTES.liste()
    reglages = REGLAGES.valeurs()
    recents = _evenements_recents(24)
    echecs = [e for e in recents if e["action"] in ("connexion", "connexion_code",
                                                     "connexion_bloquee")
              and not e.get("reussi")]
    sensibles = [e for e in AUDIT.lire(300) if (e.get("details") or {}).get("alerte_securite")]
    privilegies = [c for c in comptes if c["privilegie"] and c["actif"]]
    bilan = AUDIT.verifier()
    return {
        "comptes": {"total": len(comptes), "actifs": sum(c["actif"] for c in comptes),
                    "par_role": {r: sum(c["role"] == r and c["actif"] for c in comptes)
                                 for r in ROLES},
                    "privilegies": len(privilegies),
                    "privilegies_sans_double_auth": [
                        c["identifiant"] for c in privilegies
                        if not c["double_authentification"]],
                    "inactifs": module_systeme.comptes_inactifs(
                        comptes, reglages["jours_compte_inactif"]),
                    "urgence": [{"identifiant": c["identifiant"], "actif": c["actif"],
                                 "codes_secours_restants": c["codes_secours_restants"],
                                 "derniere_connexion": c["derniere_connexion"]}
                                for c in comptes if c["urgence"]]},
        "revue": {"derniere": REGLAGES.revue(), "en_retard": REGLAGES.revue_en_retard(),
                  "periodicite_j": reglages["revue_jours"]},
        "connexions_24h": {"reussies": sum(e["action"] == "connexion" and e.get("reussi")
                                           for e in recents),
                           "echecs": len(echecs),
                           "adresses_en_echec": sorted({e.get("adresse") or "?"
                                                        for e in echecs})[:20]},
        "sessions": {"ouvertes": SESSIONS.nombre()},
        "journal": {"intact": bilan["intact"], "entrees": bilan["entrees"],
                    "rupture": bilan["rupture"], "cle": bool(AUDIT.cle)},
        "stockage": module_systeme.etat_stockage({"audit": AUDIT.chemin,
                                                  "comptes": COMPTES.chemin}),
        "evenements_securite": sensibles[:20],
        "double_authentification_active": double_authentification_active(),
    }


@app.get("/api/systeme/sante")
def sante_du_systeme():
    """État des liaisons et des composants, vu depuis le serveur de l'application."""
    from ia import modeles_en_service
    try:
        registre = modeles_en_service.lire_versions(SITE)
        modele = registre.get("en_service")
    except Exception:
        modele = None
    derniere_mesure = max((s[-1].get("secondes") or 0 for s in REGISTRE.series.values() if s),
                          default=None) or None
    return {
        "site": SITE.identifiant, "demarre_le": DEMARRE_LE,
        "duree_fonctionnement_s": int(time.time() - DEMARRE_LE),
        "serveur_de_messages": bool(REGISTRE.connecte),
        "base_de_donnees": bool(ADRESSE_BASE),
        "derniere_mesure": derniere_mesure,
        "equipements_suivis": len(REGISTRE.series),
        "alertes_techniques": REGISTRE.techniques[:10],
        "modele_en_service": modele,
        "messages": os.environ.get("SASI_SMS_FOURNISSEUR", "journal"),
        "consultation_libre": CONSULTATION_LIBRE,
        "cookie_securise": COOKIE_SECURISE,
        "cle_audit": bool(AUDIT.cle),
        "journaux_disponibles": module_systeme.journaux_disponibles(),
    }


@app.get("/api/exploitation/sante")
def sante_exploitation():
    """La surveillance est-elle elle-même surveillée ? Vue des équipes, sans détail de sécurité."""
    from ia import modeles_en_service
    try:
        modele = modeles_en_service.lire_versions(SITE).get("en_service")
    except Exception:
        modele = None
    maintenant = time.time()
    dernieres = {e: (s[-1].get("secondes") or 0) for e, s in REGISTRE.series.items() if s}
    recents = [e for e, t in dernieres.items() if maintenant - t < 120]
    return {
        "site": SITE.identifiant, "maintenant": maintenant,
        "demarre_le": DEMARRE_LE,
        "serveur_de_messages": bool(REGISTRE.connecte),
        "base_de_donnees": bool(ADRESSE_BASE),
        "derniere_mesure": max(dernieres.values(), default=None) or None,
        "equipements_total": len(SITE.liste()),
        "equipements_suivis": len(dernieres),
        "equipements_recents": len(recents),
        "modele_en_service": modele,
        "sfpp_actif": bool(REGISTRE.risques),
        "messages": os.environ.get("SASI_SMS_FOURNISSEUR", "journal"),
        "whatsapp": bool(os.environ.get("SASI_WHATSAPP_JETON")),
        "alertes_techniques": REGISTRE.techniques[:10],
        "cameras": lire_cameras(),
    }


@app.get("/api/messages/envois")
def lire_envois(limite: int = 300):
    """Journal des envois SMS et WhatsApp : numéros masqués, jamais de texte complet de jeton."""
    from alertes.expedition import lire_envois as _lire
    envois = _lire(min(max(limite, 1), 1000))
    return {"envois": envois,
            "fournisseur": os.environ.get("SASI_SMS_FOURNISSEUR", "journal"),
            "whatsapp": bool(os.environ.get("SASI_WHATSAPP_JETON"))}


@app.post("/api/systeme/revue")
def noter_revue(demande: DemandeRevue, requete: Request):
    """Le super-administrateur atteste avoir revu les comptes et leurs droits."""
    return REGLAGES.noter_revue(requete.state.session["identifiant"], demande.remarque,
                                len(COMPTES.liste()))


@app.get("/api/systeme/sessions")
def lire_sessions(requete: Request):
    courante = requete.state.session["id"]
    return [{**s, "courante": s["id"] == courante} for s in SESSIONS.liste()]


@app.delete("/api/systeme/sessions/{identifiant}")
def fermer_session_distante(identifiant: str, requete: Request):
    if identifiant == requete.state.session["id"]:
        raise HTTPException(400, "Pour fermer votre propre session, déconnectez-vous.")
    compte = SESSIONS.fermer_par_id(identifiant)
    if compte is None:
        raise HTTPException(404, "Session déjà fermée ou expirée.")
    return {"fermee": True, "compte": compte}


@app.get("/api/systeme/journaux")
def lister_journaux():
    return {"dossier_configure": bool(module_systeme.journaux_disponibles()),
            "services": module_systeme.journaux_disponibles()}


LECTURES_JOURNAUX = {}          # (compte, service) -> dernière inscription au journal d'audit


@app.get("/api/systeme/journaux/{service}")
def lire_journal_service(service: str, requete: Request, lignes: int = 200, filtre: str = ""):
    try:
        contenu = module_systeme.lire_journal(service, lignes, filtre[:80])
    except KeyError:
        raise HTTPException(404, "Journal inconnu")
    session = requete.state.session
    cle = (session["identifiant"], service)
    if time.time() - LECTURES_JOURNAUX.get(cle, 0) > 600:
        LECTURES_JOURNAUX[cle] = time.time()
        AUDIT.ajouter("consulter_journal_service", utilisateur=session["identifiant"],
                      role=session["role"], adresse=adresse_client(requete), cible=service)
    return contenu


@app.get("/api/systeme/reglages")
def lire_reglages():
    return {"reglages": REGLAGES.description(),
            "fixes": [
                {"libelle": "Double authentification", "valeur":
                 "obligatoire pour les administrateurs et le super-administrateur"
                 if double_authentification_active() else
                 "SUSPENDUE sur ce serveur (SASI_DOUBLE_AUTH=0)"},
                {"libelle": "Phrase de passe", "valeur": "15 caractères au moins, "
                 "sans règle de composition (NIST SP 800-63B-4)"},
                {"libelle": "Tentatives", "valeur": "5 échecs tolérés, puis attente "
                 "doublée à chaque échec, jusqu'à 15 min"},
                {"libelle": "Création d'un super-administrateur",
                 "valeur": "en ligne de commande seulement"}]}


@app.put("/api/systeme/reglages")
def modifier_reglages(demande: DemandeReglages, requete: Request):
    try:
        changes = REGLAGES.modifier(demande.reglages, requete.state.session["identifiant"])
    except ValueError as souci:
        raise HTTPException(400, str(souci))
    if changes:
        AUDIT.ajouter("detail_reglages_securite",
                      utilisateur=requete.state.session["identifiant"],
                      details={c: {"avant": v[0], "apres": v[1]} for c, v in changes.items()})
    return {"reglages": REGLAGES.description(), "changes": list(changes),
            "note": "Les nouvelles durées valent pour les sessions ouvertes ensuite."}


# ---------------------------------------------------------------- services
@app.get("/api/etat")
def etat_du_systeme():
    """Ce à quoi le serveur est relié : utile au premier démarrage."""
    return {
        "site": SITE.identifiant,
        "serveur_de_messages": bool(REGISTRE.connecte),
        "base_de_donnees": bool(ADRESSE_BASE),
        "alertes_en_memoire": len(REGISTRE.alertes),
        "equipements_suivis": len(REGISTRE.series),
        "alertes_techniques": len(REGISTRE.techniques),
    }


@app.get("/api/site")
def lire_site():
    """Description du site : zones, familles, équipements."""
    return {"site": {"id": SITE.identifiant, "nom": SITE.nom, "secteur": SITE.secteur},
            "zones": SITE.zones, "familles": SITE.familles,
            "equipements": [dict(SITE.equipements[e]) for e in SITE.liste()]}


@app.get("/api/equipements")
def lire_equipements():
    """Liste des équipements avec leur niveau actuel."""
    return [{"id": identifiant,
             "nom": SITE.nom_equipement(identifiant),
             "zone": SITE.zone(identifiant),
             "famille": SITE.famille(identifiant),
             "criticite": SITE.criticite(identifiant),
             "niveau": REGISTRE.niveaux.get(identifiant, "normal"),
             **derniere_mesure(identifiant)}
            for identifiant in SITE.liste()]


def derniere_mesure(identifiant):
    """Dernière température jugée par l'IA, pour le plan du site (vide sans mesure)."""
    points = REGISTRE.series.get(identifiant)
    if not points:
        return {"t_mesuree": None, "t_attendue": None, "mesure_le": None}
    dernier = points[-1]
    return {"t_mesuree": dernier.get("t_max"), "t_attendue": dernier.get("t_attendue"),
            "mesure_le": dernier.get("secondes")}


@app.get("/api/equipements/{identifiant}/mesures")
def lire_mesures(identifiant: str, heures: int = 24, points: int = 400):
    """Mesures et températures attendues d'un équipement, sur une période."""
    if identifiant not in SITE.equipements:
        raise HTTPException(404, "Équipement inconnu")
    if not ADRESSE_BASE:
        # Sans base, on sert ce que le serveur a gardé en mémoire depuis son démarrage.
        serie = REGISTRE.serie(identifiant, heures, points)
        return {"equipement": identifiant, "source": "memoire",
                "mesures": [{"horodatage": p.get("horodatage"), "t_max": p.get("t_max"),
                             "t_attendue": p.get("t_attendue"), "score": p.get("score"),
                             "niveau": p.get("niveau")} for p in serie]}
    depuis = datetime.now(timezone.utc) - timedelta(hours=heures)
    import psycopg
    with psycopg.connect(ADRESSE_BASE) as connexion, connexion.cursor() as curseur:
        curseur.execute(
            "SELECT m.horodatage, m.t_max, p.t_attendue, p.score, p.niveau"
            " FROM mesure m LEFT JOIN prediction p"
            "   ON p.equipement = m.equipement AND p.horodatage = m.horodatage"
            " WHERE m.equipement = %s AND m.horodatage >= %s"
            " ORDER BY m.horodatage", (identifiant, depuis))
        lignes = reduire(curseur.fetchall(), points)
    return {"equipement": identifiant,
            "mesures": [{"horodatage": l[0].isoformat(), "t_max": l[1],
                         "t_attendue": l[2], "score": l[3], "niveau": l[4]}
                        for l in lignes]}


@app.get("/api/alertes")
def lire_alertes(etat: str | None = None, niveau: str | None = None):
    """Alertes, filtrables par état et par niveau."""
    alertes = REGISTRE.liste_alertes()
    if etat:
        alertes = [a for a in alertes if a.get("etat") == etat]
    if niveau:
        alertes = [a for a in alertes if a.get("niveau") == niveau]
    return alertes


@app.get("/api/alertes/techniques")
def lire_alertes_techniques():
    """Caméras muettes ou figées : un circuit séparé des alertes incendie."""
    return REGISTRE.techniques


@app.get("/api/alertes/{identifiant}")
def lire_alerte(identifiant: str):
    fiche = REGISTRE.alerte(identifiant)
    if fiche is None:
        raise HTTPException(404, "Alerte inconnue")
    return fiche


@app.post("/api/alertes/{equipement}/acquitter")
async def acquitter(equipement: str, demande: Acquittement, requete: Request):
    publier_commande("acquitter", equipement, par=auteur(requete))
    return {"equipement": equipement, "action": "acquitter", "transmise": True}


@app.post("/api/alertes/{equipement}/assigner")
async def assigner(equipement: str, demande: Assignation, requete: Request):
    publier_commande("assigner", equipement, par=auteur(requete), a_qui=demande.a_qui)
    return {"equipement": equipement, "action": "assigner", "transmise": True}


@app.post("/api/alertes/{equipement}/cloturer")
async def cloturer(equipement: str, demande: Cloture, requete: Request):
    if not demande.constat:
        raise HTTPException(400, "Une clôture exige un compte rendu.")
    ouverte = _alerte_ouverte(equipement)
    if ouverte and not demande.bon_ouvert_assume:
        from alertes.interventions import RegistreInterventions
        restants = RegistreInterventions(SITE).ouverts_pour(ouverte["id"])
        if restants:
            raise HTTPException(409, f"Le bon {restants[0]['id']} est encore ouvert : "
                                     "terminez-le, ou confirmez la clôture malgré lui.")
    try:
        publier_commande("cloturer", equipement, par=auteur(requete), constat=demande.constat,
                         justifiee=demande.justifiee,
                         cause_constatee=demande.cause_constatee or None)
    except ValueError as erreur:
        raise HTTPException(400, str(erreur))
    return {"equipement": equipement, "action": "cloturer", "transmise": True}


def _equipement_connu(identifiant):
    if identifiant not in SITE.equipements:
        raise HTTPException(404, "Équipement inconnu")


@app.post("/api/equipements/{identifiant}/maintenance")
def maintenance(identifiant: str, requete: Request, en_maintenance: bool = True,
                demande: DemandeSuspension | None = None):
    """Hors service pour maintenance (A-02). Sans corps : 24 h, motif « Maintenance »."""
    _equipement_connu(identifiant)
    motif = demande.motif if demande else "Maintenance"
    duree_s = demande.duree_min * 60 if demande else None
    try:
        publier_commande("maintenance", identifiant, en_maintenance=en_maintenance,
                         par=auteur(requete), motif=motif, duree_s=duree_s)
    except ValueError as souci:
        raise HTTPException(400, str(souci))
    return {"equipement": identifiant, "en_maintenance": en_maintenance}


@app.post("/api/equipements/{identifiant}/sommeil")
def mettre_en_sommeil(identifiant: str, demande: DemandeSuspension, requete: Request):
    """Alerte connue, traitement en attente : l'équipement se tait, au plus 12 h (A-02)."""
    _equipement_connu(identifiant)
    try:
        publier_commande("sommeil", identifiant, par=auteur(requete), motif=demande.motif,
                         duree_s=demande.duree_min * 60)
    except ValueError as souci:
        raise HTTPException(400, str(souci))
    return {"equipement": identifiant, "sommeil": True}


@app.delete("/api/equipements/{identifiant}/sommeil")
def lever_sommeil(identifiant: str, requete: Request):
    _equipement_connu(identifiant)
    publier_commande("lever", identifiant, par=auteur(requete))
    return {"equipement": identifiant, "sommeil": False}


@app.post("/api/permis-feu")
def ouvrir_permis_feu(demande: DemandePermisFeu, requete: Request):
    """Déclare des travaux par points chauds : les équipements visés sont suspendus,
    sauf seuil fixe d'urgence, jusqu'à l'échéance (A-12)."""
    inconnus = [e for e in demande.equipements if e not in SITE.equipements]
    if inconnus:
        raise HTTPException(404, f"Équipements inconnus : {', '.join(inconnus)}")
    reference = "P-" + secrets.token_hex(3).upper()
    motif = demande.motif + (f" — responsable : {demande.responsable}"
                             if demande.responsable else "")
    try:
        publier_commande("permis_feu", demande.equipements[0], par=auteur(requete),
                         equipements=demande.equipements, motif=motif,
                         duree_s=demande.duree_min * 60, reference=reference)
    except ValueError as souci:
        raise HTTPException(400, str(souci))
    return {"reference": reference, "equipements": demande.equipements,
            "fin_prevue": time.time() + min(demande.duree_min * 60, 12 * 3600)}


@app.delete("/api/permis-feu/{reference}")
def clore_permis_feu(reference: str, requete: Request):
    publier_commande("lever", reference, par=auteur(requete), reference=reference)
    return {"reference": reference, "clos": True}


@app.get("/api/suspensions")
def lire_suspensions():
    """Maintenances, mises en sommeil et permis de feu en cours, et l'historique récent."""
    return {"actives": REGISTRE.suspensions_actives(),
            "journal": list(reversed(REGISTRE.journal_suspensions[-100:])),
            "inondation": REGISTRE.inondation}


@app.get("/api/rapports/performance")
def rapport_performance(jours: int = 7, operateurs: int = 1):
    """Indicateurs ISA-18.2 / EEMUA 191 du système d'alerte (A-01)."""
    from alertes import performance
    jours = min(max(jours, 1), 366)
    fin = time.time()
    REGISTRE.suspensions_actives(fin)
    return performance.calculer(REGISTRE.liste_alertes(), fin - jours * 86400, fin,
                                operateurs, REGISTRE.journal_suspensions)


@app.get("/api/cameras")
def lire_cameras():
    """Caméras du site, avec le nombre d'équipements et de contours."""
    cameras = {}
    for identifiant in SITE.liste():
        nom_camera = SITE.camera(identifiant)
        fiche = cameras.setdefault(nom_camera, {
            "id": nom_camera, "zone": SITE.zone(identifiant),
            "modele": None, "adresse": None, "distance": None, "emissivite": None,
            "etat": "en service", "equipements": 0, "contours": 0,
        })
        fiche["equipements"] += 1

    for technique in REGISTRE.techniques:
        if technique.get("camera") in cameras and technique.get("type") == "camera_muette":
            cameras[technique["camera"]]["etat"] = "muette"

    if ADRESSE_BASE:
        import psycopg
        with psycopg.connect(ADRESSE_BASE) as connexion, connexion.cursor() as curseur:
            curseur.execute("SELECT id, modele, adresse, distance_m, emissivite FROM camera")
            for identifiant, modele, reseau, distance, emissivite in curseur.fetchall():
                if identifiant in cameras:
                    cameras[identifiant].update({"modele": modele, "adresse": reseau,
                                                 "distance": distance, "emissivite": emissivite})
    for identifiant, fiche in cameras.items():
        fiche["contours"] = CONTOURS.nombre(identifiant)
    return sorted(cameras.values(), key=lambda c: c["id"])


class DemandeContours(BaseModel):
    contours: list[dict] = Field(max_length=50)


@app.get("/api/cameras/{camera}/image")
def image_camera(camera: str):
    """Dernière image reçue de la caméra, pour tracer les contours sur le vrai champ."""
    image = REGISTRE.images.get(camera)
    if image is None:
        raise HTTPException(404, "Aucune image reçue de cette caméra.")
    return Response(image["octets"], media_type=f"image/{image.get('format', 'png')}", headers={
        "X-Sasi-Instant": str(image.get("secondes")),
        "X-Sasi-Simulee": "1" if image.get("simulee") else "0"})


@app.get("/api/cameras/{camera}/contours")
def lire_contours(camera: str):
    if camera not in {SITE.camera(e) for e in SITE.liste()}:
        raise HTTPException(404, "Caméra inconnue")
    return CONTOURS.lire(camera)


@app.put("/api/cameras/{camera}/contours")
def enregistrer_contours(camera: str, demande: DemandeContours, requete: Request):
    """Contours tracés à l'écran : validés, conservés, recopiés en base."""
    try:
        fiche = CONTOURS.enregistrer(camera, demande.contours, auteur(requete))
    except KeyError:
        raise HTTPException(404, "Caméra inconnue")
    except ValueError as souci:
        raise HTTPException(400, str(souci))
    if ADRESSE_BASE:
        try:
            import psycopg
            with psycopg.connect(ADRESSE_BASE) as connexion, connexion.cursor() as curseur:
                curseur.execute("DELETE FROM zone_image WHERE camera = %s", (camera,))
                for contour in fiche["contours"]:
                    curseur.execute(
                        "INSERT INTO zone_image (equipement, camera, contour) VALUES (%s, %s, %s)",
                        (contour["equipement"], camera, json.dumps(contour["points"])))
        except Exception as souci:                  # le fichier fait foi
            print(f"Base : contours non recopiés ({souci})", flush=True)
    return fiche


def _minutes_mesurees(depuis, fin):
    """{camera: minutes ayant reçu au moins une mesure}, et le début réel du relevé.

    En base : toute la période. Sans base : la mémoire du serveur (environ
    11 h par équipement), donc depuis la plus ancienne mesure qu'elle garde.
    """
    par_camera = {}
    debut_releve = depuis
    if ADRESSE_BASE:
        import psycopg
        with psycopg.connect(ADRESSE_BASE) as connexion, connexion.cursor() as curseur:
            curseur.execute(
                "SELECT DISTINCT equipement, floor(extract(epoch FROM horodatage) / 60) "
                "FROM mesure WHERE horodatage >= to_timestamp(%s) AND horodatage < to_timestamp(%s)",
                (depuis, fin))
            for equipement, minute in curseur.fetchall():
                if equipement in SITE.equipements:
                    par_camera.setdefault(SITE.camera(equipement), set()).add(int(minute))
        return par_camera, debut_releve, "base"
    plus_ancien = fin
    for equipement, points in REGISTRE.series.items():
        if equipement not in SITE.equipements:
            continue
        for point in points:
            instant = point.get("secondes")
            if instant is None or not depuis <= instant < fin:
                continue
            plus_ancien = min(plus_ancien, instant)
            par_camera.setdefault(SITE.camera(equipement), set()).add(int(instant // 60))
    return par_camera, max(depuis, plus_ancien), "memoire"


def _disponibilite(depuis, fin):
    """Part du temps où chaque caméra a mesuré : (globale en %, détail, origine)."""
    try:
        par_camera, debut_releve, origine = _minutes_mesurees(depuis, fin)
    except Exception as souci:
        print(f"Disponibilité non calculée : {souci}", flush=True)
        return None, [], None
    attendues = max(int((fin - debut_releve) // 60), 1)
    cameras = sorted({SITE.camera(e) for e in SITE.liste()})
    detail = []
    for camera in cameras:
        mesurees = min(len(par_camera.get(camera, ())), attendues)
        manque = attendues - mesurees
        detail.append({"camera": camera, "disponibilite": round(100 * mesurees / attendues, 1),
                       "sansMesure": f"{manque // 60} h {manque % 60:02d}"})
    if not par_camera:
        return None, detail, origine
    globale = round(sum(l["disponibilite"] for l in detail) / len(detail), 1)
    return globale, detail, origine


@app.get("/api/rapports/hebdomadaire")
def rapport_hebdomadaire(jours: int = 7):
    """Bilan de la période : alertes, délais de prise en charge, disponibilité."""
    from alertes.performance import _delai_acquittement

    fin = time.time()
    depuis = fin - jours * 86400
    toutes = REGISTRE.liste_alertes()
    alertes = [a for a in toutes if (a.get("debut") or 0) >= depuis]
    precedentes = sum(1 for a in toutes if depuis - jours * 86400 <= (a.get("debut") or 0) < depuis)
    disponibilite, cameras, origine = _disponibilite(depuis, fin)
    note = ("Disponibilité calculée sur la mémoire du serveur (sans base de données) : "
            "elle ne couvre que les dernières heures." if origine == "memoire" else None)
    if not alertes:
        return {"periode": f"{jours} derniers jours", "alertes": 0,
                "alertesPrecedentes": precedentes, "delaiMedian": None, "delaiMaximum": None,
                "justifiees": 0, "disponibilite": disponibilite, "parZone": [], "exposes": [],
                "cameras": cameras, "note": note}

    par_zone, par_equipement = {}, {}
    for alerte in alertes:
        equipement = alerte.get("equipement")
        zone = SITE.zone(equipement) if equipement in SITE.equipements else 0
        ligne = par_zone.setdefault(zone, {"zone": zone})
        ligne[alerte["niveau"]] = ligne.get(alerte["niveau"], 0) + 1
        fiche = par_equipement.setdefault(equipement, {
            "equipement": equipement, "alertes": 0, "niveau": alerte["niveau"], "duree": "—"})
        fiche["alertes"] += 1

    # délai entre l'ouverture de l'alerte et sa prise en charge, en minutes
    delais = sorted(d / 60 for d in (_delai_acquittement(a) for a in alertes)
                    if d is not None and d >= 0)
    if delais:
        milieu = len(delais) // 2
        mediane = delais[milieu] if len(delais) % 2 else (delais[milieu - 1] + delais[milieu]) / 2
    return {
        "periode": f"{jours} derniers jours",
        "alertes": len(alertes),
        "alertesPrecedentes": precedentes,
        "delaiMedian": round(mediane) if delais else None,
        "delaiMaximum": round(delais[-1]) if delais else None,
        "priseEnCharge": len(delais),
        "justifiees": sum(1 for a in alertes if a.get("justifiee")),
        "disponibilite": disponibilite,
        "parZone": sorted(par_zone.values(), key=lambda l: l["zone"]),
        "exposes": sorted(par_equipement.values(), key=lambda l: -l["alertes"])[:5],
        "cameras": cameras,
        "note": note,
    }


# ---------------------------------------------------------------- modèle de l'IA
SUJET_MODELE = f"sasi/{SITE.identifiant}/modele"


@app.get("/api/modele")
def lire_modele():
    """État du modèle en service : d'où il vient, ce qu'il vaut, ce qu'il a appris."""
    from ia import modeles_en_service

    registre = modeles_en_service.adopter_existant(SITE)
    en_service = next((v for v in registre["versions"]
                       if v["version"] == registre["en_service"]), None)
    from ia import retours as module_retours
    return {"site": SITE.identifiant, "en_service": en_service,
            "versions": registre["versions"],
            "travail": (travail_en_cours() or {}),
            "entrees": _entrees_du_modele(),
            "retours": module_retours.Registre(SITE).resume()}


def _entrees_du_modele():
    """Les informations dont le modèle se sert, telles qu'enregistrées."""
    from ia import modeles_en_service
    fiche = modeles_en_service.dossier(SITE) / "modeles.json"
    if not fiche.exists():
        return []
    return json.loads(fiche.read_text(encoding="utf-8")).get("entrees", [])


def travail_en_cours():
    from ia import travaux
    travail = travaux.en_cours()
    return travail.resume() if travail else None


@app.get("/api/modele/travaux")
def lire_travaux(nombre: int = 10):
    """Les derniers entraînements lancés, le plus récent d'abord."""
    from ia import travaux
    return travaux.liste(nombre)


@app.get("/api/modele/travaux/{identifiant}")
def lire_travail(identifiant: str):
    """Avancement d'un entraînement : étape, progression, journal."""
    from ia import travaux
    fiche = travaux.lire(identifiant)
    if fiche is None:
        raise HTTPException(404, "Travail inconnu")
    return fiche


@app.post("/api/modele/entrainer")
def entrainer(demande: DemandeEntrainement, requete: Request):
    """Lance un entraînement en arrière-plan. La mise en service reste manuelle."""
    from ia import travaux
    try:
        travail = travaux.lancer_entrainement(
            NOM_SITE, auteur(requete), demande.lot_normal, demande.lot_essai)
    except RuntimeError as souci:
        raise HTTPException(409, str(souci))
    return travail.resume()


@app.get("/api/modele/inspection")
def lire_inspection(version: str | None = None):
    """Comment le modèle raisonne : erreurs, appuis, contrôles de bon sens."""
    from ia import modeles_en_service
    examen = modeles_en_service.lire_inspection(SITE, version)
    if examen is None:
        raise HTTPException(404, "Aucune inspection : lancez-la depuis l'écran du modèle.")
    return examen


@app.post("/api/modele/inspecter")
def inspecter_modele(demande: MiseEnService, requete: Request):
    """Inspecte le modèle en service, sans le réentraîner."""
    from ia import travaux
    try:
        travail = travaux.lancer_inspection(NOM_SITE, auteur(requete))
    except RuntimeError as souci:
        raise HTTPException(409, str(souci))
    return travail.resume()


@app.post("/api/modele/essai")
def essai(demande: DemandeEssai):
    """Soumet une situation à l'IA et renvoie sa réaction, pas à pas.

    L'essai est immédiat : quelques centaines de mesures dans le détecteur, sans
    toucher au modèle ni à la surveillance en cours.
    """
    from ia import risque as module_risque
    from outils import essayer as banc

    if demande.equipement not in SITE.equipements:
        raise HTTPException(404, "Équipement inconnu")
    if demande.situation not in banc.SITUATIONS:
        raise HTTPException(400, f"Situation inconnue : {demande.situation}")
    if not 1 <= demande.duree <= 240:
        raise HTTPException(400, "La durée doit tenir entre 1 et 240 minutes.")

    from ia.detection import DetecteurEquipement
    basse, haute = SITE.plage(demande.equipement)
    inspection, urgence = SITE.seuils_fixes(demande.equipement)
    reglage = banc.calibrage_reel(SITE, demande.equipement) or {}
    detecteur = DetecteurEquipement(
        demande.equipement, criticite=SITE.criticite(demande.equipement),
        biais=reglage.get("biais", 0.0), dispersion=reglage.get("dispersion", 1.0),
        seuil_fixe_inspection=inspection, seuil_fixe_urgence=urgence,
        temps_montee_min=SITE.temps_montee_min(demande.equipement))

    depart = (basse + haute) / 2.0
    points = banc.fabriquer(demande.situation, depart, demande.vitesse,
                            demande.duree, haute)
    nom = SITE.nom_equipement(demande.equipement)

    trace, changements = [], []
    for minute, mesuree, attendue in points:
        etat = detecteur.traiter(minute * 60, mesuree, attendue)
        trace.append({"minute": round(minute, 2), "mesuree": round(mesuree, 2),
                      "attendue": round(attendue, 2), "ecart": round(etat["ecart"], 2),
                      "risque": etat["risque_pourcentage"], "niveau": etat["niveau"]})
        if etat["changement"]:
            changements.append({
                "minute": round(minute, 1), "niveau": etat["niveau"],
                "raison": module_risque.expliquer(etat["risque_detail"], nom)})

    return {
        "equipement": demande.equipement, "nom": nom,
        "situation": demande.situation,
        "libelle": banc.SITUATIONS[demande.situation],
        "plage": [basse, haute], "seuil_inspection": inspection,
        "seuil_urgence": urgence, "criticite": SITE.criticite(demande.equipement),
        "calibrage": reglage or None,
        "trace": trace, "changements": changements,
    }


@app.get("/api/modele/situations")
def situations():
    """Les situations que l'on peut soumettre à l'IA."""
    from outils import essayer as banc
    return [{"clef": clef, "libelle": libelle} for clef, libelle in banc.SITUATIONS.items()]


@app.post("/api/modele/versions/{version}/en-service")
def mettre_version_en_service(version: str, demande: MiseEnService, requete: Request):
    """Met une version en service, et demande aux services de la recharger."""
    from ia import modeles_en_service
    try:
        modeles_en_service.mettre_en_service(SITE, version)
    except ValueError as souci:
        raise HTTPException(404, str(souci))

    if CLIENT_MQTT is not None and REGISTRE.connecte:
        CLIENT_MQTT.publish(SUJET_MODELE, json.dumps(
            {"action": "recharger", "version": version, "par": auteur(requete)}), qos=1)
    return {"version": version, "en_service": True,
            "rechargement_demande": bool(REGISTRE.connecte)}


# ---------------------------------------------------------------- retours du terrain
@app.get("/api/retours")
def lire_retours():
    """Ce que les équipes ont corrigé : fausses alertes, manques, alertes confirmées."""
    from ia import retours
    return retours.Registre(SITE).resume()


@app.post("/api/equipements/{identifiant}/manque")
def signaler_manque(identifiant: str, demande: SignalementManque, requete: Request):
    """Déclare un échauffement que l'IA aurait dû signaler.

    C'est la seule erreur qu'aucune alerte ne révèle : sans ce service, le
    modèle ne pourrait jamais apprendre ce qu'il a laissé passer.
    """
    from ia import retours
    if identifiant not in SITE.equipements:
        raise HTTPException(404, "Équipement inconnu")
    if not demande.motif:
        raise HTTPException(400, "Indiquez ce qui a été constaté.")
    try:
        fiche = retours.Registre(SITE).ajouter_manque(
            identifiant, demande.debut, demande.fin, demande.motif, auteur(requete))
    except ValueError as souci:
        raise HTTPException(400, str(souci))
    return fiche


# ---------------------------------------------------------------- preuves (A-03, A-05, A-11)
def _alerte_ouverte(equipement):
    return next((a for a in REGISTRE.liste_alertes()
                 if a.get("equipement") == equipement and a.get("etat") != "cloturee"), None)


def _alerte_ou_404(identifiant):
    fiche = REGISTRE.alerte(identifiant)
    if fiche is None:
        raise HTTPException(404, "Alerte inconnue")
    return fiche


def series_mesures(equipement, debut_s, fin_s):
    """Mesures et températures attendues d'un équipement : [(secondes, mesurée, attendue)]."""
    if ADRESSE_BASE:
        try:
            import psycopg
            with psycopg.connect(ADRESSE_BASE) as connexion, connexion.cursor() as curseur:
                curseur.execute(
                    "SELECT extract(epoch FROM m.horodatage), m.t_max, p.t_attendue"
                    " FROM mesure m LEFT JOIN prediction p"
                    "   ON p.equipement = m.equipement AND p.horodatage = m.horodatage"
                    " WHERE m.equipement = %s AND m.horodatage BETWEEN to_timestamp(%s)"
                    "   AND to_timestamp(%s) ORDER BY m.horodatage",
                    (equipement, debut_s, fin_s))
                return [(float(t), m, a) for t, m, a in curseur.fetchall()]
        except Exception as souci:
            print(f"Base : mesures illisibles ({souci})", flush=True)
    return [(p.get("secondes"), p.get("t_max"), p.get("t_attendue"))
            for p in REGISTRE.series.get(equipement, [])
            if p.get("secondes") is not None and debut_s <= p["secondes"] <= fin_s]


def _purger_captures():
    limite = time.time() - CONSERVATION_CAPTURES_J * 86400
    for chemin in CAPTURES.glob("*"):
        try:
            if chemin.stat().st_mtime < limite:
                chemin.unlink()
        except OSError:
            pass


def capturer(alerte):
    """Fige l'image de la caméra au déclenchement, recadrée sur l'équipement (A-03)."""
    from api import images
    equipement = alerte.get("equipement")
    if equipement not in SITE.equipements:
        return None
    image = REGISTRE.images.get(SITE.camera(equipement))
    if image is None or abs((alerte.get("debut") or time.time()) - image["secondes"]) \
            > FRAICHEUR_IMAGE_S:
        return None
    octets, recadree = images.recadrer(image["octets"], SITE.fiche(equipement).get("cadre_image"))
    CAPTURES.mkdir(parents=True, exist_ok=True)
    (CAPTURES / f"{alerte['id']}.png").write_bytes(octets)
    (CAPTURES / f"{alerte['id']}.json").write_text(json.dumps({
        "alerte": alerte["id"], "camera": image["camera"], "secondes": image["secondes"],
        "recadree": recadree, "simulee": image["simulee"]}), encoding="utf-8")
    _purger_captures()
    return True


def lire_capture(identifiant):
    chemin = CAPTURES / f"{identifiant}.png"
    if not chemin.exists():
        return None
    meta = CAPTURES / f"{identifiant}.json"
    fiche = json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}
    return {**fiche, "octets": chemin.read_bytes()}


def _document_incident(alerte, provisoire):
    from alertes.interventions import RegistreInterventions
    from api import rapports_html
    equipement = alerte["equipement"]
    fiche_eq = dict(SITE.equipements.get(equipement, {}))
    inspection, urgence = (SITE.seuils_fixes(equipement)
                           if equipement in SITE.equipements else (None, None))
    fiche_eq.update(seuil_inspection=inspection, seuil_urgence=urgence,
                    zone=SITE.zone(equipement) if equipement in SITE.equipements else "—")
    debut = (alerte.get("debut") or time.time()) - 3600
    fin = (alerte.get("fin") or time.time()) + 900
    return rapports_html.rapport_incident(
        alerte, fiche_eq, series_mesures(equipement, debut, fin), lire_capture(alerte["id"]),
        RegistreInterventions(SITE).tous(alerte=alerte["id"]), provisoire, SITE.nom)


def figer_rapport(alerte):
    """Rapport d'incident figé à la clôture ; son empreinte entre au journal (A-11)."""
    from api import rapports_html
    document = _document_incident(alerte, provisoire=False)
    RAPPORTS_INCIDENT.mkdir(parents=True, exist_ok=True)
    (RAPPORTS_INCIDENT / f"{alerte['id']}.html").write_text(document, encoding="utf-8")
    AUDIT.ajouter("rapport_incident_fige", utilisateur="systeme", cible=alerte["id"],
                  details={"sha256": rapports_html.empreinte(document)})


def gerer_evenement(evenement, alerte):
    if evenement == "nouvelle":
        capturer(alerte)
    elif evenement == "cloturee":
        figer_rapport(alerte)


REGISTRE.sur_evenement = gerer_evenement


@app.get("/api/alertes/{identifiant}/image")
def image_alerte(identifiant: str):
    capture = lire_capture(identifiant)
    if capture is None:
        raise HTTPException(404, "Aucune image pour cette alerte")
    return Response(capture["octets"], media_type="image/png",
                    headers={"X-Image-Simulee": "1" if capture.get("simulee") else "0"})


@app.get("/api/alertes/{identifiant}/relecture")
def relecture(identifiant: str, minutes: int = 15):
    """Mesures des minutes qui précèdent et suivent le déclenchement (A-03)."""
    alerte = _alerte_ou_404(identifiant)
    minutes = min(max(minutes, 1), 240)
    debut = alerte.get("debut") or time.time()
    points = series_mesures(alerte["equipement"], debut - minutes * 60, debut + minutes * 60)
    return {"alerte": identifiant, "equipement": alerte["equipement"], "debut": debut,
            "image": lire_capture(identifiant) is not None,
            "points": [{"secondes": t, "mesuree": m, "attendue": a} for t, m, a in points]}


@app.get("/api/alertes/{identifiant}/rapport", response_class=HTMLResponse)
def rapport_incident(identifiant: str):
    """Rapport figé à la clôture ; avant, un document provisoire signalé comme tel."""
    fige = RAPPORTS_INCIDENT / f"{identifiant}.html"
    if fige.exists():
        return HTMLResponse(fige.read_text(encoding="utf-8"))
    alerte = _alerte_ou_404(identifiant)
    return HTMLResponse(_document_incident(alerte, provisoire=alerte.get("etat") != "cloturee"))


@app.post("/api/alertes/{equipement}/intervention")
def creer_intervention(equipement: str, demande: NouveauBon, requete: Request):
    from alertes.interventions import RegistreInterventions
    alerte = _alerte_ouverte(equipement)
    if alerte is None:
        raise HTTPException(404, "Aucune alerte ouverte sur cet équipement")
    try:
        bon = RegistreInterventions(SITE).creer(alerte, auteur(requete),
                                                demande.assigne_a or None, demande.consigne)
    except ValueError as souci:
        raise HTTPException(409, str(souci))
    _vers_gmao(bon)
    return bon


@app.get("/api/interventions")
def lire_interventions(statut: str | None = None, alerte: str | None = None):
    from alertes.interventions import RegistreInterventions
    return RegistreInterventions(SITE).tous(statut, alerte)


@app.patch("/api/interventions/{identifiant}")
def modifier_intervention(identifiant: str, demande: ModificationBon, requete: Request):
    from alertes.interventions import RegistreInterventions
    try:
        bon = RegistreInterventions(SITE).modifier(
            identifiant, auteur(requete), demande.statut, demande.assigne_a, demande.travaux,
            demande.pieces, demande.duree_min)
        _vers_gmao(bon)
        return bon
    except KeyError:
        raise HTTPException(404, "Bon inconnu")
    except ValueError as souci:
        raise HTTPException(400, str(souci))


@app.get("/api/rapports/thermographie")
def rapport_thermographie(jours: int = 30, format: str = "json"):
    """Rapport périodique de thermographie (A-07), en JSON ou en page imprimable."""
    from alertes import thermographie
    from alertes.interventions import RegistreInterventions
    from api import rapports_html
    jours = min(max(jours, 1), 366)
    fin = time.time()
    debut = fin - jours * 86400
    series = {e: [(t, m) for t, m, _ in series_mesures(e, debut, fin)] for e in SITE.liste()}
    rapport = thermographie.calculer(
        SITE, series, REGISTRE.liste_alertes(), RegistreInterventions(SITE).tous(),
        REGISTRE.journal_suspensions, debut, fin)
    if format == "html":
        return HTMLResponse(rapports_html.rapport_thermographie(rapport))
    return rapport


# ---------------------------------------------------------------- messages (A-04, A-10)
SECRET_ENTRANT = os.environ.get("SASI_WEBHOOK_SECRET", "")
WHATSAPP_VERIFICATION = os.environ.get("SASI_WHATSAPP_VERIFICATION", "")
WHATSAPP_SECRET_APPLI = os.environ.get("SASI_WHATSAPP_SECRET_APPLI", "")


@app.get("/api/abonnements")
def lire_abonnements():
    from alertes.abonnements import RegistreAbonnements
    return RegistreAbonnements().tous()


@app.put("/api/abonnements")
def remplacer_abonnements(abonnements: list[Abonnement]):
    from alertes.abonnements import RegistreAbonnements
    try:
        return RegistreAbonnements().remplacer([a.model_dump() for a in abonnements],
                                               comptes_connus=set(COMPTES.comptes))
    except ValueError as souci:
        raise HTTPException(400, str(souci))


def acquitter_par_message(telephone, texte, canal):
    """« OK A-0012 » envoyé depuis le téléphone d'un compte : prise en charge en son nom."""
    import re
    from alertes.abonnements import compte_par_telephone
    trouve = re.search(r"\bOK\s*A-?(\d{1,6})\b", texte or "", re.IGNORECASE)
    if not trouve:
        return {"traite": False, "motif": "aucun code « OK A-… » dans le message"}
    identifiant = f"A-{int(trouve.group(1)):04d}"
    compte = compte_par_telephone(COMPTES, telephone)
    if compte is None:
        AUDIT.ajouter("acquitter_par_message", cible=identifiant, reussi=False,
                      details={"canal": canal, "motif": "numéro inconnu"})
        return {"traite": False, "motif": "numéro inconnu"}
    if "prendre_en_charge" not in compte["droits"]:
        return {"traite": False, "motif": "ce compte ne peut pas prendre en charge"}
    alerte = REGISTRE.alerte(identifiant)
    if alerte is None or alerte.get("etat") != "ouverte":
        return {"traite": False, "motif": "alerte inconnue ou déjà prise en charge"}
    publier_commande("acquitter", alerte["equipement"], par=compte["nom"])
    AUDIT.ajouter("acquitter_par_message", utilisateur=compte["identifiant"],
                  role=compte["role"], cible=identifiant, details={"canal": canal})
    return {"traite": True, "alerte": identifiant, "par": compte["identifiant"]}


@app.post("/api/messages/entrant")
def message_entrant(message: MessageEntrant, requete: Request):
    """Réponse SMS transmise par l'opérateur ou l'agrégateur, authentifiée par un secret."""
    import hmac as _hmac
    fourni = requete.headers.get("x-sasi-secret", "")
    if not SECRET_ENTRANT or not _hmac.compare_digest(fourni, SECRET_ENTRANT):
        raise HTTPException(401, "Secret absent ou incorrect.")
    return acquitter_par_message(message.de, message.texte, "sms")


@app.get("/api/messages/whatsapp")
def verifier_whatsapp(requete: Request):
    """Poignée de main de Meta à l'enregistrement du webhook."""
    import hmac as _hmac
    p = requete.query_params
    if (p.get("hub.mode") == "subscribe" and WHATSAPP_VERIFICATION
            and _hmac.compare_digest(p.get("hub.verify_token", ""), WHATSAPP_VERIFICATION)):
        return Response(p.get("hub.challenge", ""), media_type="text/plain")
    raise HTTPException(403, "Jeton de vérification incorrect.")


@app.post("/api/messages/whatsapp")
async def message_whatsapp(requete: Request):
    """Message WhatsApp reçu : signature X-Hub-Signature-256 vérifiée avant tout."""
    import hashlib as _hashlib
    import hmac as _hmac
    corps = await requete.body()
    if not WHATSAPP_SECRET_APPLI:
        raise HTTPException(503, "Webhook WhatsApp non configuré.")
    attendue = "sha256=" + _hmac.new(WHATSAPP_SECRET_APPLI.encode(), corps,
                                     _hashlib.sha256).hexdigest()
    if not _hmac.compare_digest(requete.headers.get("x-hub-signature-256", ""), attendue):
        raise HTTPException(401, "Signature incorrecte.")
    resultats = []
    try:
        donnees = json.loads(corps)
        for entree in donnees.get("entry", []):
            for changement in entree.get("changes", []):
                for message in changement.get("value", {}).get("messages", []):
                    texte = (message.get("text") or {}).get("body", "")
                    resultats.append(acquitter_par_message(message.get("from", ""), texte,
                                                           "whatsapp"))
    except (ValueError, AttributeError):
        raise HTTPException(400, "Message illisible.")
    return {"traites": resultats}


# ---------------------------------------------------------------- IA : causes, questions
@app.get("/api/causes")
def lire_causes():
    """Bibliothèque des signatures de défaillance, par famille (I-02)."""
    from ia import causes
    return {"signatures": {t: {"libelle": e["libelle"], "action": e["action"]}
                           for t, e in causes.BIBLIOTHEQUE.items()},
            # {famille: {défaut: [part de la plage, plancher en °C]}} : l'écran en a besoin
            "par_famille": {f: {t: list(v) for t, v in r.items()}
                            for f, r in causes.PAR_FAMILLE.items()},
            "froid": {t: list(v) for t, v in causes.FROID.items()}}


@app.get("/api/questions")
def lire_questions():
    """Questions de l'IA aux équipes (I-05) : ouvertes, et budget de la semaine."""
    from ia.questions import RegistreQuestions
    registre = RegistreQuestions(SITE)
    toutes = registre.toutes()
    return {"ouvertes": [q for q in toutes if q["statut"] == "ouverte"],
            "recentes": sorted(toutes, key=lambda q: -q["posee_le"])[:20],
            "budget": registre.budget(),
            "posees_cette_semaine": len(registre.posees_cette_semaine())}


@app.post("/api/questions/{identifiant}/reponse")
def repondre_question(identifiant: str, demande: ReponseQuestion, requete: Request):
    from ia.questions import RegistreQuestions
    try:
        question, retour = RegistreQuestions(SITE).repondre(
            identifiant, demande.reponse, auteur(requete))
    except KeyError:
        raise HTTPException(404, "Question inconnue")
    except ValueError as souci:
        raise HTTPException(400, str(souci))
    return {"question": question, "retour": retour}


@app.post("/api/assistant")
def assistant(demande: QuestionAssistant):
    """Assistant de diagnostic (I-07) : réponse tirée des seuls documents du site,
    avec ses sources. Extractif par défaut ; génératif seulement sur réglage explicite."""
    from alertes.interventions import RegistreInterventions
    from ia import assistant as module_assistant
    from ia import causes
    from ia import retours as module_retours
    documents = module_assistant.corpus(
        SITE, REGISTRE.liste_alertes(), RegistreInterventions(SITE).tous(),
        module_retours.Registre(SITE).retours, causes.BIBLIOTHEQUE)
    equipement = demande.equipement if demande.equipement in SITE.equipements else None
    return module_assistant.repondre(demande.question, documents, equipement)


# ---------------------------------------------------------------- SFPP (multigrandeurs)
def _vers_gmao(bon):
    """Recopie le bon dans la GMAO du client, en arrière-plan : jamais bloquant."""
    import threading
    from sfpp import gmao
    threading.Thread(target=gmao.transmettre, args=(bon, SITE.nom), daemon=True).start()


@app.get("/api/sfpp/risque")
def risque_sfpp():
    """Dernière prédiction du moteur SFPP pour chaque équipement (niveau 5)."""
    from sfpp.grandeurs import CLASSES, HORIZONS_MIN
    return {"site": SITE.identifiant, "actif": bool(REGISTRE.risques),
            "equipements": {e: REGISTRE.risques.get(e) for e in SITE.liste()},
            "classes": {c: {"libelle": l, "definition": d} for c, (l, d) in CLASSES.items()},
            "horizons": list(HORIZONS_MIN)}


@app.get("/api/sfpp/equipements/{identifiant}/risque")
def historique_risque_sfpp(identifiant: str, heures: float = 6):
    if identifiant not in SITE.equipements:
        raise HTTPException(404, "Équipement inconnu")
    depuis = time.time() - min(max(heures, 0.1), 24) * 3600
    return [p for p in REGISTRE.historique_risque[identifiant] if p["horodatage"] >= depuis]


@app.get("/api/sfpp/modele")
def modele_sfpp():
    """Versions du moteur SFPP, version en service et rapport de validation."""
    # Chemin calculé ici, sans importer sfpp.moteur : celui-ci charge torch,
    # présent dans le conteneur sfpp mais pas dans celui de l'api.
    # Même convention que MoteurPredictif._dossier.
    dossier = RACINE / "modeles" / f"{SITE.identifiant.lower()}_sfpp"
    registre = dossier / "versions.json"
    versions = json.loads(registre.read_text("utf-8")) if registre.exists() else []
    # le rapport du moteur SFPP, jamais celui du modèle de température du site
    rapport = RACINE / "resultats" / f"rapport_{SITE.identifiant.lower()}_sfpp.md"
    from sfpp import gmao
    return {"versions": versions,
            "en_service": next((v["version"] for v in versions if v["en_service"]), None),
            "rapport": rapport.read_text("utf-8") if rapport.exists() else None,
            "gmao": gmao.depuis_environnement().nom}


@app.get("/api/sfpp/etiquettes")
def etiquettes_sfpp(equipement: str | None = None):
    from sfpp.etiquettes import RegistreEtiquettes
    return list(reversed(RegistreEtiquettes(SITE).toutes(equipement)))[:200]


@app.post("/api/sfpp/etiquettes")
def etiqueter_sfpp(demande: NouvelleEtiquette, requete: Request):
    """Étiquette C0–C4 posée par une équipe : seule source de l'apprentissage en ligne."""
    from sfpp.etiquettes import RegistreEtiquettes
    try:
        fiche = RegistreEtiquettes(SITE).ajouter(
            demande.equipement, demande.debut, demande.fin, demande.classe, auteur(requete),
            demande.origine, demande.scenario, demande.alerte, demande.commentaire)
    except ValueError as souci:
        raise HTTPException(400, str(souci))
    if ADRESSE_BASE:
        try:
            from sfpp.depot import DepotSFPP
            DepotSFPP(ADRESSE_BASE).enregistrer_etiquette(fiche)
        except Exception as souci:
            print(f"Base : étiquette non enregistrée ({souci})")
    return fiche


@app.get("/api/referentiel")
def referentiel():
    """Liste de référence, relue par le jumeau numérique (conventions, 6.6).

    Les noms des équipements n'ont qu'une source : ce service. Le jumeau la relit
    au démarrage plutôt que de recopier la liste, faute de quoi « Z4-ARM-1 » d'un
    côté et « Z4-ARM-01 » de l'autre finissent par se croiser sans se reconnaître.
    """
    from integration.referentiel import depuis_site
    return depuis_site(SITE)


@app.websocket("/ws/temps-reel")
async def temps_reel(connexion: WebSocket):
    """Met les écrans à jour sans recharger la page. Même garde que l'API."""
    if SESSIONS.lire(connexion.cookies.get(COOKIE)) is None and not CONSULTATION_LIBRE:
        await connexion.close(code=4401)
        return
    await connexion.accept()
    ABONNES.add(connexion)
    await connexion.send_text(json.dumps({"type": "niveaux", "niveaux": REGISTRE.niveaux}))
    for fiche in REGISTRE.liste_alertes()[:20]:
        await connexion.send_text(json.dumps({"type": "alerte", "alerte": fiche}))
    try:
        while True:
            await connexion.receive_text()
    except WebSocketDisconnect:
        ABONNES.discard(connexion)


# ---------------------------------------------------------------- interface
# Montée en dernier : les adresses /api et /ws restent prioritaires.
# On sert la version compilée (frontend/dist) si elle existe, sinon la
# démonstration sans compilation (web/).
DOSSIER_INTERFACE = WEB if WEB.exists() else WEB_SIMPLE
if DOSSIER_INTERFACE.exists():
    app.mount("/", StaticFiles(directory=DOSSIER_INTERFACE, html=True), name="interface")
