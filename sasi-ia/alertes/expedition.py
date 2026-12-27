"""Expédition des messages d'alerte, sans modem GSM (A-04, A-10).

Trois canaux, chacun désactivé tant qu'il n'est pas configuré :

  - « journal » (par défaut) : le message est écrit dans journaux/messages.log
    au lieu d'être envoyé. Rien ne coûte, rien ne part ;
  - SMS par l'API d'Orange Cameroun (forfaits en FCFA), ou par tout fournisseur
    qui accepte un appel HTTP (agrégateur) ;
  - WhatsApp Business Platform (Meta), modèles « utilitaire », image jointe.

Réglage par l'environnement, jamais dans le code ni dans Git :

    SASI_SMS_FOURNISSEUR      journal | orange | http
    SASI_ORANGE_ID, SASI_ORANGE_SECRET, SASI_ORANGE_EXPEDITEUR (+2376…)
    SASI_SMS_HTTP_URL, SASI_SMS_HTTP_JETON     (fournisseur générique)
    SASI_WHATSAPP_JETON, SASI_WHATSAPP_NUMERO_ID, SASI_WHATSAPP_MODELE
    SASI_ADRESSE_PUBLIQUE     https://… (lien vers l'alerte dans les messages)

Les jetons ne sont jamais écrits dans un journal ni renvoyés par l'API. Un
échec d'envoi ne lève jamais : il est noté, et l'escalade prendra le relais.
Bibliothèque standard seulement (urllib).
"""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
JOURNAL_MESSAGES = Path(os.environ.get("SASI_JOURNAL_MESSAGES",
                                       RACINE / "journaux" / "messages.log"))
# Trace structurée de chaque envoi (une ligne JSON), lue par l'écran « Messages envoyés ».
# Par défaut à côté de messages.log : rediriger l'un (essais, tests) redirige l'autre.
JOURNAL_ENVOIS = Path(os.environ.get("SASI_JOURNAL_ENVOIS",
                                     JOURNAL_MESSAGES.with_name("envois.jsonl")))
DELAI_RESEAU_S = 10
ATTENTE_IMAGE_S = 10


def _masquer(telephone):
    """+237 699 00 11 22 → +237…1122 : assez pour reconnaître, pas pour divulguer."""
    chiffres = "".join(c for c in telephone if c.isdigit() or c == "+")
    return chiffres[:4] + "…" + chiffres[-4:] if len(chiffres) > 8 else "…"


def motif_du_texte(texte):
    """« SASI URGENCE — … » → « Urgence » ; « SASI RELANCE — … » → « Relance »."""
    mots = str(texte or "").split()
    return mots[1].capitalize() if len(mots) > 1 and mots[0] == "SASI" else "Message"


def consigner_envoi(fiche, chemin=None):
    """Ajoute un envoi au journal structuré. Jamais de numéro complet, jamais d'exception."""
    chemin = Path(chemin) if chemin else JOURNAL_ENVOIS
    ligne = {"horodatage": time.time(), **fiche}
    try:
        chemin.parent.mkdir(parents=True, exist_ok=True)
        with chemin.open("a", encoding="utf-8") as fichier:
            fichier.write(json.dumps(ligne, ensure_ascii=False) + "\n")
    except OSError:
        pass


def lire_envois(limite=200, chemin=None):
    """Derniers envois, du plus récent au plus ancien."""
    chemin = Path(chemin) if chemin else JOURNAL_ENVOIS
    if not chemin.exists():
        return []
    lignes = chemin.read_text("utf-8", errors="replace").splitlines()[-max(1, limite):]
    envois = []
    for ligne in reversed(lignes):
        try:
            envois.append(json.loads(ligne))
        except ValueError:
            continue
    return envois


def _numero_international(telephone, indicatif="237"):
    chiffres = "".join(c for c in telephone if c.isdigit())
    if telephone.strip().startswith("+") or chiffres.startswith(indicatif):
        return "+" + chiffres
    return f"+{indicatif}{chiffres}"


