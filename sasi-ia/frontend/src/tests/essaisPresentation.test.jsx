import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import React from 'react';
import { describe, expect, it, vi } from 'vitest';

import EssaisPresentation from '../ecrans/administration/EssaisPresentation.jsx';
import { FournisseurDonnees } from '../services/donnees.jsx';
import { chargerTout, SourceExemple } from '../services/service.js';

async function donnees(ajouts) {
  const d = await chargerTout(SourceExemple);
  return { ...d, mode: 'serveur', session: { nom: 'Awa', role: 'administrateur' },
    modeEssai: vi.fn().mockResolvedValue({ mode: 'banc', en_direct: false, impose: false }),
    passerelleEssai: vi.fn().mockResolvedValue({ active: false, configuree: true, recus: 0,
      refuses: 0, vu_le: null }),
    ...ajouts };
}

describe('essais et présentation', () => {
  it('passe en mode présentation avec Blender', async () => {
    const changerModeEssai = vi.fn().mockResolvedValue({ mode: 'blender', en_direct: false });
    const D = await donnees({ changerModeEssai });
    render(<FournisseurDonnees donnees={D}><EssaisPresentation /></FournisseurDonnees>);
    expect(await screen.findByRole('radio', { name: /Banc d’essai/ })).toBeDisabled();
    fireEvent.click(screen.getByRole('radio', { name: /Présentation avec Blender/ }));
    await waitFor(() => expect(changerModeEssai).toHaveBeenCalledWith('blender'));
  });

  it('remet à zéro après confirmation et rend compte de ce qui est effacé', async () => {
    const reinitialiserEssais = vi.fn().mockResolvedValue({ effaces: ['boîte noire'],
      copie: '/srv/journaux/remises_a_zero/x', base: 'absente',
      services: { connecteur: true, ia: true, alertes: false } });
    const D = await donnees({ reinitialiserEssais });
    render(<FournisseurDonnees donnees={D}><EssaisPresentation /></FournisseurDonnees>);
    fireEvent.click(await screen.findByRole('button', { name: 'Remettre à zéro les données d’essai' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Tout effacer' }));
    await waitFor(() => expect(reinitialiserEssais).toHaveBeenCalled());
    expect(await screen.findByText(/alertes ✗ \(sans réponse/)).toBeInTheDocument();
  });

  it('interdit la remise à zéro pendant une présentation', async () => {
    const D = await donnees({ modeEssai: vi.fn().mockResolvedValue({ mode: 'blender',
      en_direct: true, impose: false }) });
    render(<FournisseurDonnees donnees={D}><EssaisPresentation /></FournisseurDonnees>);
    expect(await screen.findByRole('button', { name: 'Remettre à zéro les données d’essai' }))
      .toBeDisabled();
  });
});
