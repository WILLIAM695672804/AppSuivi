"""Images thermiques : lecture, recadrage et écriture PNG, en Python pur (A-03).

Aucune bibliothèque d'image n'est installée sur le serveur, et la connexion
lente déconseille d'en ajouter une. Le format PNG se lit avec zlib, de la
bibliothèque standard : ce module couvre les PNG 8 bits non entrelacés
(niveaux de gris, gris + alpha, RVB, RVBA), ce que produisent les caméras et
le jumeau. Une image d'un autre format est conservée telle quelle, sans
recadrage.

Le recadrage sur l'équipement n'est pas qu'esthétique : il retire du cliché
les personnes qui passeraient dans le champ (loi n° 2024/017, minimisation).
"""

import struct
import zlib

SIGNATURE = b"\x89PNG\r\n\x1a\n"
CANAUX = {0: 1, 2: 3, 4: 2, 6: 4}       # type de couleur -> nombre de canaux


class FormatNonPris(ValueError):
    """PNG d'un type que ce module ne sait pas lire (16 bits, palette, entrelacé)."""


def _morceaux(octets):
    if not octets.startswith(SIGNATURE):
        raise FormatNonPris("Ce n'est pas une image PNG.")
    position = len(SIGNATURE)
    while position < len(octets):
        longueur, = struct.unpack(">I", octets[position:position + 4])
        genre = octets[position + 4:position + 8]
        yield genre, octets[position + 8:position + 8 + longueur]
        position += 12 + longueur


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def lire_png(octets):
    """Renvoie (largeur, hauteur, canaux, lignes) ; lignes = liste de bytearray."""
    entete, compresse = None, b""
    for genre, donnees in _morceaux(octets):
        if genre == b"IHDR":
            entete = struct.unpack(">IIBBBBB", donnees)
        elif genre == b"IDAT":
            compresse += donnees
    if entete is None:
        raise FormatNonPris("En-tête PNG absent.")
    largeur, hauteur, profondeur, couleur, _, _, entrelace = entete
    if profondeur != 8 or couleur not in CANAUX or entrelace:
        raise FormatNonPris("Seuls les PNG 8 bits non entrelacés sont pris en charge.")
    canaux = CANAUX[couleur]
    brut = zlib.decompress(compresse)
    pas = largeur * canaux
    lignes, precedente = [], bytearray(pas)
    for y in range(hauteur):
        debut = y * (pas + 1)
        filtre = brut[debut]
        ligne = bytearray(brut[debut + 1:debut + 1 + pas])
        for x in range(pas):
            gauche = ligne[x - canaux] if x >= canaux else 0
            haut = precedente[x]
            diagonale = precedente[x - canaux] if x >= canaux else 0
            if filtre == 1:
                ligne[x] = (ligne[x] + gauche) & 0xFF
            elif filtre == 2:
                ligne[x] = (ligne[x] + haut) & 0xFF
            elif filtre == 3:
                ligne[x] = (ligne[x] + ((gauche + haut) >> 1)) & 0xFF
            elif filtre == 4:
                ligne[x] = (ligne[x] + _paeth(gauche, haut, diagonale)) & 0xFF
        lignes.append(ligne)
        precedente = ligne
    return largeur, hauteur, canaux, lignes


def ecrire_png(largeur, hauteur, canaux, lignes):
    couleur = {v: k for k, v in CANAUX.items()}[canaux]
    brut = b"".join(b"\x00" + bytes(ligne) for ligne in lignes)

    def morceau(genre, donnees):
        return (struct.pack(">I", len(donnees)) + genre + donnees
                + struct.pack(">I", zlib.crc32(genre + donnees) & 0xFFFFFFFF))

    return (SIGNATURE
            + morceau(b"IHDR", struct.pack(">IIBBBBB", largeur, hauteur, 8, couleur, 0, 0, 0))
            + morceau(b"IDAT", zlib.compress(brut, 9))
            + morceau(b"IEND", b""))


def recadrer(octets, cadre, marge=0.15):
    """Recadre un PNG sur [x, y, largeur, hauteur], avec une marge relative.

    Renvoie (octets, recadree). Une image illisible ou un cadre absent rendent
    l'image d'origine, sans erreur : l'alerte ne dépend jamais de l'image.
    """
    if not cadre:
        return octets, False
    try:
        largeur, hauteur, canaux, lignes = lire_png(octets)
    except (FormatNonPris, zlib.error, struct.error):
        return octets, False
    x, y, l, h = (int(v) for v in cadre)
    dx, dy = int(l * marge), int(h * marge)
    x0, y0 = max(x - dx, 0), max(y - dy, 0)
    x1, y1 = min(x + l + dx, largeur), min(y + h + dy, hauteur)
    if x1 <= x0 or y1 <= y0:
        return octets, False
    coupees = [ligne[x0 * canaux:x1 * canaux] for ligne in lignes[y0:y1]]
    return ecrire_png(x1 - x0, y1 - y0, canaux, coupees), True


# ---------------------------------------------------------------- thermogramme simulé
def _fer(t):
    """Palette « fer chaud » : noir, violet, rouge, orange, jaune, blanc. t dans [0, 1]."""
    reperes = [(0.0, (0, 0, 20)), (0.25, (90, 0, 120)), (0.5, (200, 30, 40)),
               (0.75, (250, 140, 0)), (0.9, (255, 230, 60)), (1.0, (255, 255, 240))]
    t = min(max(t, 0.0), 1.0)
    for (t0, c0), (t1, c1) in zip(reperes, reperes[1:]):
        if t <= t1:
            k = (t - t0) / (t1 - t0)
            return tuple(int(a + (b - a) * k) for a, b in zip(c0, c1))
    return reperes[-1][1]


def thermogramme(largeur, hauteur, sources, t_fond, t_min=None, t_max=None):
    """Image thermique SIMULÉE pour le jumeau : un fond et des taches chaudes.

    sources : [(x, y, rayon, température)]. Sert à éprouver la chaîne des
    captures sans caméra ; une image simulée est toujours déclarée comme telle.
    """
    temperatures = [t_fond] + [s[3] for s in sources]
    t_min = min(temperatures) - 2 if t_min is None else t_min
    t_max = max(temperatures) + 2 if t_max is None else t_max
    lignes = []
    for y in range(hauteur):
        ligne = bytearray()
        for x in range(largeur):
            t = t_fond
            for sx, sy, rayon, ts in sources:
                d2 = ((x - sx) ** 2 + (y - sy) ** 2) / max(rayon * rayon, 1)
                t = max(t, t_fond + (ts - t_fond) * pow(2.718281828, -d2))
            ligne += bytes(_fer((t - t_min) / max(t_max - t_min, 1e-6)))
        lignes.append(ligne)
    return ecrire_png(largeur, hauteur, 3, lignes)