def _appeler(url, corps=None, entetes=None, methode="POST", donnees=None):
    requete = urllib.request.Request(url, method=methode, headers=entetes or {},
                                     data=donnees if donnees is not None else (
                                         json.dumps(corps).encode("utf-8") if corps else None))
    with urllib.request.urlopen(requete, timeout=DELAI_RESEAU_S) as reponse:
        texte = reponse.read().decode("utf-8") or "{}"
        return json.loads(texte)


# ---------------------------------------------------------------- canaux
class CanalJournal:
    nom = "journal"

    def __init__(self, chemin=None):
        self.chemin = Path(chemin) if chemin else JOURNAL_MESSAGES

    def envoyer(self, telephone, texte, image=None):
        ligne = (f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} "
                 f"[{self.nom}] {_masquer(telephone)} : {texte}"
                 + (" [image jointe]" if image else ""))
        print(ligne, flush=True)
        try:
            self.chemin.parent.mkdir(parents=True, exist_ok=True)
            with self.chemin.open("a", encoding="utf-8") as fichier:
                fichier.write(ligne + "\n")
        except OSError:
            pass
        return True


class CanalOrange:
    """API SMS d'Orange (Cameroun) : jeton OAuth 2, puis envoi au format GSMA OneAPI."""
    nom = "sms_orange"
    JETON_URL = "https://api.orange.com/oauth/v3/token"
    ENVOI_URL = "https://api.orange.com/smsmessaging/v1/outbound/{expediteur}/requests"

    def __init__(self, identifiant, secret, expediteur, nom_expediteur="SASI"):
        self.identifiant, self.secret = identifiant, secret
        self.expediteur = _numero_international(expediteur)
        self.nom_expediteur = nom_expediteur
        self._jeton, self._expire = None, 0

    def _jeton_valide(self):
        if self._jeton and time.time() < self._expire - 60:
            return self._jeton
        import base64
        cle = base64.b64encode(f"{self.identifiant}:{self.secret}".encode()).decode()
        reponse = _appeler(self.JETON_URL, entetes={
            "Authorization": f"Basic {cle}",
            "Content-Type": "application/x-www-form-urlencoded"},
            donnees=b"grant_type=client_credentials")
        self._jeton = reponse["access_token"]
        self._expire = time.time() + int(reponse.get("expires_in", 3600))
        return self._jeton

    def envoyer(self, telephone, texte, image=None):
        expediteur = urllib.parse.quote(f"tel:{self.expediteur}", safe="")
        corps = {"outboundSMSMessageRequest": {
            "address": f"tel:{_numero_international(telephone)}",
            "senderAddress": f"tel:{self.expediteur}",
            "senderName": self.nom_expediteur,
            "outboundSMSTextMessage": {"message": texte[:459]}}}
        _appeler(self.ENVOI_URL.format(expediteur=expediteur), corps, {
            "Authorization": f"Bearer {self._jeton_valide()}",
            "Content-Type": "application/json"})
        return True


class CanalHTTP:
    """Fournisseur générique (agrégateur) : POST {telephone, message} avec un jeton."""
    nom = "sms_http"

    def __init__(self, url, jeton):
        self.url, self.jeton = url, jeton

    def envoyer(self, telephone, texte, image=None):
        _appeler(self.url, {"telephone": _numero_international(telephone), "message": texte},
                 {"Authorization": f"Bearer {self.jeton}", "Content-Type": "application/json"})
        return True


