"""Comptes, phrases de passe, sessions et droits (cahier des améliorations, A-06).

Référentiels appliqués :
  - NIST SP 800-63B-4 (juillet 2025) : phrase de passe d'au moins 15 caractères,
    sans règle de composition ni rotation forcée, refus des mots de passe connus ;
  - OWASP Password Storage : empreinte scrypt (N = 2^17, r = 8, p = 1), sel unique.
    bcrypt est écarté : il tronque silencieusement au-delà de 72 octets, ce qui
    affaiblit précisément les longues phrases de passe que NIST recommande ;
  - OWASP ASVS 5.0, niveau 2 : jeton de session aléatoire de 256 bits, conservé
    côté serveur sous forme d'empreinte, expiration sur inactivité et absolue.

Ce fichier n'utilise que la bibliothèque standard de Python.

Les comptes sont rangés dans comptes/utilisateurs.json, hors de Git, écrit de
façon atomique avec des droits 0600. Le super-administrateur ne se crée qu'en
ligne de commande, jamais par l'application :
    python3 outils/comptes.py creer <identifiant> --nom "<Nom>" --role superadmin
"""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

from api import totp

RACINE = Path(__file__).resolve().parents[1]
DOSSIER_COMPTES = Path(os.environ.get("SASI_COMPTES", RACINE / "comptes"))

# ---------------------------------------------------------------- droits
# Source unique des droits. L'interface en garde une copie pour n'afficher que
# les actions permises ; c'est le serveur qui décide.
ROLES = {
    "technicien": {
        "libelle": "Technicien",
        "droits": ["voir", "prendre_en_charge", "cloturer", "signaler",
                   "intervenir", "repondre_questions", "boite_noire"],
    },
    "securite": {
        "libelle": "Responsable sécurité",
        "droits": ["voir", "prendre_en_charge", "cloturer", "assigner", "rapports",
                   "maintenance", "abonnements", "sommeil", "permis_feu", "signaler",
                   "intervenir", "repondre_questions", "boite_noire"],
    },
    "direction": {
        "libelle": "Direction",
        "droits": ["voir", "rapports"],
    },
    "administrateur": {
        "libelle": "Administrateur",
        "droits": ["voir", "administrer", "abonnements", "maintenance", "rapports",
                   "comptes", "audit", "boite_noire", "banc_essai"],
    },
    # Maître du système (étude des normes, 01/12/2026). Il administre le système
    # et n'exploite pas : aucun droit sur les alertes ni sur le modèle, pas même
    # la lecture des écrans de surveillance (NIST 800-53 AC-5, CIS 5.4, ANSSI R29).
    # Pour l'exploitation, la même personne garde un compte ordinaire.
    "superadmin": {
        "libelle": "Super-administrateur",
        "droits": ["systeme", "comptes", "comptes_privilegies", "audit", "sessions",
                   "journaux_services", "reglages_securite"],
    },
}

def double_authentification_active():
    """SASI_DOUBLE_AUTH=0 la suspend (essais sur le poste de développement). Lue à
    chaque connexion : la rétablir ne demande qu'un redémarrage du serveur. Jamais
    en production : la console système le signale comme point à traiter."""
    return os.environ.get("SASI_DOUBLE_AUTH", "1").strip().lower() not in ("0", "non", "false")


# Rôles à privilèges : double authentification obligatoire, sessions plus courtes,
# création et modification réservées au super-administrateur.
ROLES_PRIVILEGIES = ("administrateur", "superadmin")


def droits_du_role(role):
    return list(ROLES.get(role, {}).get("droits", []))


def a_le_droit(role, droit):
    return droit in droits_du_role(role)


# ---------------------------------------------------------------- phrases de passe
LONGUEUR_MINIMALE = 15        # NIST 800-63B-4 : mot de passe seul facteur
LONGUEUR_MAXIMALE = 128       # NIST : au moins 64 acceptés ; au-delà, déni de service par scrypt

