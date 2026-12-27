import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import RapportMarkdown from '../composants/RapportMarkdown.jsx';
import { ArriveeAlerte, ArriveeQuestion, ATraiter } from '../composants/Signalements.jsx';
import Discussion from '../ecrans/Discussion.jsx';
import Administration from '../ecrans/administration/index.jsx';
import QuestionsIA from '../ecrans/administration/QuestionsIA.jsx';
import { FournisseurDonnees } from '../services/donnees.jsx';
import { chargerTout, SourceExemple } from '../services/service.js';

const QUESTION = { id: 'Q-0007', equipement: 'Z3-PTR-01', statut: 'ouverte',
  texte: 'La pompe de transfert a chauffé de +5,1 °C pendant 22 min. Était-ce normal ?' };

async function donneesDe(role, ajouts = {}) {
  const donnees = await chargerTout(SourceExemple);
  return { ...donnees, mode: 'serveur', session: { nom: 'Awa N.', role }, ...ajouts };
}

beforeEach(() => { try { localStorage.clear(); } catch (e) { /* rien */ } });

describe('discussion avec l’IA (10B)', () => {
  it('envoie la question, attend la réponse, puis montre ses preuves', async () => {
    const enAttente = { id: 'D-1', contexte: {}, messages: [
      { id: 'M-1', role: 'utilisateur', texte: 'Pourquoi ?', horodatage: 100 },
      { id: 'M-2', role: 'ia', texte: '', statut: 'en_cours', horodatage: 100 }] };
    const terminee = { ...enAttente, messages: [enAttente.messages[0], {
      id: 'M-2', role: 'ia', statut: 'terminee', horodatage: 101,
      texte: 'L’élévateur est à 68,0 °C [1].', sources: [{ n: 1, titre: 'Fiche Z1-ELV-01' }] }] };
    const D = await donneesDe('technicien', {
      etatIA: vi.fn().mockResolvedValue({ configuree: true, en_ligne: true, modele: 'Qwen3.5-4B' }),
      discussions: vi.fn().mockResolvedValue([]),
      ouvrirDiscussion: vi.fn().mockResolvedValue({ id: 'D-1', contexte: {}, messages: [] }),
      poserQuestion: vi.fn().mockResolvedValue(enAttente),
      discussion: vi.fn().mockResolvedValue(terminee),
    });
    render(<FournisseurDonnees donnees={D}><Discussion aller={vi.fn()} /></FournisseurDonnees>);
    expect(await screen.findByText(/Qwen3.5-4B/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Votre message'), { target: { value: 'Pourquoi ?' } });
    fireEvent.click(screen.getByText('Envoyer'));
    expect(await screen.findByText('Rédaction en cours…')).toBeInTheDocument();
    expect(screen.getByText('Interrompre')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(/68,0 °C/)).toBeInTheDocument(), { timeout: 4000 });
    fireEvent.click(screen.getByRole('button', { name: 'Source 1' }));
    expect(screen.getByRole('region', { name: 'Preuves de la réponse' }))
      .toHaveTextContent('Fiche Z1-ELV-01');
  });

  it('se replie sur la recherche quand l’IA du site est indisponible', async () => {
    const D = await donneesDe('securite', {
      etatIA: vi.fn().mockResolvedValue({ configuree: true, en_ligne: false }),
      discussions: vi.fn().mockResolvedValue([]) });
    render(<FournisseurDonnees donnees={D}><Discussion aller={vi.fn()} /></FournisseurDonnees>);
    expect(await screen.findByText(/IA du site indisponible/)).toBeInTheDocument();
  });
});

describe('messages à l’écran (29)', () => {
  const questions = { ouvertes: [QUESTION], budget: 3, posees_cette_semaine: 1, retirer: vi.fn() };

  it('« À traiter » regroupe alertes, problème technique et questions', async () => {
    const D = await donneesDe('securite', {
      alerteTechnique: { camera: 'CAM-Z2', message: 'La zone 2 n’est pas surveillée.' },
      repondreQuestion: vi.fn().mockResolvedValue({}) });
    D.alertes = [{ ...D.alertes[0], etat: 'ouverte', niveau: 'inspection' }];
    render(<ATraiter D={D} questions={questions} ouvert fermer={vi.fn()} aller={vi.fn()} />);
    expect(screen.getByText('Alertes non prises en charge')).toBeInTheDocument();
    expect(screen.getByText('La zone 2 n’est pas surveillée.')).toBeInTheDocument();
    fireEvent.click(screen.getByText('Vrai défaut'));
    await waitFor(() => expect(D.repondreQuestion).toHaveBeenCalledWith('Q-0007', 'anomalie'));
  });

  it('une question attend qu’aucune urgence ne soit en cours', async () => {
    const D = await donneesDe('technicien');
    const { rerender } = render(
      <ArriveeQuestion D={D} questions={questions} urgenceEnCours />);
    expect(screen.queryByText(/pompe de transfert/)).not.toBeInTheDocument();
    rerender(<ArriveeQuestion D={D} questions={questions} urgenceEnCours={false} />);
    expect(await screen.findByText(/pompe de transfert/)).toBeInTheDocument();
    expect(screen.getByText('Question de l’IA')).toBeInTheDocument();
  });

  it('une urgence non prise en charge reste en bandeau', async () => {
    const D = await donneesDe('securite', { action: vi.fn() });
    D.alertes = [{ ...D.alertes[0], id: 'A-9', etat: 'ouverte', niveau: 'urgence',
      raison: 'Monte de 4,1 °C par minute.' }];
    render(<ArriveeAlerte D={D} aller={vi.fn()} />);
    expect(screen.getByRole('alert')).toHaveTextContent('Monte de 4,1 °C par minute.');
    fireEvent.click(screen.getByText('Prendre en charge'));
    expect(D.action).toHaveBeenCalledWith(D.alertes[0].equipement, 'acquitter', { par: 'Awa N.' });
  });
});

describe('registre des questions (29C)', () => {
  it('est en lecture seule pour la direction', async () => {
    const D = await donneesDe('direction', { questions: vi.fn().mockResolvedValue({
      ouvertes: [QUESTION], recentes: [], budget: 3, posees_cette_semaine: 1 }) });
    render(<FournisseurDonnees donnees={D}><QuestionsIA /></FournisseurDonnees>);
    expect(await screen.findByText(/pompe de transfert/)).toBeInTheDocument();
    expect(screen.getByText('Lecture seule pour votre rôle.')).toBeInTheDocument();
    expect(screen.queryByText('Vrai défaut')).not.toBeInTheDocument();
  });
});

describe('administration et rapports', () => {
  it('navigation latérale groupée', async () => {
    const D = await donneesDe('administrateur', { questions: vi.fn().mockResolvedValue({
      ouvertes: [], recentes: [], budget: 3, posees_cette_semaine: 0 }) });
    render(<FournisseurDonnees donnees={D}><Administration /></FournisseurDonnees>);
    for (const groupe of ['Site', 'Personnes', 'Intelligence', 'Contrôle']) {
      expect(screen.getByText(groupe)).toBeInTheDocument();
    }
    fireEvent.click(screen.getByRole('button', { name: 'Questions de l’IA' }));
    expect(await screen.findByText('Aucune question ouverte')).toBeInTheDocument();
  });

  it('le rapport de validation se lit en tableau', () => {
    render(<RapportMarkdown texte={'# Rapport\n\n| Équipement | Sensibilité |\n|---|---|\n| Silo | 100 % |'} />);
    expect(screen.getByRole('table')).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Sensibilité' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: '100 %' })).toBeInTheDocument();
  });
});

describe('preuves d’une réponse', () => {
  it('se déplient sous la réponse au clic, et se replient au second', async () => {
    const discussion = { id: 'D-2', contexte: {}, messages: [
      { id: 'M-1', role: 'utilisateur', texte: 'Plage ?', horodatage: 100 },
      { id: 'M-2', role: 'ia', statut: 'terminee', horodatage: 101, texte: '40 à 70 °C [1].',
        sources: [{ n: 1, titre: 'Fiche Z1-ELV-01', extrait: 'plage 40–70 °C' }] }] };
    const D = await donneesDe('technicien', {
      etatIA: vi.fn().mockResolvedValue({ configuree: true, en_ligne: true }),
      discussions: vi.fn().mockResolvedValue([]),
      discussion: vi.fn().mockResolvedValue(discussion) });
    render(<FournisseurDonnees donnees={D}><Discussion id="D-2" aller={vi.fn()} /></FournisseurDonnees>);
    fireEvent.click(await screen.findByText('Preuves (1)'));
    expect(screen.getByRole('region', { name: 'Preuves de la réponse' }))
      .toHaveTextContent('Fiche Z1-ELV-01');
    fireEvent.click(screen.getByText('Masquer les preuves'));
    expect(screen.queryByRole('region', { name: 'Preuves de la réponse' })).not.toBeInTheDocument();
  });
});
