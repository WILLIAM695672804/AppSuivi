import { render, screen, waitFor } from '@testing-library/react';
import React from 'react';
import { describe, expect, it, vi } from 'vitest';

import { FournisseurDonnees, useSeries } from '../services/donnees.jsx';
import { convertirAlerte, texteFacteur } from '../services/service.js';

describe('facteurs du moteur de risque', () => {
  it('deviennent des phrases lisibles', () => {
    expect(texteFacteur({ variable: 'temperature_milieu_pente', part: 0.224 }))
      .toBe('temperature milieu pente : 22 % de l’anomalie');
    expect(texteFacteur('la charge augmente la température attendue de 3 °C'))
      .toMatch(/la charge/);
    const alerte = convertirAlerte({ id: 'A-1', facteurs: [{ variable: 'co', part: 0.5 }] });
    expect(alerte.facteurs).toEqual(['co : 50 % de l’anomalie']);
  });
});

function Sonde({ liste }) {
  const series = useSeries(liste, { heures: 24 });
  return <p>{series === null ? 'attente' : series.map((s, i) => `${liste[i].id}:${s.n}`).join(' ')}</p>;
}

describe('séries d’une zone', () => {
  it('ne rend jamais les courbes de l’ancienne liste avec la nouvelle', async () => {
    const serie = vi.fn((e) => Promise.resolve({ n: e.id }));
    const D = { serie };
    const longue = [{ id: 'A' }, { id: 'B' }, { id: 'C' }];
    const courte = [{ id: 'X' }];
    const { rerender } = render(<FournisseurDonnees donnees={D}><Sonde liste={longue} /></FournisseurDonnees>);
    await screen.findByText('A:A B:B C:C');
    rerender(<FournisseurDonnees donnees={D}><Sonde liste={courte} /></FournisseurDonnees>);
    expect(screen.getByText('attente')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText('X:X')).toBeInTheDocument());
  });
});

describe('tri des alertes', () => {
  it('range par gravité, puis la plus récente d’abord', async () => {
    const { trier } = await import('../ecrans/ListeAlertes.jsx');
    const lignes = [{ id: 1, niveau: 'information', debut: 5 }, { id: 2, niveau: 'urgence', debut: 1 },
      { id: 3, niveau: 'urgence', debut: 9 }, { id: 4, niveau: 'inspection', debut: 3 }];
    expect(trier(lignes, { key: 'niveau', dir: 'desc' }).map((l) => l.id)).toEqual([3, 2, 4, 1]);
    expect(trier(lignes, { key: 'debut', dir: 'asc' }).map((l) => l.id)).toEqual([2, 4, 1, 3]);
  });
});

describe('échéance d’une suspension', () => {
  it('donne la date quand ce n’est pas le jour même', async () => {
    const { echeance } = await import('../composants/PanneauSuspension.jsx');
    const maintenant = new Date(2026, 11, 3, 10, 0).getTime();
    expect(echeance(new Date(2026, 11, 3, 14, 5).getTime(), maintenant)).toBe('à 14 h 05');
    expect(echeance(new Date(2026, 11, 4, 14, 5).getTime(), maintenant))
      .toBe('au 04/12/2026 à 14 h 05');
  });
});