# Mots de passe interdits : les plus répandus, et ceux qui découlent du contexte.
# NIST demande de comparer à une liste de valeurs « connues compromises » ; cette
# liste courte couvre l'essentiel sans fichier de plusieurs mégaoctets.
INTERDITS = {
    "123456789012345", "1234567890123456", "motdepassemotdepasse", "passwordpassword",
    "azertyuiopqsdfgh", "qwertyuiopasdfgh", "aaaaaaaaaaaaaaa", "000000000000000",
    "iloveyouiloveyou", "administrateur123", "surveillance2026", "brasserie123456",
    "cameroun12345678", "douala1234567890", "yaounde123456789",
}
MOTS_DU_CONTEXTE = ("sasi", "surveillance", "brasserie", "smartpredict", "incendie")


def verifier_phrase(phrase, identifiant="", nom=""):
    """Renvoie la liste des raisons de refus ; vide si la phrase est acceptable.

    Aucune règle de composition (majuscule, chiffre, symbole) : NIST 800-63B-4 les
    proscrit, car elles poussent à des mots de passe courts et prévisibles.
    """
    raisons = []
    if not isinstance(phrase, str):
        return ["La phrase de passe est absente."]
    if len(phrase) < LONGUEUR_MINIMALE:
        raisons.append(f"Au moins {LONGUEUR_MINIMALE} caractères : une courte phrase "
                       "facile à retenir convient, par exemple quatre mots.")
    if len(phrase) > LONGUEUR_MAXIMALE:
        raisons.append(f"Au plus {LONGUEUR_MAXIMALE} caractères.")
    minuscule = phrase.lower()
    sans_espace = re.sub(r"\s+", "", minuscule)
    if minuscule in INTERDITS or sans_espace in INTERDITS:
        raisons.append("Cette phrase figure parmi les mots de passe les plus utilisés.")
    if len(set(sans_espace)) <= 3 and sans_espace:
        raisons.append("Trop répétitive.")
    for mot in filter(None, (identifiant.lower(), nom.lower().replace(" ", ""))):
        if len(mot) >= 3 and sans_espace.startswith(mot) and len(sans_espace) - len(mot) < 8:
            raisons.append("Elle ne doit pas se réduire à votre identifiant ou à votre nom.")
            break
    for mot in MOTS_DU_CONTEXTE:
        if sans_espace.startswith(mot) and len(sans_espace) - len(mot) < 8:
            raisons.append("Elle ne doit pas se réduire au nom du système ou du site.")
            break
    return raisons


# Paramètres scrypt (OWASP) : 128 × r × N octets de mémoire, soit 128 Mo.
SCRYPT_N = 2 ** 17
SCRYPT_R = 8
SCRYPT_P = 1
MEMOIRE_MAX = 256 * 1024 * 1024


def _b64(octets):
    return base64.b64encode(octets).decode("ascii")


def empreinte(phrase, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P):
    """Empreinte auto-descriptive : scrypt$<log2 N>$<r>$<p>$<sel>$<valeur>."""
    sel = secrets.token_bytes(16)
    valeur = hashlib.scrypt(phrase.encode("utf-8"), salt=sel, n=n, r=r, p=p,
                            maxmem=MEMOIRE_MAX, dklen=32)
    return f"scrypt${n.bit_length() - 1}${r}${p}${_b64(sel)}${_b64(valeur)}"


def verifier_empreinte(phrase, stockee):
    """Comparaison en temps constant. Une empreinte illisible ne vérifie jamais."""
    try:
        nom, log_n, r, p, sel, valeur = stockee.split("$")
        if nom != "scrypt":
            return False
        calculee = hashlib.scrypt(phrase.encode("utf-8"), salt=base64.b64decode(sel),
                                  n=2 ** int(log_n), r=int(r), p=int(p),
                                  maxmem=MEMOIRE_MAX, dklen=32)
        return hmac.compare_digest(calculee, base64.b64decode(valeur))
    except (ValueError, TypeError, AttributeError):
        return False


# Empreinte de référence pour un identifiant inconnu : la vérification coûte
# alors le même temps, et la réponse ne révèle pas si le compte existe.
_EMPREINTE_FANTOME = None


def _fantome():
    global _EMPREINTE_FANTOME
    if _EMPREINTE_FANTOME is None:
        _EMPREINTE_FANTOME = empreinte(secrets.token_urlsafe(24))
    return _EMPREINTE_FANTOME


