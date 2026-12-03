import { fireEvent, render, screen } from '@testing-library/react';
import React from 'react';
import { describe, expect, it, vi } from 'vitest';

import QuestionsIA from '../composants/QuestionsIA.jsx';
import FicheAlerte from '../ecrans/FicheAlerte.jsx';
import { FournisseurDonnees } from '../services/donnees.jsx';
import { chargerTout, SourceExemple } from '../services/service.js';

async function donneesExemple(role = 'technicien') {
  const donnees = await chargerTout(SourceExemple);
  donnees.session = { nom: 'Marc T.', role };
  return donnees;
}

describe('diagnostic de la fiche d’alerte (I-02, I-03, I-06)', () => {
  it('affiche la cause probable, les autres pistes, NETA et la fiabilité', async () => {
    const donnees = await donneesExemple();
    const alerte = {
      ...donnees.alertes[0],
      cause: 'Friction de roulement : la chaleur aggrave l’usure qui la produit',
      causeProbabilite: 0.72,
      actionCause: 'Contrôler les roulements.',
      causes: [{ type: 'friction_roulement', libelle: 'Friction de roulement : x', probabilite: 0.72 },
        { type: 'derive_lente', libelle: 'Dérive lente : y', probabilite: 0.2 }],
      neta: { ecart: 6.2, classe: 'inspection', charge_suffisante: false },
      mesureFiable: false,
      fiabilite: 'Mesure peu fiable : inox brillant (émissivité 0.15).',
    };
    donnees.alertes = [alerte, ...donnees.alertes.slice(1)];
    render(<FournisseurDonnees donnees={donnees}><FicheAlerte id={alerte.id}
      aller={vi.fn()} /></FournisseurDonnees>);
    expect(screen.getByText(/72 %/)).toBeInTheDocument();
    expect(screen.getByText(/Autre piste : Dérive lente/)).toBeInTheDocument();
    expect(screen.getByText(/déficience probable/)).toBeInTheDocument();
    expect(screen.getByText(/Charge inférieure à 40 %/)).toBeInTheDocument();
    expect(screen.getByText(/inox brillant/)).toBeInTheDocument();
  });
});

describe('questions de l’IA (I-05)', () => {
  it('pose la question et envoie la réponse en un geste', async () => {
    const donnees = await donneesExemple();
    donnees.questions = vi.fn().mockResolvedValue({
      ouvertes: [{ id: 'Q-0001', texte: 'Le moulin a chauffé de +4,2 °C vers 14:00.' }],
      budget: 3, posees_cette_semaine: 1,
    });
    donnees.repondreQuestion = vi.fn().mockResolvedValue({});
    render(<FournisseurDonnees donnees={donnees}><QuestionsIA /></FournisseurDonnees>);
    expect(await screen.findByText(/Le moulin a chauffé/)).toBeInTheDocument();
    fireEvent.click(screen.getByText('C’était normal'));
    expect(donnees.repondreQuestion).toHaveBeenCalledWith('Q-0001', 'normal');
    expect(await screen.findByText(/Merci/)).toBeInTheDocument();
  });

  it('ne s’affiche pas pour la direction', async () => {
    const donnees = await donneesExemple('direction');
    donnees.questions = vi.fn();
    const { container } = render(
      <FournisseurDonnees donnees={donnees}><QuestionsIA /></FournisseurDonnees>);
    expect(container).toBeEmptyDOMElement();
    expect(donnees.questions).not.toHaveBeenCalled();
  });
});
