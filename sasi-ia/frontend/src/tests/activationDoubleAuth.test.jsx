import { render, screen } from '@testing-library/react';
import React from 'react';
import { describe, expect, it, vi } from 'vitest';

vi.mock('../services/session.js', () => ({
  preparerDoubleAuth: vi.fn().mockResolvedValue({
    secret: 'JBSW Y3DP EHPK 3PXP', emetteur: 'SASI', compte: 'awa', chiffres: 6, periode_s: 30,
    adresse: 'otpauth://totp/SASI:awa?secret=JBSWY3DPEHPK3PXP&issuer=SASI&algorithm=SHA1&digits=6&period=30',
  }),
  activerDoubleAuth: vi.fn(),
}));

import ActivationDoubleAuth from '../ecrans/ActivationDoubleAuth.jsx';

describe('activation de la double authentification', () => {
  it('affiche le code QR à scanner et, en secours, la clé à saisir', async () => {
    render(<ActivationDoubleAuth session={{ nom: 'Awa' }} surActivee={() => {}}
      seDeconnecter={() => {}} />);
    const qr = await screen.findByRole('img', { name: 'Code QR à scanner : compte SASI:awa' });
    expect(qr.querySelector('path').getAttribute('d').length).toBeGreaterThan(100);
    expect(screen.getByText('JBSW Y3DP EHPK 3PXP')).toBeInTheDocument();
  });
});
