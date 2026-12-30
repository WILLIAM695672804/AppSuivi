"""Le conteneur de l'api n'installe ni torch, ni river, ni scikit-learn, ni xgboost (réservés au conteneur sfpp).

Chaque route doit donc fonctionner sans eux : ce test interdit leur import, puis
appelle les routes du moteur SFPP qui ne servent qu'à lire des fichiers.
Défaut corrigé : « Moteur prédictif » (administration) renvoyait une erreur 500
en ligne : la route importait sfpp.moteur, donc torch, pour un simple chemin."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
LOURDS = ("torch", "river", "sklearn", "xgboost")  # scipy y est : lightgbm l'installe

PROGRAMME = r'''
import importlib.abc, sys
LOURDS = %r
class Bloqueur(importlib.abc.MetaPathFinder):
    def find_spec(self, nom, chemin, cible=None):
        if nom.split(".")[0] in LOURDS:
            raise ImportError("absent du conteneur api : " + nom)
sys.meta_path.insert(0, Bloqueur())
sys.path.insert(0, %r)
import api.serveur as s
rep = s.modele_sfpp()
assert set(rep) >= {"versions", "en_service", "rapport", "gmao"}, rep
print("ROUTE-OK")
''' % (LOURDS, str(RACINE))


def test_modele_sfpp_sans_torch():
    temporaire = tempfile.mkdtemp(prefix="api-sans-torch-")
    env = dict(os.environ, SASI_COMPTES=temporaire, SASI_RETOURS=temporaire,
               SASI_AUDIT=str(Path(temporaire) / "audit.jsonl"), SASI_COOKIE_SECURE="0")
    for variable in ("SASI_BASE", "SASI_MQTT"):
        env.pop(variable, None)
    sortie = subprocess.run([sys.executable, "-c", PROGRAMME], capture_output=True, text=True,
                            env=env, cwd=temporaire, timeout=120)
    assert "ROUTE-OK" in sortie.stdout, (sortie.stdout + sortie.stderr)[-1500:]


def test_meme_dossier_que_le_moteur():
    """Le chemin recalculé dans l'api suit la convention de MoteurPredictif._dossier."""
    sys.path.insert(0, str(RACINE))
    texte = (RACINE / "api" / "serveur.py").read_text("utf-8")
    assert 'RACINE / "modeles" / f"{SITE.identifiant.lower()}_sfpp"' in texte
    moteur = (RACINE / "sfpp" / "moteur.py").read_text("utf-8")
    assert '"modeles" / f"{site.identifiant.lower()}_sfpp"' in moteur


if __name__ == "__main__":
    tests = [test_modele_sfpp_sans_torch, test_meme_dossier_que_le_moteur]
    echecs = 0
    for t in tests:
        try:
            t()
            print(f"  OK   {t.__name__}")
        except Exception as e:
            echecs += 1
            print(f"  ECHEC {t.__name__} : {type(e).__name__} {e}")
    print(f"\n{len(tests) - echecs}/{len(tests)} tests réussis")
    sys.exit(1 if echecs else 0)
