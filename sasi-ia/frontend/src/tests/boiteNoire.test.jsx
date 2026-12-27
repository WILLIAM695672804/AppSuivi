import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import React from 'react';
import { describe, expect, it, vi } from 'vitest';

import BoiteNoire, { lireCible } from '../ecrans/BoiteNoire.jsx';
import { FournisseurDonnees } from '../services/donnees.jsx';

const TRACE = {
  id: 'Z2-CHE-01-100000-t', moteur: 'temperature', equipement: 'Z2-CHE-01',
  nom: 'La chaudière', secondes: 100, niveau: 'surveillance', niveau_precedent: 'normal',
  recit: ['À 01/01/1970, la caméra mesure 233,6 °C.', 'Décision : normal → surveillance.'],
  calcul: [{ titre: 'Signaux', lignes: [['Score', 4.67, '']] }],
  points: [{ secondes: 90, t_mesuree: 230, t_attendue: 224 }],
  integre: true, empreinte: 'abcdef0123456789abcdef', scelle: { n: 12, conforme: true },
};

function afficher(id = null, trace = TRACE) {
  const D = {
    mode: 'serveur', equipements: [{ id: 'Z2-CHE-01', nom: 'La chaudière' }],
    boiteNoire: vi.fn().mockResolvedValue([{ ...TRACE, recit: undefined }]),
    trace: vi.fn().mockResolvedValue(trace),
  };
  render(<FournisseurDonnees donnees={D}><BoiteNoire id={id} aller={vi.fn()} /></FournisseurDonnees>);
  return D;
}

describe('boîte noire', () => {
  it('raconte la décision, puis montre le calcul sur demande', async () => {
    afficher();
    expect(await screen.findByText(/233,6 °C/)).toBeInTheDocument();
    expect(screen.getByText(/scellée au journal d’audit \(entrée 12\)/)).toBeInTheDocument();
    expect(screen.queryByText('Score')).not.toBeInTheDocument();
    fireEvent.click(screen.getByText('Afficher'));
    expect(screen.getByText('Score')).toBeInTheDocument();
  });

  it('signale une trace modifiée', async () => {
    afficher(null, { ...TRACE, integre: false });
    expect(await screen.findByText(/Trace modifiée/)).toBeInTheDocument();
  });

  it('retrouve la décision d’une alerte', async () => {
    const D = afficher('eq:Z2-CHE-01@100000');
    await waitFor(() => expect(D.trace).toHaveBeenCalledWith(TRACE.id));
    expect(D.boiteNoire).toHaveBeenCalledWith(expect.objectContaining({ equipement: 'Z2-CHE-01' }));
  });
});

describe('lien d’une alerte vers sa décision', () => {
  it('accepte un instant entier ou décimal', () => {
    expect(lireCible('eq:Z4-CHV-01@1798385927490')).toEqual({ equipement: 'Z4-CHV-01', instant: 1798385927.49 });
    expect(lireCible('eq:Z4-CHV-01@1798385927490.168').equipement).toBe('Z4-CHV-01');
    expect(lireCible('Z4-CHV-01-1798385927490-t')).toBeNull();
  });
});
