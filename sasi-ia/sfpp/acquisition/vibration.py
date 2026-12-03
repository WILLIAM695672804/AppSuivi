"""Extraction locale des caractéristiques vibratoires, au boîtier (niveau 2).

L'accéléromètre est échantillonné jusqu'à 25,6 kHz : transmettre le signal brut
saturerait la liaison. Le document recommande d'« extraire certaines
caractéristiques localement, puis de transmettre les indicateurs utiles au
modèle central ». On transmet donc, par fenêtre d'une seconde :

  - la valeur efficace globale (10 Hz – 10 kHz), en mm/s ;
  - l'énergie de quatre bandes, exprimée en valeur efficace par bande :
      1. 10–30 Hz       balourd, désalignement (1× et 2× la rotation)
      2. 30–200 Hz      transmission, courroie, frottement
      3. 200–2 000 Hz   défauts de roulement (fréquences caractéristiques)
      4. 2–10 kHz       chocs de roulement à un stade précoce
  - le facteur de crête et le kurtosis, sensibles aux chocs.

Calcul par transformée de Fourier avec fenêtre de Hann et égalité de Parseval.
"""

import numpy as np

BANDES_HZ = ((10, 30), (30, 200), (200, 2000), (2000, 10000))


def caracteristiques(signal, fs):
    """Indicateurs d'une fenêtre de signal de vitesse vibratoire (mm/s)."""
    x = np.asarray(signal, dtype=float)
    x = x - x.mean()
    n = len(x)
    if n < 64:
        raise ValueError("Fenêtre trop courte pour l'analyse vibratoire.")
    fenetre = np.hanning(n)
    spectre = np.fft.rfft(x * fenetre)
    frequences = np.fft.rfftfreq(n, 1 / fs)
    # densité d'énergie corrigée de la fenêtre : la somme redonne la variance
    puissance = np.abs(spectre) ** 2 / (np.sum(fenetre ** 2) * n) * 2
    puissance[0] /= 2
    if n % 2 == 0:
        puissance[-1] /= 2
    resultat = {}
    for rang, (bas, haut) in enumerate(BANDES_HZ, start=1):
        dans = (frequences >= bas) & (frequences < min(haut, fs / 2))
        resultat[f"vib_bande_{rang}"] = float(np.sqrt(puissance[dans].sum()))
    utile = (frequences >= BANDES_HZ[0][0]) & (frequences < min(BANDES_HZ[-1][1], fs / 2))
    resultat["vibration_rms"] = float(np.sqrt(puissance[utile].sum()))
    efficace = np.sqrt(np.mean(x ** 2))
    resultat["facteur_crete"] = float(np.max(np.abs(x)) / efficace) if efficace else 0.0
    resultat["kurtosis"] = float(np.mean(x ** 4) / efficace ** 4) if efficace else 0.0
    return resultat
