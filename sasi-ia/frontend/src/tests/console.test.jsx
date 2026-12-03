import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import React from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import ConfirmationIdentite from '../composants/ConfirmationIdentite.jsx';
import Connexion from '../ecrans/Connexion.jsx';
import Utilisateurs from '../ecrans/administration/Utilisateurs.jsx';
import ConsoleSysteme from '../ecrans/systeme/ConsoleSysteme.jsx';
import { FournisseurDonnees } from '../services/donnees.jsx';
import { appelerServeur, chargerTout, SourceExemple } from '../services/service.js';
import { estConsoleSysteme, ROLES } from '../services/session.js';

const SUPERADMIN = { identifiant: 'william', nom: 'William', role: 'superadmin',
  droits: ROLES.superadmin.droits, etape: 'complete' };

function reponse(corps, status = 200) {
  return Promise.resolve(new Response(JSON.stringify(corps), {
    status, headers: { 'Content-Type': 'application/json' } }));
}

const VUE = {
  comptes: { total: 4, actifs: 4, par_role: { technicien: 2, superadmin: 1, administrateur: 1 },
    privilegies: 2, privilegies_sans_double_auth: ['adm'], inactifs: [], urgence: [] },
  revue: { derniere: null, en_retard: true, periodicite_j: 90 },
  connexions_24h: { reussies: 3, echecs: 7, adresses_en_echec: ['10.0.0.9'] },
  sessions: { ouvertes: 2 },
  journal: { intact: true, entrees: 42, rupture: null, cle: false },
  stockage: { part_occupee: 0.5, libre_octets: 1e10, alerte: false, seuil: 0.8,
    fichiers: { audit: 2048, comptes: 512 } },
  evenements_securite: [],
};

afterEach(() => { vi.restoreAllMocks(); });

describe('connexion d’un compte privilégié', () => {
  it('demande le code après la phrase de passe', async () => {
    const surConnexion = vi.fn().mockResolvedValue({ etape: 'code', defi: 'd1' });
    const surCode = vi.fn().mockResolvedValue(undefined);
    render(<Connexion mode="serveur" surConnexion={surConnexion} surCode={surCode} />);
    fireEvent.change(screen.getByLabelText(/Identifiant/), { target: { value: 'william' } });
    fireEvent.change(screen.getByLabelText(/Phrase de passe/),
      { target: { value: 'quatre mots dans le vent' } });
    fireEvent.click(screen.getByText('Se connecter'));
    const champ = await screen.findByLabelText(/Code/);
    fireEvent.change(champ, { target: { value: '123 456' } });
    fireEvent.click(screen.getByText('Valider'));
    await waitFor(() => expect(surCode).toHaveBeenCalledWith('d1', '123 456'));
  });

  it('parle de l’enveloppe scellée au compte d’urgence', async () => {
    const surConnexion = vi.fn().mockResolvedValue({ etape: 'code', defi: 'd2', urgence: true });
    render(<Connexion mode="serveur" surConnexion={surConnexion} surCode={vi.fn()} />);
    fireEvent.change(screen.getByLabelText(/Identifiant/), { target: { value: 'urgence' } });
    fireEvent.change(screen.getByLabelText(/Phrase de passe/), { target: { value: 'x'.repeat(20) } });
    fireEvent.click(screen.getByText('Se connecter'));
    expect(await screen.findByText(/enveloppe scellée/)).toBeInTheDocument();
  });
});

describe('action sensible', () => {
  it('demande la confirmation, puis rejoue l’action', async () => {
    const appels = [];
    vi.spyOn(window, 'fetch').mockImplementation((chemin, options) => {
      appels.push(`${options?.method} ${chemin}`);
      if (chemin === '/api/session/confirmer') return reponse({ confirme: true });
      const deja = appels.filter((a) => a === 'PUT /api/systeme/reglages').length;
      return deja === 1 ? reponse({ detail: 'Confirmez', confirmation_requise: true }, 428)
        : reponse({ changes: ['duree_h'] });
    });
    render(<ConfirmationIdentite />);
    const promesse = appelerServeur('PUT', '/api/systeme/reglages', { reglages: { duree_h: 8 } });
    const dialogue = await screen.findByRole('dialog', { name: /Confirmez votre identité/ });
    const [phrase, code] = dialogue.querySelectorAll('input');
    fireEvent.change(phrase, { target: { value: 'quatre mots dans le vent' } });
    fireEvent.change(code, { target: { value: '123456' } });
    fireEvent.click(screen.getByText('Confirmer'));
    await expect(promesse).resolves.toEqual({ changes: ['duree_h'] });
    expect(appels).toEqual(['PUT /api/systeme/reglages', 'POST /api/session/confirmer',
      'PUT /api/systeme/reglages']);
  });

  it('refuse sans personne pour confirmer', async () => {
    vi.spyOn(window, 'fetch').mockImplementation(
      () => reponse({ detail: 'Confirmez' }, 428));
    await expect(appelerServeur('POST', '/api/utilisateurs', {})).rejects.toThrow(/Confirmez/);
  });
});

describe('console du super-administrateur', () => {
  it('est réservée au rôle qui administre sans exploiter', () => {
    expect(estConsoleSysteme(SUPERADMIN)).toBe(true);
    expect(estConsoleSysteme({ role: 'administrateur', droits: ROLES.administrateur.droits }))
      .toBe(false);
  });

  it('montre ce qui est à traiter', async () => {
    vi.spyOn(window, 'fetch').mockImplementation((chemin) => (
      chemin === '/api/systeme/securite' ? reponse(VUE) : reponse({})));
    render(<ConsoleSysteme session={SUPERADMIN} theme="light" basculerTheme={vi.fn()}
      seDeconnecter={vi.fn()} />);
    expect(await screen.findByText('Comptes privilégiés sans double authentification'))
      .toBeInTheDocument();
    expect(screen.getByText('Journal d’audit sans clé de scellement')).toBeInTheDocument();
    expect(screen.getByText('Revue des comptes à faire')).toBeInTheDocument();
    expect(screen.queryByText('Alertes')).not.toBeInTheDocument();
  });

  it('ne propose jamais de créer un super-administrateur', async () => {
    vi.spyOn(window, 'fetch').mockImplementation((chemin) => (
      chemin === '/api/utilisateurs' ? reponse([{ ...SUPERADMIN, actif: true, privilegie: true,
        double_authentification: true, codes_secours_restants: 10 }]) : reponse(VUE)));
    window.location.hash = '#console/comptes';
    render(<ConsoleSysteme session={SUPERADMIN} theme="light" basculerTheme={vi.fn()}
      seDeconnecter={vi.fn()} />);
    fireEvent.click(await screen.findByText('Créer un compte'));
    const options = [...screen.getByRole('dialog').querySelectorAll('option')].map((o) => o.value);
    expect(options).toContain('administrateur');
    expect(options).not.toContain('superadmin');
    expect(screen.getByText('votre compte')).toBeInTheDocument();
    window.location.hash = '';
  });
});

describe('administrateur', () => {
  it('ne crée que des comptes ordinaires', async () => {
    const donnees = await chargerTout(SourceExemple);
    render(
      <FournisseurDonnees donnees={{ ...donnees, session: { nom: 'Adm', role: 'administrateur' } }}>
        <Utilisateurs />
      </FournisseurDonnees>,
    );
    fireEvent.click(screen.getByText('Créer un compte'));
    const options = [...screen.getByRole('dialog').querySelectorAll('option')].map((o) => o.value);
    expect(options).toContain('technicien');
    expect(options).not.toContain('administrateur');
    expect(options).not.toContain('superadmin');
  });
});
