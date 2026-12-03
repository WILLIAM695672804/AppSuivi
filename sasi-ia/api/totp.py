"""Second facteur : codes à usage unique fondés sur le temps (TOTP, RFC 6238).

Pourquoi ce facteur (étude des normes du 01/12/2026) :
  - CIS Controls v8, 6.5, OWASP ASVS 5.0 (6.3.3, niveau 2) et IEC 62443-3-3
    (SR 1.1) exigent une double authentification pour l'administration ;
  - une application d'authentification (Aegis, Google Authenticator, FreeOTP…)
    est gratuite, fonctionne sans réseau ni SMS, et ne demande aucun matériel ;
  - limite assumée : TOTP ne résiste pas à l'hameçonnage en temps réel. Le
    niveau 3 d'ASVS exigerait une clé matérielle (FIDO2), possible plus tard.

Paramètres : SHA-1, 6 chiffres, pas de 30 s — les seuls que toutes les
applications acceptent. Un écart d'un pas (± 30 s) est toléré pour les
horloges imparfaites, et un code déjà utilisé est refusé (rejeu).

Codes de secours : dix codes à usage unique, montrés une seule fois, dont le
serveur ne garde que l'empreinte. Ils servent si le téléphone est perdu, et
sont le seul second facteur du compte d'urgence (« bris de glace »).

Bibliothèque standard seulement.
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
import urllib.parse

PAS_S = 30
CHIFFRES = 6
TOLERANCE_PAS = 1
EMETTEUR = "SASI"
NOMBRE_CODES_SECOURS = 10
ALPHABET_SECOURS = "abcdefghjkmnpqrstuvwxyz23456789"      # sans 0/o, 1/l/i


def generer_secret():
    """160 bits aléatoires, en base 32 sans remplissage (format des applications)."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _octets(secret):
    propre = secret.replace(" ", "").upper()
    return base64.b32decode(propre + "=" * (-len(propre) % 8))


def code(secret, instant=None, pas=None):
    """Code à 6 chiffres pour un instant (ou un numéro de pas) donné."""
    if pas is None:
        pas = int((time.time() if instant is None else instant) // PAS_S)
    condensat = hmac.new(_octets(secret), struct.pack(">Q", pas), hashlib.sha1).digest()
    decalage = condensat[-1] & 0x0F
    valeur = struct.unpack(">I", condensat[decalage:decalage + 4])[0] & 0x7FFFFFFF
    return str(valeur % 10 ** CHIFFRES).zfill(CHIFFRES)


def verifier(secret, saisi, dernier_pas=None, instant=None):
    """Renvoie le numéro de pas reconnu, ou None.

    dernier_pas : dernier pas déjà accepté pour ce compte ; ce pas et les
    précédents sont refusés, ce qui interdit de rejouer un code intercepté.
    """
    saisi = "".join(c for c in str(saisi or "") if c.isdigit())
    if len(saisi) != CHIFFRES or not secret:
        return None
    courant = int((time.time() if instant is None else instant) // PAS_S)
    trouve = None
    for pas in range(courant - TOLERANCE_PAS, courant + TOLERANCE_PAS + 1):
        # on parcourt toute la fenêtre : la durée ne dépend pas de la position
        if hmac.compare_digest(code(secret, pas=pas), saisi):
            trouve = pas
    if trouve is None or (dernier_pas is not None and trouve <= dernier_pas):
        return None
    return trouve


def adresse(secret, compte, emetteur=EMETTEUR):
    """Adresse otpauth:// que les applications savent lire (code QR ou lien)."""
    etiquette = urllib.parse.quote(f"{emetteur}:{compte}")
    parametres = urllib.parse.urlencode({"secret": secret, "issuer": emetteur,
                                         "algorithm": "SHA1", "digits": CHIFFRES,
                                         "period": PAS_S})
    return f"otpauth://totp/{etiquette}?{parametres}"


def presenter(secret):
    """Secret groupé par quatre caractères, pour une saisie à la main sans erreur."""
    return " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))


# ---------------------------------------------------------------- codes de secours
def _normaliser_secours(saisi):
    return "".join(c for c in str(saisi or "").lower() if c.isalnum())


def empreinte_secours(saisi):
    # 50 bits d'aléa par code : une empreinte rapide suffit, aucun dictionnaire
    # ne peut le retrouver, contrairement à une phrase de passe choisie.
    return hashlib.sha256(_normaliser_secours(saisi).encode("ascii")).hexdigest()


def codes_secours(nombre=NOMBRE_CODES_SECOURS):
    """[(code lisible, empreinte)] : le code se montre une fois, l'empreinte se garde."""
    resultat = []
    for _ in range(nombre):
        brut = "".join(secrets.choice(ALPHABET_SECOURS) for _ in range(10))
        lisible = f"{brut[:5]}-{brut[5:]}"
        resultat.append((lisible, empreinte_secours(lisible)))
    return resultat


def ressemble_a_un_code_de_secours(saisi):
    return len(_normaliser_secours(saisi)) == 10 and not str(saisi).strip().isdigit()
