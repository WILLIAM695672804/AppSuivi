import { describe, expect, it } from 'vitest';

import { encoderQR } from '../services/qr.js';
import REFERENCE from './qr_reference.json';

// Matrices produites par python-qrcode 7.4.2 (mode octet, correction M, masque imposé).
describe('encodeur de code QR', () => {
  it.each(REFERENCE.map((c) => [c.version, c]))('version %i identique à la référence', (_, c) => {
    const r = encoderQR(c.texte, { masque: c.masque });
    expect(r.version).toBe(c.version);
    expect(r.modules.map((l) => l.map((b) => (b ? '1' : '0')).join(''))).toEqual(c.lignes);
  });

  it('choisit seul un masque et refuse un texte trop long', () => {
    const r = encoderQR('otpauth://totp/SASI:awa?secret=ABC');
    expect(r.masque).toBeGreaterThanOrEqual(0);
    expect(r.modules).toHaveLength(r.taille);
    expect(() => encoderQR('x'.repeat(214))).toThrow(/trop long/);
  });
});