class CanalWhatsApp:
    """WhatsApp Business Platform (API Cloud de Meta), modèle « utilitaire ».

    Hors de la fenêtre de 24 h ouverte par l'utilisateur, seul un modèle
    approuvé par Meta peut être envoyé. Le modèle attendu porte une image en
    en-tête et un paramètre de corps : le texte de l'alerte.
    """
    nom = "whatsapp"
    VERSION = "v21.0"

    def __init__(self, jeton, numero_id, modele="alerte_sasi", langue="fr"):
        self.jeton, self.numero_id = jeton, numero_id
        self.modele, self.langue = modele, langue

    def _televerser(self, image):
        frontiere = uuid.uuid4().hex
        corps = (f"--{frontiere}\r\nContent-Disposition: form-data; name=\"messaging_product\""
                 f"\r\n\r\nwhatsapp\r\n--{frontiere}\r\nContent-Disposition: form-data; "
                 f"name=\"type\"\r\n\r\nimage/png\r\n--{frontiere}\r\nContent-Disposition: "
                 f"form-data; name=\"file\"; filename=\"alerte.png\"\r\nContent-Type: image/png"
                 f"\r\n\r\n").encode() + image + f"\r\n--{frontiere}--\r\n".encode()
        reponse = _appeler(f"https://graph.facebook.com/{self.VERSION}/{self.numero_id}/media",
                           entetes={"Authorization": f"Bearer {self.jeton}",
                                    "Content-Type": f"multipart/form-data; boundary={frontiere}"},
                           donnees=corps)
        return reponse["id"]

    def envoyer(self, telephone, texte, image=None):
        composants = [{"type": "body", "parameters": [{"type": "text", "text": texte[:1000]}]}]
        if image:
            composants.insert(0, {"type": "header", "parameters": [
                {"type": "image", "image": {"id": self._televerser(image)}}]})
        corps = {"messaging_product": "whatsapp",
                 "to": _numero_international(telephone).lstrip("+"),
                 "type": "template",
                 "template": {"name": self.modele, "language": {"code": self.langue},
                              "components": composants}}
        _appeler(f"https://graph.facebook.com/{self.VERSION}/{self.numero_id}/messages", corps,
                 {"Authorization": f"Bearer {self.jeton}", "Content-Type": "application/json"})
        return True


class CanalGammu:
    """Modem GSM local (Gammu), pour un site qui en possède un."""
    nom = "sms_gammu"

    def envoyer(self, telephone, texte, image=None):
        import subprocess
        resultat = subprocess.run(["gammu", "sendsms", "TEXT", _numero_international(telephone),
                                   "-text", texte[:459]], capture_output=True, text=True,
                                  timeout=60)
        if resultat.returncode != 0:
            raise OSError("gammu a refusé l'envoi")
        return True


def canaux_configures(environnement=None):
    """Canaux d'après l'environnement. Sans réglage : le journal pour tout."""
    env = environnement if environnement is not None else os.environ
    journal = CanalJournal()
    sms = journal
    fournisseur = env.get("SASI_SMS_FOURNISSEUR", "journal")
    if fournisseur == "orange" and env.get("SASI_ORANGE_ID"):
        sms = CanalOrange(env["SASI_ORANGE_ID"], env.get("SASI_ORANGE_SECRET", ""),
                          env.get("SASI_ORANGE_EXPEDITEUR", ""))
    elif fournisseur == "http" and env.get("SASI_SMS_HTTP_URL"):
        sms = CanalHTTP(env["SASI_SMS_HTTP_URL"], env.get("SASI_SMS_HTTP_JETON", ""))
    elif fournisseur == "gammu":
        sms = CanalGammu()
    whatsapp = journal
    if env.get("SASI_WHATSAPP_JETON") and env.get("SASI_WHATSAPP_NUMERO_ID"):
        whatsapp = CanalWhatsApp(env["SASI_WHATSAPP_JETON"], env["SASI_WHATSAPP_NUMERO_ID"],
                                 env.get("SASI_WHATSAPP_MODELE", "alerte_sasi"))
    return {"sms": sms, "whatsapp": whatsapp}


