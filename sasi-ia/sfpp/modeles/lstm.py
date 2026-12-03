"""Module C — LSTM : prévision temporelle des grandeurs (PyTorch).

À partir des dernières minutes (séquence de 30 pas d'une minute), le réseau
prévoit la température critique de l'équipement à +5, +15 et +30 minutes. Il
apprend la tendance, la vitesse d'augmentation et les relations avec les autres
variables (courant, vibration, charge).

Indicateur de dérive temporelle (entrée de la fusion) :

    T(t) = max_h (T̂(t+h) − T_haute) / (T_feu − T_haute), borné à [0, 1]

où T_haute est la limite haute de la plage normale et T_feu le critère
d'inflammation de l'équipement.
"""

import io

import numpy as np
import torch
from torch import nn

HORIZONS_MIN = (5, 15, 30)
LONGUEUR = 30


class _Reseau(nn.Module):
    def __init__(self, entrees, cachees=32, sorties=len(HORIZONS_MIN)):
        super().__init__()
        self.lstm = nn.LSTM(entrees, cachees, batch_first=True)
        self.tete = nn.Linear(cachees, sorties)

    def forward(self, x):
        sortie, _ = self.lstm(x)
        return self.tete(sortie[:, -1, :])


def sequences(x, cible, longueur=LONGUEUR, horizons=HORIZONS_MIN, pas_min=1, valides=None):
    """Fenêtres glissantes (N, longueur, variables) et cibles futures (N, horizons),
    exprimées en écart à la dernière valeur connue."""
    x = np.asarray(x, dtype=np.float32)
    cible = np.asarray(cible, dtype=np.float32)
    decalages = [h // pas_min for h in horizons]
    fin = len(x) - max(decalages)
    indices = np.arange(longueur - 1, fin)
    if valides is not None:
        indices = indices[np.asarray(valides)[indices]]
    fenetres = np.stack([x[i - longueur + 1:i + 1] for i in indices]) if len(indices) else \
        np.zeros((0, longueur, x.shape[1]), dtype=np.float32)
    futurs = np.stack([cible[indices + d] - cible[indices] for d in decalages], axis=1) \
        if len(indices) else np.zeros((0, len(horizons)), dtype=np.float32)
    return fenetres, futurs, indices


class PrevisionLSTM:
    def __init__(self, entrees, cachees=32, taux=2e-3, graine=0):
        torch.manual_seed(graine)
        self.entrees = entrees
        self.reseau = _Reseau(entrees, cachees)
        self.optimiseur = torch.optim.Adam(self.reseau.parameters(), lr=taux)
        self.echelle = 1.0

    def apprendre(self, fenetres, futurs, epoques=8, taille_lot=256, graine=0):
        futurs = np.asarray(futurs, dtype=np.float32)
        self.echelle = float(max(np.std(futurs), 1e-3))
        x = torch.as_tensor(np.asarray(fenetres, dtype=np.float32))
        y = torch.as_tensor(futurs / self.echelle)
        generateur = torch.Generator().manual_seed(graine)
        self.reseau.train()
        for _ in range(epoques):
            ordre = torch.randperm(len(x), generator=generateur)
            for debut in range(0, len(x), taille_lot):
                lot = ordre[debut:debut + taille_lot]
                self.optimiseur.zero_grad()
                perte = nn.functional.smooth_l1_loss(self.reseau(x[lot]), y[lot])
                perte.backward()
                self.optimiseur.step()
        return self

    def prevoir(self, fenetres, taille_lot=4096):
        """Variation prévue de la grandeur cible à +5, +15, +30 min (N, 3)."""
        self.reseau.eval()
        sorties = []
        with torch.no_grad():
            x = torch.as_tensor(np.asarray(fenetres, dtype=np.float32))
            for debut in range(0, len(x), taille_lot):
                sorties.append(self.reseau(x[debut:debut + taille_lot]).numpy())
        return (np.concatenate(sorties) if sorties else np.zeros((0, 3))) * self.echelle

    def etat(self):
        tampon = io.BytesIO()
        torch.save(self.reseau.state_dict(), tampon)
        return {"entrees": self.entrees, "echelle": self.echelle, "poids": tampon.getvalue()}

    @classmethod
    def depuis_etat(cls, etat):
        modele = cls(etat["entrees"])
        modele.reseau.load_state_dict(torch.load(io.BytesIO(etat["poids"]), weights_only=True))
        modele.echelle = etat["echelle"]
        return modele


def derive_temporelle(actuelle, variations, haute, critere):
    """T(t) ∈ [0, 1] : proximité prévue du critère d'inflammation."""
    prevue = np.asarray(actuelle)[:, None] + np.asarray(variations)
    return np.clip((prevue.max(axis=1) - haute) / max(critere - haute, 1e-6), 0.0, 1.0)
