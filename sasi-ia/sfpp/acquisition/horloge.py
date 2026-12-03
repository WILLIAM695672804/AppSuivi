"""Contrôle de l'horloge du boîtier par SNTP (RFC 4330), sans dépendance.

Toutes les grandeurs sont fusionnées instant par instant : un boîtier dont
l'horloge dérive de quelques secondes décale ses mesures par rapport aux autres
et fausse la synchronisation (niveau 3). Le boîtier interroge donc un serveur
de temps et signale tout écart supérieur à la tolérance.
"""

import socket
import struct
import time

EPOQUE_NTP = 2208988800            # secondes entre 1900 et 1970
TOLERANCE_S = 0.5


def _instant_ntp(donnees, position):
    secondes, fraction = struct.unpack("!II", donnees[position:position + 8])
    return secondes - EPOQUE_NTP + fraction / 2 ** 32


def ecart(serveur="pool.ntp.org", port=123, delai_s=2.0, horloge=time.time, envoyer=None):
    """Écart (s) entre l'horloge locale et le serveur : positif si le boîtier retarde."""
    demande = b"\x1b" + 47 * b"\0"             # version 3, mode client
    t1 = horloge()
    if envoyer is None:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as prise:
            prise.settimeout(delai_s)
            prise.sendto(demande, (serveur, port))
            reponse, _ = prise.recvfrom(48)
    else:
        reponse = envoyer(demande)
    t4 = horloge()
    t2, t3 = _instant_ntp(reponse, 32), _instant_ntp(reponse, 40)
    return ((t2 - t1) + (t3 - t4)) / 2


def verifier(serveur="pool.ntp.org", tolerance_s=TOLERANCE_S, **options):
    """{ecart_s, conforme, message} ; message d'alerte technique si hors tolérance."""
    try:
        valeur = ecart(serveur, **options)
    except OSError as souci:
        return {"ecart_s": None, "conforme": False,
                "message": f"Serveur de temps {serveur} injoignable ({type(souci).__name__})."}
    conforme = abs(valeur) <= tolerance_s
    return {"ecart_s": round(valeur, 3), "conforme": conforme,
            "message": None if conforme else
            f"Horloge du boîtier décalée de {valeur:+.2f} s : synchroniser (chrony, NTP)."}
