import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import React from 'react';
import { describe, expect, it, vi } from 'vitest';

import BarreHaute from '../composants/BarreHaute.jsx';
import MenuLateral from '../composants/MenuLateral.jsx';
import AlertesTechniques from '../ecrans/administration/AlertesTechniques.jsx';
import Signatures from '../ecrans/administration/Signatures.jsx';
import Assistant from '../ecrans/Assistant.jsx';
import Interventions from '../ecrans/Interventions.jsx';
import Rapports from '../ecrans/Rapports.jsx';
import { FournisseurDonnees } from '../services/donnees.jsx';
import { chargerTout, SourceExemple } from '../services/service.js';

async function donneesExemple(role = 'technicien') {
  const donnees = await chargerTout(SourceExemple);
  donnees.session = { nom: 'Marc T.', role };
  return donnees;
}

const Rendu = ({ donnees, children }) => (
  <FournisseurDonnees donnees={donnees}>{children}</FournisseurDonnees>
);

describe('registre des bons d’intervention (A-05)', () => {
  it('liste les bons ouverts et termine un bon avec ses travaux', async () => {
    const donnees = await donneesExemple();
    const alerte = donnees.alertes[0];
    const bon = await donnees.creerIntervention(alerte.equipement, { consigne: 'Contrôler' }, alerte);
    const aller = vi.fn();
    render(<Rendu donnees={donnees}><Interventions aller={aller} /></Rendu>);
    const ligneDuBon = () => within(screen.getByRole('table')).getByText(bon.id).closest('tr');
    await screen.findByRole('table');
    fireEvent.click(within(ligneDuBon()).getByText('Commencer'));
    await waitFor(() => expect(within(ligneDuBon()).getByText('Terminer')).toBeInTheDocument());
    fireEvent.click(within(ligneDuBon()).getByText('Terminer'));
    const dialogue = screen.getByRole('dialog');
    const terminer = within(dialogue).getByText('Terminer');
    expect(terminer).toBeDisabled();
    fireEvent.change(dialogue.querySelector('textarea'),
      { target: { value: 'Roulement remplacé' } });
    fireEvent.click(terminer);
    await waitFor(() => expect(screen.queryByText(bon.id)).toBeNull());
    fireEvent.click(screen.getByText('Terminés'));
    expect(screen.getAllByText('Roulement remplacé').length).toBeGreaterThan(0);
    fireEvent.click(screen.getByText(`Voir l’alerte ${alerte.id}`));
    expect(aller).toHaveBeenCalledWith('alerte', alerte.id);
  });

  it('ne propose aucune action au consultant', async () => {
    const donnees = await donneesExemple('direction');
    const alerte = donnees.alertes[1];
    await donnees.creerIntervention(alerte.equipement, {}, alerte);
    render(<Rendu donnees={donnees}><Interventions /></Rendu>);
    await screen.findAllByText(/BI-/);
    expect(screen.queryByText('Commencer')).toBeNull();
  });
});

describe('assistant à l’échelle du site (I-07)', () => {
  it('interroge sans équipement imposé et garde la séance', async () => {
    const donnees = await donneesExemple();
    donnees.assistant = vi.fn().mockResolvedValue({
      mode: 'extractif', reponse: 'Deux documents se rapportent à la question.', citees: [],
      sources: [{ id: 'bon:BI-0001', titre: 'Bon BI-0001', extrait: 'Roulement 6205' }],
    });
    render(<Rendu donnees={donnees}><Assistant /></Rendu>);
    const champ = screen.getByRole('textbox');
    fireEvent.change(champ, { target: { value: 'roulements remplacés' } });
    fireEvent.click(screen.getByText('Demander'));
    expect(await screen.findByText('Bon BI-0001')).toBeInTheDocument();
    expect(donnees.assistant).toHaveBeenCalledWith('roulements remplacés', null);
    const premier = donnees.equipements[0];
    fireEvent.change(screen.getByLabelText(/Équipement concerné/), { target: { value: premier.id } });
    fireEvent.change(champ, { target: { value: 'dernière chauffe' } });
    fireEvent.click(screen.getByText('Demander'));
    await waitFor(() => expect(donnees.assistant).toHaveBeenLastCalledWith('dernière chauffe', premier.id));
    expect(await screen.findByText('Questions précédentes de la séance')).toBeInTheDocument();
  });
});

describe('journal des suspensions (A-02, A-12)', () => {
  it('garde la trace d’une mise en sommeil levée', async () => {
    const donnees = await donneesExemple('securite');
    const id = donnees.equipements[2].id;
    await donnees.suspendre('sommeil', id, { motif: 'Attente de pièce', dureeMin: 60 });
    await donnees.suspendre('sommeil', id, { actif: false });
    render(<Rendu donnees={donnees}><Rapports id="suspensions" /></Rendu>);
    expect(await screen.findByText('Attente de pièce')).toBeInTheDocument();
    const ligne = screen.getByText('Attente de pièce').closest('tr');
    expect(within(ligne).getByText('Mise en sommeil')).toBeInTheDocument();
    expect(within(ligne).queryByText(/prévue/)).toBeNull();
  });
});

