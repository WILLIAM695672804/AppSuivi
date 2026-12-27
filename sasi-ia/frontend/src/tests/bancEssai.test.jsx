import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import React from 'react';
import { describe, expect, it, vi } from 'vitest';

import BancEssai, { periodes } from '../ecrans/BancEssai.jsx';
import { FournisseurDonnees } from '../services/donnees.jsx';
import { chargerTout, SourceExemple } from '../services/service.js';

const FICHE = {
  id: 'S1-ELV-roulement', titre: 'Roulement de tête usé', resume: 'Friction croissante.',
  origine: 'reference', zone: 1, debut: '2026-09-21T05:30:00Z', duree_min: 300, facteur: 60,
  graine: 101, animations: [],
  pannes: [{ id_panne: 'P-S1-01', equipement: 'Z1-ELV-01', type: 'friction_roulement',
    debut_min: 60, duree_min: 210, intensite: 3, description: 'roulement sec' }],
  solution: { niveau_attendu: 'urgence', detection_max_min: 150, cause: 'Roulement non graissé.',
    actions: ['Arrêter l’élévateur.'], fausses_pistes: [] },
};
const ACCUEIL = {
  actif: true, ia_en_ligne: false, historique: [], essai: null,
  catalogue: [{ id: FICHE.id, titre: FICHE.titre, resume: FICHE.resume, origine: 'reference',
    duree_min: 300, facteur: 60, niveau_attendu: 'urgence',
    pannes: [{ equipement: 'Z1-ELV-01', libelle: 'friction de roulement' }] }],
  equipements: { 'Z1-ELV-01': { nom: 'Élévateur à godets', pannes_possibles: ['friction_roulement',
    'derive_lente'] } },
  unites: { friction_roulement: '°C × heures^2,2' }, libelles: { friction_roulement: 'friction' },
  bornes: { duree: [30, 600], facteur: [1, 240] },
};
const APERCU = { erreurs: [], avertissements: [], niveau_par_seuils: 'urgence', duree_reelle_s: 300,
  series: { 'Z1-ELV-01': { nom: 'Élévateur à godets', points: [[0, 50], [1, 50.2]], plage: [40, 70],
    seuils: { inspection: 75, urgence: 90 }, t_max: 96, franchissements: { inspection: 141.5,
      urgence: 200.3 } } } };

async function donnees(ajouts) {
  const d = await chargerTout(SourceExemple);
  return { ...d, mode: 'serveur', session: { nom: 'Awa', role: 'administrateur' },
    banc: vi.fn().mockResolvedValue(ACCUEIL), scenarioBanc: vi.fn().mockResolvedValue(FICHE),
    apercuBanc: vi.fn().mockResolvedValue(APERCU), ...ajouts };
}

describe('banc d’essai', () => {
  it('montre le scénario, sa courbe prévue et sa solution, puis le lance', async () => {
    const lancerEssai = vi.fn().mockResolvedValue({ id: 'E-20261227-120000', scenario: FICHE.id,
      titre: FICHE.titre, statut: 'verification', en_cours: true, minute: -180, duree_min: 300,
      progression: 0, reste_s: 300, courbes: {}, niveaux: {}, alertes: [],
      bilan: { verdict: 'échec', niveau_attendu: 'urgence', niveau_atteint: 'normal',
        detection_max_min: 150, pannes: [], fausses_alertes: [], alertes_recues: 0 } });
    const D = await donnees({ lancerEssai });
    render(<FournisseurDonnees donnees={D}><BancEssai aller={vi.fn()} /></FournisseurDonnees>);
    fireEvent.click(await screen.findByText('Roulement de tête usé'));
    expect(await screen.findByText(/franchi à 142 min/)).toBeInTheDocument();
    expect(screen.getByText('Roulement non graissé.', { exact: false })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Lancer l’essai' }));
    await waitFor(() => expect(lancerEssai).toHaveBeenCalledWith(FICHE.id, 60));
    expect(await screen.findByText(/Essai en cours : Roulement/)).toBeInTheDocument();
  });

  it('exige d’enregistrer une variante modifiée avant de la lancer', async () => {
    const D = await donnees();
    render(<FournisseurDonnees donnees={D}><BancEssai aller={vi.fn()} /></FournisseurDonnees>);
    fireEvent.click(await screen.findByText('Roulement de tête usé'));
    fireEvent.change(await screen.findByLabelText('Intensité'), { target: { value: '5' } });
    expect(screen.getByRole('button', { name: 'Lancer l’essai' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Enregistrer comme variante' })).toBeEnabled();
  });

  it('traduit les niveaux de SASI en périodes du graphique', () => {
    const base = Date.parse('2026-09-21T05:30:00Z');
    expect(periodes([[0, 'normal'], [90, 'inspection'], [120, 'urgence']], '2026-09-21T05:30:00Z', 150))
      .toEqual([{ from: base + 90 * 60000, to: base + 120 * 60000, level: 'inspection' },
        { from: base + 120 * 60000, to: base + 150 * 60000, level: 'urgence' }]);
  });
});
