"""Connexion de test, second facteur compris, comme le ferait une personne.

Un code TOTP déjà accepté est refusé (protection contre le rejeu). Les tests
se connectent plusieurs fois dans les mêmes 30 secondes : avant chaque code,
on oublie donc le dernier pas accepté. C'est la seule entorse, réservée aux tests.
"""

from api import totp


def _code(serveur, identifiant):
    fiche = serveur.COMPTES.lire(identifiant)
    fiche["totp"]["pas"] = None
    return totp.code(fiche["totp"]["secret"])


def activer(serveur, identifiant):
    """Active le second facteur d'un compte privilégié, hors de l'API."""
    if not serveur.COMPTES.second_facteur_actif(identifiant):
        secret = serveur.COMPTES.preparer_totp(identifiant)
        serveur.COMPTES.activer_totp(identifiant, totp.code(secret))


def connecter(client, serveur, identifiant, phrase):
    """Ouvre une session complète ; renvoie la réponse finale."""
    reponse = client.post("/api/session", json={"identifiant": identifiant, "phrase": phrase})
    if reponse.status_code == 200 and reponse.json().get("etape") == "code":
        reponse = client.post("/api/session/code", json={
            "defi": reponse.json()["defi"], "code": _code(serveur, identifiant)})
    return reponse


def confirmer(client, serveur, identifiant, phrase):
    """Reconfirme l'identité avant une action sensible."""
    reponse = client.post("/api/session/confirmer", json={
        "phrase": phrase, "code": _code(serveur, identifiant)})
    assert reponse.status_code == 200, reponse.text