# ---------------------------------------------------------------- comptes
IDENTIFIANT_VALIDE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,39}$")
TELEPHONE_VALIDE = re.compile(r"^\+?[0-9 ]{6,20}$")


class Comptes:
    """Registre des comptes, conservé sur disque.

    Données personnelles limitées au strict nécessaire (loi n° 2024/017,
    minimisation) : identifiant, nom affiché, rôle, téléphone pour les alertes,
    date de dernière connexion (revue des comptes inactifs, ISO 27001 A.5.18).

    « console=True » désigne la ligne de commande sur le serveur : seule voie
    pour créer ou modifier un super-administrateur. L'application ne peut pas
    s'en créer un, même avec un compte privilégié volé.
    """

    def __init__(self, dossier=None):
        self.dossier = Path(dossier) if dossier else DOSSIER_COMPTES
        self.chemin = self.dossier / "utilisateurs.json"
        self._verrou = threading.Lock()
        self.comptes = self._lire()
        self._date_lue = self._date_fichier()

    def _lire(self):
        if not self.chemin.exists():
            return {}
        try:
            return json.loads(self.chemin.read_text(encoding="utf-8")).get("comptes", {})
        except (ValueError, OSError):
            return {}

    def recharger(self):
        """Relit le disque : la ligne de commande a pu changer un compte."""
        with self._verrou:
            self.comptes = self._lire()
            self._date_lue = self._date_fichier()

    def _date_fichier(self):
        try:
            return self.chemin.stat().st_mtime_ns
        except OSError:
            return None

    def recharger_si_modifie(self):
        """Un compte créé en ligne de commande est vu sans redémarrer le serveur."""
        if self._date_fichier() != getattr(self, "_date_lue", None):
            self.recharger()

    def _ecrire(self):
        """Écriture atomique : un fichier à moitié écrit ne remplace jamais le bon."""
        self.dossier.mkdir(parents=True, exist_ok=True)
        provisoire = self.chemin.with_suffix(".tmp")
        provisoire.write_text(json.dumps({"comptes": self.comptes}, ensure_ascii=False,
                                         indent=2), encoding="utf-8")
        try:
            os.chmod(provisoire, 0o600)
        except OSError:
            pass
        os.replace(provisoire, self.chemin)
        self._date_lue = self._date_fichier()

    # ---------- lecture ----------
    def existe(self):
        return bool(self.comptes)

    def super_admin_existe(self):
        return bool(self._super_admins_actifs())

    def lire(self, identifiant):
        return self.comptes.get(identifiant)

    def public(self, identifiant):
        """Fiche sans empreinte ni secret : la seule forme qui sort du serveur."""
        fiche = self.comptes.get(identifiant)
        if fiche is None:
            return None
        return {"identifiant": identifiant, "nom": fiche["nom"], "role": fiche["role"],
                "telephone": fiche.get("telephone", ""), "actif": fiche.get("actif", True),
                "cree_le": fiche.get("cree_le"),
                "derniere_connexion": fiche.get("derniere_connexion"),
                "privilegie": fiche["role"] in ROLES_PRIVILEGIES,
                "urgence": bool(fiche.get("urgence")),
                "double_authentification": self.second_facteur_actif(identifiant),
                "codes_secours_restants": len(fiche.get("secours", [])),
                "droits": droits_du_role(fiche["role"])}

    def liste(self):
        return [self.public(i) for i in sorted(self.comptes)]

    # ---------- écriture ----------
    def creer(self, identifiant, nom, role, phrase, telephone="", console=False,
              urgence=False):
        identifiant = (identifiant or "").strip().lower()
        if not IDENTIFIANT_VALIDE.match(identifiant):
            raise ValueError("Identifiant : 2 à 40 caractères, minuscules, chiffres, « . _ - ».")
        if role not in ROLES:
            raise ValueError(f"Rôle inconnu : {role}")
        if role == "superadmin" and not console:
            raise PermissionError("Un super-administrateur ne se crée qu'en ligne de "
                                  "commande, sur le serveur.")
        if urgence and role != "superadmin":
            raise ValueError("Seul un super-administrateur peut être un compte d'urgence.")
        if not (nom or "").strip():
            raise ValueError("Le nom affiché est obligatoire.")
        if telephone and not TELEPHONE_VALIDE.match(telephone):
            raise ValueError("Téléphone illisible : chiffres, espaces et « + » seulement.")
        raisons = verifier_phrase(phrase, identifiant, nom)
        if raisons:
            raise ValueError(" ".join(raisons))
        with self._verrou:
            if identifiant in self.comptes:
                raise ValueError("Cet identifiant existe déjà.")
            self.comptes[identifiant] = {
                "nom": nom.strip(), "role": role, "telephone": telephone or "",
                "actif": True, "empreinte": empreinte(phrase),
                "cree_le": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            if urgence:
                self.comptes[identifiant]["urgence"] = True
            self._ecrire()
        return self.public(identifiant)

    def modifier(self, identifiant, nom=None, role=None, telephone=None, actif=None,
                 console=False):
        with self._verrou:
            fiche = self.comptes.get(identifiant)
            if fiche is None:
                raise KeyError(identifiant)
            if not console and (fiche["role"] == "superadmin" or role == "superadmin"):
                raise PermissionError("Un super-administrateur ne se modifie qu'en ligne de "
                                      "commande, sur le serveur.")
            if role is not None:
                if role not in ROLES:
                    raise ValueError(f"Rôle inconnu : {role}")
                if (fiche["role"] == "administrateur" and role != "administrateur"
                        and self._administrateurs_actifs() == [identifiant]
                        and not self._super_admins_actifs()):
                    raise ValueError("Le dernier administrateur actif ne peut pas changer de rôle.")
                if (fiche["role"] == "superadmin" and role != "superadmin"
                        and self._super_admins_actifs() == [identifiant]):
                    raise ValueError("Le dernier super-administrateur ne peut pas changer de rôle.")
                fiche["role"] = role
            if nom is not None:
                if not nom.strip():
                    raise ValueError("Le nom affiché est obligatoire.")
                fiche["nom"] = nom.strip()
            if telephone is not None:
                if telephone and not TELEPHONE_VALIDE.match(telephone):
                    raise ValueError("Téléphone illisible.")
                fiche["telephone"] = telephone
            if actif is not None:
                if (not actif and fiche["role"] == "administrateur"
                        and self._administrateurs_actifs() == [identifiant]
                        and not self._super_admins_actifs()):
                    raise ValueError("Le dernier administrateur actif ne peut pas être désactivé.")
                if (not actif and fiche["role"] == "superadmin"
                        and self._super_admins_actifs() == [identifiant]):
                    raise ValueError("Le dernier super-administrateur ne peut pas être désactivé.")
                fiche["actif"] = bool(actif)
            self._ecrire()
        return self.public(identifiant)

    def changer_phrase(self, identifiant, phrase):
        with self._verrou:
            fiche = self.comptes.get(identifiant)
            if fiche is None:
                raise KeyError(identifiant)
            raisons = verifier_phrase(phrase, identifiant, fiche["nom"])
            if raisons:
                raise ValueError(" ".join(raisons))
            fiche["empreinte"] = empreinte(phrase)
            self._ecrire()

    def noter_connexion(self, identifiant, instant=None):
        with self._verrou:
            fiche = self.comptes.get(identifiant)
            if fiche is not None:
                fiche["derniere_connexion"] = time.strftime(
                    "%Y-%m-%dT%H:%M:%SZ", time.gmtime(instant or time.time()))
                self._ecrire()

    def _administrateurs_actifs(self):
        return [i for i, f in self.comptes.items()
                if f["role"] == "administrateur" and f.get("actif", True)]

    def _super_admins_actifs(self):
        """Super-administrateurs ordinaires : le compte d'urgence ne compte pas."""
        return [i for i, f in self.comptes.items()
                if f["role"] == "superadmin" and f.get("actif", True) and not f.get("urgence")]

    # ---------- second facteur ----------
    @staticmethod
    def second_facteur_exige(role):
        return role in ROLES_PRIVILEGIES and double_authentification_active()

    def second_facteur_actif(self, identifiant):
        fiche = self.comptes.get(identifiant) or {}
        if fiche.get("urgence"):
            return bool(fiche.get("secours"))
        return bool((fiche.get("totp") or {}).get("secret"))

    def preparer_totp(self, identifiant):
        """Nouveau secret en attente : il ne vaut qu'après un premier code juste."""
        with self._verrou:
            fiche = self.comptes.get(identifiant)
            if fiche is None:
                raise KeyError(identifiant)
            if fiche.get("urgence"):
                raise ValueError("Le compte d'urgence n'utilise que ses codes de secours.")
            secret = fiche.get("totp_attente") or totp.generer_secret()
            fiche["totp_attente"] = secret
            self._ecrire()
        return secret

    def activer_totp(self, identifiant, saisi, instant=None):
        """Valide le secret en attente avec un code. Renvoie les codes de secours,
        lisibles une seule fois."""
        with self._verrou:
            fiche = self.comptes.get(identifiant)
            if fiche is None:
                raise KeyError(identifiant)
            secret = fiche.get("totp_attente")
            if not secret:
                raise ValueError("Aucune activation en cours : recommencez.")
            pas = totp.verifier(secret, saisi, instant=instant)
            if pas is None:
                raise ValueError("Code incorrect : vérifiez l'heure du téléphone, puis "
                                 "saisissez le code affiché maintenant.")
            fiche["totp"] = {"secret": secret, "pas": pas,
                             "depuis": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            fiche.pop("totp_attente", None)
            codes = totp.codes_secours()
            fiche["secours"] = [e for _, e in codes]
            self._ecrire()
        return [c for c, _ in codes]

    def nouveaux_codes_secours(self, identifiant):
        with self._verrou:
            fiche = self.comptes.get(identifiant)
            if fiche is None:
                raise KeyError(identifiant)
            codes = totp.codes_secours()
            fiche["secours"] = [e for _, e in codes]
            self._ecrire()
        return [c for c, _ in codes]

    def verifier_second_facteur(self, identifiant, saisi, instant=None):
        """Renvoie « totp » ou « secours » si le code est bon, sinon None.

        Un code TOTP déjà accepté est refusé ; un code de secours est consommé.
        """
        with self._verrou:
            fiche = self.comptes.get(identifiant)
            if fiche is None or not fiche.get("actif", True):
                return None
            if totp.ressemble_a_un_code_de_secours(saisi):
                cible = totp.empreinte_secours(saisi)
                restants = fiche.get("secours", [])
                trouve = next((e for e in restants if hmac.compare_digest(e, cible)), None)
                if trouve is None:
                    return None
                restants.remove(trouve)
                self._ecrire()
                return "secours"
            reglage = fiche.get("totp") or {}
            if fiche.get("urgence") or not reglage.get("secret"):
                return None
            pas = totp.verifier(reglage["secret"], saisi, reglage.get("pas"), instant)
            if pas is None:
                return None
            reglage["pas"] = pas
            self._ecrire()
            return "totp"

    def reinitialiser_second_facteur(self, identifiant):
        """Téléphone perdu ou changé : le compte devra réactiver à sa prochaine connexion."""
        with self._verrou:
            fiche = self.comptes.get(identifiant)
            if fiche is None:
                raise KeyError(identifiant)
            for champ in ("totp", "totp_attente", "secours"):
                fiche.pop(champ, None)
            self._ecrire()

    # ---------- authentification ----------
    def authentifier(self, identifiant, phrase):
        """Renvoie la fiche publique, ou None. Même durée que le compte existe ou non."""
        fiche = self.comptes.get((identifiant or "").strip().lower())
        if fiche is None:
            verifier_empreinte(phrase or "", _fantome())
            return None
        if not verifier_empreinte(phrase or "", fiche["empreinte"]):
            return None
        if not fiche.get("actif", True):
            return None
        return self.public(identifiant.strip().lower())


# ---------------------------------------------------------------- second facteur en attente
class Defis:
    """Connexion à moitié faite : la phrase est bonne, le code reste à donner.

    Le navigateur ne reçoit qu'un jeton de défi, valable cinq minutes et trois
    essais, et aucune session : sans le code, rien n'est accessible.
    """

    DUREE_S = 300
    ESSAIS = 3

    def __init__(self, horloge=time.time):
        self.horloge = horloge
        self._defis = {}
        self._verrou = threading.Lock()

    def creer(self, identifiant, adresse=None):
        jeton = secrets.token_urlsafe(32)
        with self._verrou:
            maintenant = self.horloge()
            for clef in [c for c, d in self._defis.items() if d["expire"] < maintenant]:
                del self._defis[clef]
            self._defis[hashlib.sha256(jeton.encode()).hexdigest()] = {
                "identifiant": identifiant, "adresse": adresse,
                "expire": maintenant + self.DUREE_S, "essais": 0}
        return jeton

    def lire(self, jeton):
        """Identifiant concerné, ou None si le défi est inconnu, expiré ou épuisé."""
        if not jeton:
            return None
        clef = hashlib.sha256(jeton.encode("ascii", "ignore")).hexdigest()
        with self._verrou:
            defi = self._defis.get(clef)
            if defi is None or defi["expire"] < self.horloge() or defi["essais"] >= self.ESSAIS:
                self._defis.pop(clef, None)
                return None
            defi["essais"] += 1
            return defi["identifiant"]

    def consommer(self, jeton):
        with self._verrou:
            self._defis.pop(hashlib.sha256(jeton.encode("ascii", "ignore")).hexdigest(), None)


# ---------------------------------------------------------------- tentatives
class LimiteurTentatives:
    """Verrouillage progressif après des échecs répétés (OWASP API2:2023).

    Clé = identifiant et adresse, comptés séparément : un attaquant qui change
    d'adresse reste freiné sur le compte, et un compte visé par plusieurs
    adresses aussi. Cinq échecs sont tolérés, puis l'attente double à chaque
    échec : 1 min, 2 min, 4 min… jusqu'à 15 min.
    """

    TOLERES = 5
    BASE_S = 60
    PLAFOND_S = 900

    def __init__(self, horloge=time.time):
        self.horloge = horloge
        self.echecs = {}          # clé -> (nombre, dernier échec)

    def attente(self, *cles):
        """Secondes à attendre avant un nouvel essai, 0 si permis."""
        maintenant = self.horloge()
        plus_longue = 0
        for cle in cles:
            nombre, dernier = self.echecs.get(cle, (0, 0))
            if nombre < self.TOLERES:
                continue
            blocage = min(self.BASE_S * 2 ** (nombre - self.TOLERES), self.PLAFOND_S)
            restant = dernier + blocage - maintenant
            plus_longue = max(plus_longue, restant)
        return max(0, int(plus_longue + 0.999))

    def echec(self, *cles):
        maintenant = self.horloge()
        for cle in cles:
            nombre, _ = self.echecs.get(cle, (0, 0))
            self.echecs[cle] = (nombre + 1, maintenant)

    def succes(self, *cles):
        for cle in cles:
            self.echecs.pop(cle, None)


# ---------------------------------------------------------------- sessions
INACTIVITE_S = int(os.environ.get("SASI_SESSION_INACTIVITE_MIN", "60")) * 60
DUREE_ABSOLUE_S = int(os.environ.get("SASI_SESSION_DUREE_H", "12")) * 3600


class Sessions:
    """Sessions côté serveur. Le navigateur ne détient qu'un jeton opaque.

    Le serveur ne garde que l'empreinte SHA-256 du jeton : une copie de sa
    mémoire ne permet pas d'usurper une session. Un redémarrage déconnecte tout
    le monde, ce qui est acceptable pour une console de surveillance.

    Chaque session porte ses propres durées : un compte privilégié a des
    délais plus courts (réglages de sécurité). Une session à l'étape
    « inscription » n'a aucun droit : elle ne sert qu'à activer le second
    facteur. « confirme_jusqua » marque une identité reconfirmée récemment,
    exigée avant une action sensible.
    """

    def __init__(self, horloge=time.time, inactivite_s=None, duree_absolue_s=None):
        self.horloge = horloge
        self.inactivite_s = inactivite_s or INACTIVITE_S
        self.duree_absolue_s = duree_absolue_s or DUREE_ABSOLUE_S
        self._sessions = {}
        self._verrou = threading.Lock()

    @staticmethod
    def _clef(jeton):
        return hashlib.sha256(jeton.encode("ascii", "ignore")).hexdigest()

    @staticmethod
    def _id_public(clef):
        """Désignation d'une session pour la console : ne permet pas de l'usurper."""
        return clef[:16]

    def ouvrir(self, compte, adresse=None, etape="complete", inactivite_s=None,
               duree_absolue_s=None, second_facteur=None):
        jeton = secrets.token_urlsafe(32)           # 256 bits
        maintenant = self.horloge()
        with self._verrou:
            self._sessions[self._clef(jeton)] = {
                "identifiant": compte["identifiant"], "nom": compte["nom"],
                "role": compte["role"], "ouverte": maintenant, "vue": maintenant,
                "adresse": adresse, "etape": etape, "second_facteur": second_facteur,
                "inactivite_s": inactivite_s or self.inactivite_s,
                "duree_absolue_s": duree_absolue_s or self.duree_absolue_s,
                "confirme_jusqua": 0}
        return jeton

    def _expiree(self, session, maintenant):
        return (maintenant - session["vue"] > session.get("inactivite_s", self.inactivite_s)
                or maintenant - session["ouverte"]
                > session.get("duree_absolue_s", self.duree_absolue_s))

    def lire(self, jeton):
        """Session valide, prolongée, ou None si absente ou expirée."""
        if not jeton:
            return None
        clef = self._clef(jeton)
        maintenant = self.horloge()
        with self._verrou:
            session = self._sessions.get(clef)
            if session is None:
                return None
            if self._expiree(session, maintenant):
                del self._sessions[clef]
                return None
            session["vue"] = maintenant
            droits = (droits_du_role(session["role"])
                      if session.get("etape", "complete") == "complete" else [])
            return dict(session, droits=droits, id=self._id_public(clef))

    def completer(self, jeton, second_facteur=None):
        """Fin de l'inscription au second facteur : la session reçoit ses droits."""
        with self._verrou:
            session = self._sessions.get(self._clef(jeton or ""))
            if session is not None:
                session["etape"] = "complete"
                session["second_facteur"] = second_facteur or session.get("second_facteur")

    def confirmer(self, jeton, duree_s):
        with self._verrou:
            session = self._sessions.get(self._clef(jeton or ""))
            if session is not None:
                session["confirme_jusqua"] = self.horloge() + duree_s

    def fermer(self, jeton):
        if jeton:
            with self._verrou:
                self._sessions.pop(self._clef(jeton), None)

    def fermer_compte(self, identifiant):
        """Après désactivation ou changement de rôle : plus aucune session ouverte."""
        with self._verrou:
            for clef in [c for c, s in self._sessions.items()
                         if s["identifiant"] == identifiant]:
                del self._sessions[clef]

    def fermer_par_id(self, identifiant_public):
        """Fermeture forcée depuis la console. Renvoie le compte visé, ou None."""
        with self._verrou:
            for clef, session in list(self._sessions.items()):
                if self._id_public(clef) == identifiant_public:
                    del self._sessions[clef]
                    return session["identifiant"]
        return None

    def liste(self):
        """Sessions ouvertes, sans jeton ni empreinte complète. Purge les expirées."""
        maintenant = self.horloge()
        with self._verrou:
            for clef in [c for c, s in self._sessions.items() if self._expiree(s, maintenant)]:
                del self._sessions[clef]
            return [{"id": self._id_public(c), "identifiant": s["identifiant"],
                     "nom": s["nom"], "role": s["role"], "adresse": s.get("adresse"),
                     "ouverte": s["ouverte"], "vue": s["vue"], "etape": s.get("etape"),
                     "second_facteur": s.get("second_facteur"),
                     "expire": min(s["vue"] + s.get("inactivite_s", self.inactivite_s),
                                   s["ouverte"] + s.get("duree_absolue_s",
                                                        self.duree_absolue_s))}
                    for c, s in sorted(self._sessions.items(), key=lambda e: -e[1]["vue"])]

    def nombre(self):
        return len(self._sessions)
