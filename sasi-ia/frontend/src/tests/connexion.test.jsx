import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import React from 'react';
import { describe, expect, it, vi } from 'vitest';

import Connexion from '../ecrans/Connexion.jsx';

describe('connexion', () => {
  it('refuse une entrée sans nom', () => {
    const surConnexion = vi.fn();
    render(<Connexion surConnexion={surConnexion} />);
    fireEvent.click(screen.getByText('Entrer'));
    expect(surConnexion).not.toHaveBeenCalled();
    expect(screen.getByRole('alert')).toHaveTextContent(/Indiquez votre nom/);
  });

  it('ouvre la session avec le nom et le rôle choisis', () => {
    const surConnexion = vi.fn();
    render(<Connexion surConnexion={surConnexion} />);
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'Awa N.' } });
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'technicien' } });
    fireEvent.click(screen.getByText('Entrer'));
    expect(surConnexion).toHaveBeenCalledWith('Awa N.', 'technicien');
  });
});

describe('connexion au serveur', () => {
  it('envoie identifiant et phrase de passe', async () => {
    const surConnexion = vi.fn().mockResolvedValue(undefined);
    render(<Connexion mode="serveur" surConnexion={surConnexion} />);
    fireEvent.change(screen.getByLabelText(/Identifiant/), { target: { value: 'Marc.T' } });
    fireEvent.change(screen.getByLabelText(/Phrase de passe/),
      { target: { value: 'lampe verte sous le pont' } });
    fireEvent.click(screen.getByText('Se connecter'));
    expect(surConnexion).toHaveBeenCalledWith('marc.t', 'lampe verte sous le pont');
    await waitFor(() => expect(screen.getByText('Se connecter')).not.toBeDisabled());
  });

  it('affiche le refus du serveur', async () => {
    const surConnexion = vi.fn().mockRejectedValue(
      new Error('Identifiant ou phrase de passe incorrect.'));
    render(<Connexion mode="serveur" surConnexion={surConnexion} />);
    fireEvent.change(screen.getByLabelText(/Identifiant/), { target: { value: 'x' } });
    fireEvent.change(screen.getByLabelText(/Phrase de passe/), { target: { value: 'y' } });
    fireEvent.click(screen.getByText('Se connecter'));
    expect(await screen.findByText(/incorrect/)).toBeInTheDocument();
  });

  it('indique comment créer le premier compte', () => {
    render(<Connexion mode="serveur" surConnexion={vi.fn()}
      information={{ premier_compte_a_creer: true, detail: 'Aucun compte : outils/comptes.py' }} />);
    expect(screen.getByRole('status')).toHaveTextContent(/outils\/comptes.py/);
  });
});
