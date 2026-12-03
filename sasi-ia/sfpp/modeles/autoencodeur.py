"""Module A — autoencodeur en ligne : apprend le comportement normal (PyTorch).

Il reconstruit les variables observées ; l'erreur de reconstruction

    L(x) = (1/n) Σ (x_i − x̂_i)²

mesure l'écart au comportement normal. Elle est rapportée au quantile 99,5 %
des erreurs sur des données normales de validation : A(t) = L(x) / seuil.
A(t) > 1 déclenche une investigation prédictive, pas une alarme incendie.

« En ligne » : partial_fit() poursuit l'apprentissage sur des lots de données
validées normales. Jamais sur toutes les données entrantes : le système
apprendrait à trouver normal un équipement qui se dégrade.
"""

import io

import numpy as np
import torch
from torch import nn

QUANTILE_SEUIL = 0.995


class _Reseau(nn.Module):
    def __init__(self, entrees, cachees=32, goulot=6):
        super().__init__()
        self.encodeur = nn.Sequential(nn.Linear(entrees, cachees), nn.Tanh(),
                                      nn.Linear(cachees, goulot), nn.Tanh())
        self.decodeur = nn.Sequential(nn.Linear(goulot, cachees), nn.Tanh(),
                                      nn.Linear(cachees, entrees))

    def forward(self, x):
        return self.decodeur(self.encodeur(x))


class AutoencodeurEnLigne:
    def __init__(self, entrees, cachees=32, goulot=6, taux=1e-3, graine=0):
        torch.manual_seed(graine)
        self.entrees = entrees
        self.architecture = (cachees, goulot)
        self.reseau = _Reseau(entrees, cachees, goulot)
        self.optimiseur = torch.optim.Adam(self.reseau.parameters(), lr=taux)
        self.seuil = None
        self.vus = 0

    def _pas(self, lot):
        self.reseau.train()
        self.optimiseur.zero_grad()
        perte = nn.functional.mse_loss(self.reseau(lot), lot)
        perte.backward()
        self.optimiseur.step()
        return float(perte.detach())

    def apprendre(self, x, epoques=20, taille_lot=256, graine=0):
        """Apprentissage initial sur des données normales (déjà normalisées)."""
        donnees = torch.as_tensor(np.asarray(x, dtype=np.float32))
        generateur = torch.Generator().manual_seed(graine)
        for _ in range(epoques):
            ordre = torch.randperm(len(donnees), generator=generateur)
            for debut in range(0, len(donnees), taille_lot):
                self._pas(donnees[ordre[debut:debut + taille_lot]])
        self.vus += len(donnees)
        return self

    def partial_fit(self, x, pas=1):
        """Mise à jour incrémentale sur un lot validé normal."""
        lot = torch.as_tensor(np.asarray(x, dtype=np.float32))
        for _ in range(pas):
            self._pas(lot)
        self.vus += len(lot)
        return self

    def erreur(self, x):
        """L(x) pour chaque ligne."""
        self.reseau.eval()
        with torch.no_grad():
            entree = torch.as_tensor(np.asarray(x, dtype=np.float32))
            return ((self.reseau(entree) - entree) ** 2).mean(dim=1).numpy()

    def calibrer(self, x_normal):
        self.seuil = float(max(np.quantile(self.erreur(x_normal), QUANTILE_SEUIL), 1e-6))
        return self

    def score(self, x):
        """A(t) : erreur rapportée au seuil (1 = limite haute du normal)."""
        if self.seuil is None:
            raise RuntimeError("Autoencodeur non calibré.")
        return self.erreur(x) / self.seuil

    def contributions(self, x, colonnes, nombre=3):
        """Variables les plus mal reconstruites : explication du score."""
        self.reseau.eval()
        with torch.no_grad():
            entree = torch.as_tensor(np.asarray(x, dtype=np.float32).reshape(1, -1))
            erreurs = ((self.reseau(entree) - entree) ** 2).numpy()[0]
        ordre = np.argsort(erreurs)[::-1][:nombre]
        total = erreurs.sum() or 1.0
        return [(colonnes[i], float(erreurs[i] / total)) for i in ordre]

    def etat(self):
        tampon = io.BytesIO()
        torch.save(self.reseau.state_dict(), tampon)
        return {"entrees": self.entrees, "architecture": list(self.architecture),
                "seuil": self.seuil, "vus": self.vus,
                "poids": tampon.getvalue()}

    @classmethod
    def depuis_etat(cls, etat):
        cachees, goulot = etat.get("architecture", (32, 6))
        modele = cls(etat["entrees"], cachees, goulot)
        modele.reseau.load_state_dict(torch.load(io.BytesIO(etat["poids"]), weights_only=True))
        modele.seuil, modele.vus = etat["seuil"], etat["vus"]
        return modele
