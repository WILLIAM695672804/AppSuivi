"""Comptes et journal d'audit, en ligne de commande, sur le serveur.

    ./venv/bin/python outils/comptes.py creer william --nom "William" --role superadmin
    ./venv/bin/python outils/comptes.py creer urgence --nom "Bris de glace" --role superadmin --urgence
    ./venv/bin/python outils/comptes.py liste
    ./venv/bin/python outils/comptes.py phrase william        # nouvelle phrase de passe
    ./venv/bin/python outils/comptes.py double-auth william   # téléphone perdu ou changé
    ./venv/bin/python outils/comptes.py codes urgence         # nouveaux codes de secours
    ./venv/bin/python outils/comptes.py desactiver marc.t
    ./venv/bin/python outils/comptes.py audit                 # vérifie la chaîne, affiche le sceau

La phrase de passe se tape sans écho ; elle n'apparaît ni à l'écran, ni dans
l'historique du terminal.

Le super-administrateur ne se crée et ne se modifie qu'ici : l'application ne
le permet à personne, même à un autre super-administrateur. Avoir la main sur
le serveur est la preuve d'autorité exigée. À sa création, son application
d'authentification est activée sur-le-champ, et ses codes de secours affichés
une seule fois.

Le compte d'urgence (« bris de glace ») n'a pas d'application d'authentification :
ses dix codes de secours, imprimés et mis sous enveloppe scellée, sont son
second facteur. Chaque usage alerte les super-administrateurs.

En production (conteneur) :
    docker compose -f docker-compose.production.yml exec api python outils/comptes.py creer …
"""

import argparse
import getpass
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api import totp  # noqa: E402
from api.audit import JournalAudit  # noqa: E402
from api.comptes import ROLES, ROLES_PRIVILEGIES, Comptes, verifier_phrase  # noqa: E402


def demander_phrase(identifiant, nom):
    while True:
        phrase = getpass.getpass("Phrase de passe (15 caractères au moins) : ")
        raisons = verifier_phrase(phrase, identifiant, nom)
        if raisons:
            print("Refusée : " + " ".join(raisons))
            continue
        if getpass.getpass("Encore une fois : ") != phrase:
            print("Les deux saisies diffèrent.")
            continue
        return phrase


def afficher_codes(codes, urgence=False):
    print()
    print("Codes de secours — chacun ne sert qu'une fois. Ils ne seront plus jamais affichés.")
    for i in range(0, len(codes), 2):
        print("    " + "      ".join(codes[i:i + 2]))
    if urgence:
        print("Imprimez-les, mettez-les sous enveloppe scellée et signée, dans un coffre.")
    else:
        print("Notez-les sur papier et rangez-les loin du téléphone.")
    print()


def activer_application(comptes, identifiant):
    """Affiche le secret, attend un premier code juste, montre les codes de secours."""
    secret = comptes.preparer_totp(identifiant)
    adresse = totp.adresse(secret, identifiant)
    print()
    print("Double authentification : dans votre application (Aegis, FreeOTP, Google")
    print("Authenticator…), ajoutez un compte « par clé de configuration » :")
    print(f"    Compte : {totp.EMETTEUR}:{identifiant}")
    print(f"    Clé    : {totp.presenter(secret)}")
    print("    Type   : basé sur l'heure, 6 chiffres, 30 secondes")
    if shutil.which("qrencode"):
        print("ou scannez ce code :")
        subprocess.run(["qrencode", "-t", "ANSIUTF8", adresse], check=False)
    for _ in range(3):
        saisi = input("Code à 6 chiffres affiché par l'application : ").strip()
        try:
            codes = comptes.activer_totp(identifiant, saisi)
        except ValueError as souci:
            print(f"  {souci}")
            continue
        print("Double authentification active.")
        afficher_codes(codes)
        return True
    print("Activation abandonnée : relancez « outils/comptes.py double-auth "
          f"{identifiant} ». Sans elle, le compte ne pourra rien faire dans l'application.")
    return False


