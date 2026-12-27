import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import React from 'react';
import { describe, expect, it, vi } from 'vitest';

import MoteurSFPP from '../ecrans/administration/MoteurSFPP.jsx';
import RisqueIncendie from '../ecrans/RisqueIncendie.jsx';
import { FournisseurDonnees } from '../services/donnees.jsx';
import { chargerTout, CLASSES_SFPP, SourceExemple } from '../services/service.js';

async function donneesExemple(role = 'technicien') {
  const donnees = await chargerTout(SourceExemple);
  donnees.session = { nom: 'Marc T.', role };
  return donnees;
}

const Rendu = ({ donnees, children }) => (
  <FournisseurDonnees donnees={donnees}>{children}</FournisseurDonnees>
);

function prediction(id, valeurs = {}) {
  return {
    equipement: id, horodatage: 1780300800, classe: 'C2', p5: 0.02, p15: 0.31, p30: 0.62,
    risque: 0.7, score_anomalie: 3.1, risque_classe: 0.8, derive: 0.5, incertitude: 0.05,
    confiance: 'élevée', scenario: 'frottement', scenario_libelle: 'Frottement de transmission',
    action: 'Arrêter la transmission.', seuils: { p5: 0.5, p15: 0.3, p30: 0.4 },
    prevision_5min: 92, prevision_15min: 104, prevision_30min: 121, version: 'v1',
    poids_fusion: [0.1, 0.3, 0.6], ...valeurs,
  };
}

describe('risque incendie (SFPP, niveau 5)', () => {
  it('signale un moteur inactif sans rien inventer', async () => {
    const donnees = await donneesExemple();
    render(<Rendu donnees={donnees}><RisqueIncendie /></Rendu>);
    expect(await screen.findByText('Prédiction inactive')).toBeInTheDocument();
  });

  it('affiche P5/P15/P30, la classe, le scénario, puis le détail et l’étiquetage', async () => {
    const donnees = await donneesExemple();
    const id = donnees.equipements[0].id;
    donnees.sfppRisque = vi.fn().mockResolvedValue({
      actif: true, classes: CLASSES_SFPP, equipements: { [id]: prediction(id) } });
    donnees.sfppHistorique = vi.fn().mockResolvedValue([
      prediction(id, { horodatage: 1780300000, p30: 0.1 }), prediction(id)]);
    donnees.sfppEtiquettes = vi.fn().mockResolvedValue([]);
    donnees.etiqueter = vi.fn().mockResolvedValue({ id: 'E-00001' });
    render(<Rendu donnees={donnees}><RisqueIncendie /></Rendu>);
    const ligne = await screen.findByRole('button', { name: new RegExp(donnees.equipements[0].nom) });
    expect(within(ligne).getByText('62 %').tagName).toBe('STRONG');
    expect(within(ligne).getByText('2,0 %').tagName).not.toBe('STRONG');
    expect(within(ligne).getByText(/C2 · Précurseur potentiel/)).toBeInTheDocument();
    fireEvent.click(ligne);
    expect(screen.getByText(/Frottement de transmission/)).toBeInTheDocument();
    expect(await screen.findByText('Arrêter la transmission.')).toBeInTheDocument();
    expect(screen.getByRole('img', { name: /30 minutes/ })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/Classe/), { target: { value: 'C3' } });
    expect(screen.getByText('Enregistrer l’étiquette')).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Constat/), { target: { value: 'Courroie fumante' } });
    fireEvent.click(screen.getByText('Enregistrer l’étiquette'));
    await waitFor(() => expect(donnees.etiqueter).toHaveBeenCalled());
    const corps = donnees.etiqueter.mock.calls[0][0];
    expect(corps).toMatchObject({ equipement: id, classe: 'C3', commentaire: 'Courroie fumante' });
    expect(corps.fin - corps.debut).toBeCloseTo(1800, -1);
  });

  it('réserve l’étiquetage aux équipes de terrain', async () => {
    const donnees = await donneesExemple('direction');
    const id = donnees.equipements[0].id;
    donnees.sfppRisque = vi.fn().mockResolvedValue({
      actif: true, classes: CLASSES_SFPP, equipements: { [id]: prediction(id) } });
    donnees.sfppEtiquettes = vi.fn().mockResolvedValue([]);
    render(<Rendu donnees={donnees}><RisqueIncendie /></Rendu>);
    fireEvent.click(await screen.findByRole('button', { name: new RegExp(donnees.equipements[0].nom) }));
    expect(await screen.findByText(/Étiquetage réservé/)).toBeInTheDocument();
  });
});

describe('administration du moteur SFPP', () => {
  it('liste les versions et le rapport de validation', async () => {
    const donnees = await donneesExemple('administrateur');
    donnees.sfppModele = vi.fn().mockResolvedValue({
      versions: [{ version: 'v1', le: '2026-11-24T10:00:00+00:00', en_service: true,
        rapport: { resume: { 'Z2-MOT-01': { sensibilite_evenements: 1 } } } }],
      en_service: 'v1', gmao: 'journal', rapport: '# Rapport SFPP' });
    render(<Rendu donnees={donnees}><MoteurSFPP /></Rendu>);
    expect(await screen.findByText(/en service : v1 · GMAO : journal/)).toBeInTheDocument();
    expect(screen.getByText(/Z2-MOT-01 : 100 %/)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Rapport SFPP' })).toBeInTheDocument();
  });
});