# ---------------------------------------------------------------- expéditeur
def texte_alerte(alerte, nom_equipement, adresse_publique=""):
    """Message court : niveau, équipement, écart, code de prise en charge."""
    niveau = (alerte.get("niveau") or "alerte").upper()
    ecart = ""
    if alerte.get("t_mesuree") is not None and alerte.get("t_attendue") is not None:
        ecart = f" : {alerte['t_mesuree'] - alerte['t_attendue']:+.0f} °C"
    lien = f" {adresse_publique.rstrip('/')}/#alerte/{alerte['id']}" if adresse_publique else ""
    return (f"SASI {niveau} — {nom_equipement} ({alerte['equipement']}){ecart}. "
            f"Répondez OK {alerte['id']} pour prendre en charge.{lien}")


class Expediteur:
    """Résout les destinataires et envoie sur leurs canaux.

    annuaire(destinataire_logique, niveau, zone) -> [{nom, telephone, canaux}]
    image_de(alerte_id) -> octets PNG ou None (capture figée par l'application)
    """

    def __init__(self, annuaire, canaux=None, image_de=None, attente_image_s=ATTENTE_IMAGE_S,
                 dormir=time.sleep):
        self.annuaire = annuaire
        self.canaux = canaux or canaux_configures()
        self.image_de = image_de
        self.attente_image_s = attente_image_s
        self.dormir = dormir
        self.envois = []              # trace des derniers envois (sans numéro complet)

    def _image(self, alerte):
        """La capture est produite par l'application juste après l'alerte : on l'attend un peu."""
        if not alerte or not self.image_de:
            return None
        for _ in range(int(self.attente_image_s) + 1):
            image = self.image_de(alerte.get("id"))
            if image:
                return image
            self.dormir(1)
        return None

    def envoyer(self, destinataire, texte, alerte=None, niveau=None, zone=None):
        """Renvoie True si au moins un message est parti (ou a été journalisé)."""
        personnes = self.annuaire(destinataire, niveau or (alerte or {}).get("niveau"), zone)
        commun = {"alerte": (alerte or {}).get("id"), "motif": motif_du_texte(texte),
                  "destinataire": destinataire, "niveau": niveau or (alerte or {}).get("niveau")}
        if not personnes:
            self.envois.append({"destinataire": destinataire, "resultat": "personne"})
            consigner_envoi({**commun, "canal": None, "resultat": "aucun destinataire"})
            return False
        image = None
        if any("whatsapp" in p["canaux"] for p in personnes):
            image = self._image(alerte)
        au_moins_un = False
        for personne in personnes:
            for canal_nom in personne["canaux"]:
                canal = self.canaux.get(canal_nom)
                if canal is None:
                    continue
                try:
                    canal.envoyer(personne["telephone"], texte,
                                  image if canal_nom == "whatsapp" else None)
                    au_moins_un = True
                    resultat = "envoye"
                except (urllib.error.URLError, OSError, KeyError, ValueError) as souci:
                    resultat = f"echec : {type(souci).__name__}"
                self.envois.append({"destinataire": destinataire, "canal": canal_nom,
                                    "a": _masquer(personne["telephone"]), "resultat": resultat})
                consigner_envoi({**commun, "nom": personne.get("nom"), "canal": canal_nom,
                                 "a": _masquer(personne["telephone"]),
                                 "image": bool(image) and canal_nom == "whatsapp",
                                 "resultat": resultat})
        del self.envois[:-200]
        return au_moins_un

    def envoyer_en_arriere_plan(self, destinataire, texte, **details):
        """Même envoi, dans un fil à part : attendre une image ou un opérateur lent ne
        doit jamais retarder le traitement des alertes suivantes. Renvoie True : le
        message est confié à l'expédition, son résultat est tracé dans `envois`."""
        import threading
        threading.Thread(target=self.envoyer, args=(destinataire, texte), kwargs=details,
                         daemon=True, name="sasi-envoi").start()
        return True