def principal(arguments=None):
    lecteur = argparse.ArgumentParser(description=__doc__,
                                      formatter_class=argparse.RawDescriptionHelpFormatter)
    actions = lecteur.add_subparsers(dest="action", required=True)
    creer = actions.add_parser("creer")
    creer.add_argument("identifiant")
    creer.add_argument("--nom", required=True)
    creer.add_argument("--role", required=True, choices=sorted(ROLES))
    creer.add_argument("--telephone", default="",
                       help="reçoit les alertes de sécurité (super-administrateur)")
    creer.add_argument("--urgence", action="store_true",
                       help="compte de bris de glace : codes de secours seulement")
    actions.add_parser("liste")
    for nom in ("phrase", "double-auth", "codes", "desactiver"):
        actions.add_parser(nom).add_argument("identifiant")
    actions.add_parser("audit")
    options = lecteur.parse_args(arguments)

    comptes = Comptes()
    audit = JournalAudit()
    if options.action in ("phrase", "double-auth", "codes", "desactiver") \
            and comptes.lire(options.identifiant) is None:
        sys.exit(f"Compte inconnu : {options.identifiant}")

    if options.action == "creer":
        secret = demander_phrase(options.identifiant, options.nom)
        try:
            fiche = comptes.creer(options.identifiant, options.nom, options.role, secret,
                                  options.telephone, console=True, urgence=options.urgence)
        except (ValueError, PermissionError) as souci:
            sys.exit(f"Refusé : {souci}")
        audit.ajouter("creer_compte", utilisateur="console", cible=fiche["identifiant"],
                      details={"role": fiche["role"], "urgence": fiche["urgence"]})
        print(f"Compte créé : {fiche['identifiant']} ({ROLES[fiche['role']]['libelle']})")
        if fiche["urgence"]:
            afficher_codes(comptes.nouveaux_codes_secours(fiche["identifiant"]), urgence=True)
        elif fiche["role"] == "superadmin":
            if activer_application(comptes, fiche["identifiant"]):
                audit.ajouter("activer_double_authentification", utilisateur="console",
                              cible=fiche["identifiant"])
        elif fiche["role"] in ROLES_PRIVILEGIES:
            print("La double authentification s'activera à sa première connexion.")
    elif options.action == "liste":
        for fiche in comptes.liste():
            etat = "actif" if fiche["actif"] else "désactivé"
            second = ("urgence" if fiche["urgence"] else
                      "2FA" if fiche["double_authentification"] else
                      "2FA à activer" if fiche["privilegie"] else "")
            print(f"  {fiche['identifiant']:20s} {fiche['role']:15s} {etat:10s} "
                  f"{second:14s} {fiche['nom']}")
        if not comptes.existe():
            print("  Aucun compte.")
    elif options.action == "phrase":
        fiche = comptes.lire(options.identifiant)
        comptes.changer_phrase(options.identifiant,
                               demander_phrase(options.identifiant, fiche["nom"]))
        audit.ajouter("reinitialiser_phrase", utilisateur="console", cible=options.identifiant)
        print("Phrase de passe changée. Les sessions ouvertes seront fermées au redémarrage.")
    elif options.action == "double-auth":
        fiche = comptes.lire(options.identifiant)
        if fiche.get("urgence"):
            sys.exit("Le compte d'urgence n'a pas d'application : utilisez « codes ».")
        comptes.reinitialiser_second_facteur(options.identifiant)
        audit.ajouter("reinitialiser_double_authentification", utilisateur="console",
                      cible=options.identifiant)
        if activer_application(comptes, options.identifiant):
            audit.ajouter("activer_double_authentification", utilisateur="console",
                          cible=options.identifiant)
    elif options.action == "codes":
        fiche = comptes.lire(options.identifiant)
        codes = comptes.nouveaux_codes_secours(options.identifiant)
        audit.ajouter("nouveaux_codes_secours", utilisateur="console", cible=options.identifiant)
        print("Les anciens codes de secours ne valent plus.")
        afficher_codes(codes, urgence=bool(fiche.get("urgence")))
    elif options.action == "desactiver":
        try:
            comptes.modifier(options.identifiant, actif=False, console=True)
        except ValueError as souci:
            sys.exit(f"Refusé : {souci}")
        audit.ajouter("desactiver_compte", utilisateur="console", cible=options.identifiant)
        print(f"Compte désactivé : {options.identifiant}")
    elif options.action == "audit":
        bilan = audit.verifier()
        if bilan["intact"]:
            print(f"Journal intact : {bilan['entrees']} entrées.")
            print("Sceau à recopier hors du serveur :")
            print(json.dumps(bilan["sceau"], ensure_ascii=False, indent=2))
            return 0
        print(f"JOURNAL ALTÉRÉ : {bilan['rupture']}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(principal())