describe('administration : signatures et alertes techniques (I-02, I-04)', () => {
  it('présente la bibliothèque des signatures par famille', async () => {
    const donnees = await donneesExemple('administrateur');
    donnees.causes = vi.fn().mockResolvedValue({
      signatures: { friction_roulement: { libelle: 'Friction de roulement : x', action: 'Graisser.' } },
      par_famille: { MOT: { friction_roulement: [0.08, 2.5] } }, froid: {},
    });
    render(<Rendu donnees={donnees}><Signatures /></Rendu>);
    expect(await screen.findByText('Friction de roulement : x')).toBeInTheDocument();
    expect(screen.getByText('Moteurs 8 %')).toBeInTheDocument();
  });

  it('distingue la dérive du modèle d’une caméra muette', async () => {
    const donnees = await donneesExemple('administrateur');
    donnees.alertesTechniques = vi.fn().mockResolvedValue([
      { type: 'derive_modele', equipement: donnees.equipements[0].id,
        horodatage: '2026-11-24T08:00:00+00:00', message: 'Modèle à revoir.' },
      { type: 'camera_muette', camera: 'CAM-Z2', secondes: 1795000000,
        message: 'Aucune mesure de CAM-Z2 depuis 12 min.' },
    ]);
    render(<Rendu donnees={donnees}><AlertesTechniques /></Rendu>);
    const tableau = await screen.findByRole('table');
    expect(within(tableau).getByText('Dérive du modèle')).toBeInTheDocument();
    expect(within(tableau).getByText('Caméra muette')).toBeInTheDocument();
    expect(screen.getByText(/dont 1 dérive du modèle/)).toBeInTheDocument();
  });
});

describe('phrase de passe personnelle (NIST SP 800-63B-4)', () => {
  it('exige 15 caractères et une confirmation identique, puis déconnecte', async () => {
    const donnees = await donneesExemple();
    donnees.changerPhrase = vi.fn().mockResolvedValue({ change: true });
    const seDeconnecter = vi.fn();
    render(<Rendu donnees={donnees}><BarreHaute nomSite="Brasserie" mode="serveur" liaison
      session={donnees.session} theme="light" basculerTheme={vi.fn()}
      seDeconnecter={seDeconnecter} /></Rendu>);
    fireEvent.click(screen.getByRole('button', { name: /Mon compte/ }));
    fireEvent.click(screen.getByText('Ma phrase de passe'));
    const dialogue = screen.getByRole('dialog');
    const [ancienne, nouvelle, confirmation] = dialogue.querySelectorAll('input');
    const changer = within(dialogue).getByText('Changer');
    fireEvent.change(ancienne, { target: { value: 'ancienne phrase longue' } });
    fireEvent.change(nouvelle, { target: { value: 'trop courte' } });
    expect(screen.getByText(/Encore 4 caractères/)).toBeInTheDocument();
    fireEvent.change(nouvelle, { target: { value: 'le moulin tourne au matin' } });
    fireEvent.change(confirmation, { target: { value: 'le moulin tourne au soir' } });
    expect(changer).toBeDisabled();
    fireEvent.change(confirmation, { target: { value: 'le moulin tourne au matin' } });
    fireEvent.click(changer);
    await waitFor(() => expect(seDeconnecter).toHaveBeenCalled());
    expect(donnees.changerPhrase).toHaveBeenCalledWith('ancienne phrase longue',
      'le moulin tourne au matin');
  });

  it('n’est pas proposée en démonstration', async () => {
    const donnees = await donneesExemple();
    render(<Rendu donnees={donnees}><BarreHaute nomSite="Brasserie" mode="exemple"
      session={donnees.session} theme="light" basculerTheme={vi.fn()}
      seDeconnecter={vi.fn()} /></Rendu>);
    fireEvent.click(screen.getByRole('button', { name: /Mon compte/ }));
    expect(screen.getByText('Se déconnecter')).toBeInTheDocument();
    expect(screen.queryByText('Ma phrase de passe')).toBeNull();
  });
});

describe('menu principal', () => {
  it('ouvre les interventions et l’assistant à tous les rôles', () => {
    const aller = vi.fn();
    render(<MenuLateral ecran="tableau" aller={aller} nbAlertes={0}
      session={{ nom: 'X', role: 'direction' }} />);
    fireEvent.click(screen.getByText('Interventions'));
    fireEvent.click(screen.getByText('Recherche documentaire'));
    fireEvent.click(screen.getByText('Discussion avec l’IA'));
    expect(aller.mock.calls).toEqual([['interventions'], ['assistant'], ['discussion']]);
  });
});
