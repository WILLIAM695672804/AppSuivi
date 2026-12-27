import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import React from 'react';
import { describe, expect, it, vi } from 'vitest';

import FicheEquipement from '../ecrans/FicheEquipement.jsx';
import PerformanceAlertes from '../ecrans/PerformanceAlertes.jsx';
import PermisFeu from '../ecrans/PermisFeu.jsx';
import { FournisseurDonnees } from '../services/donnees.jsx';
import { chargerTout, SourceExemple } from '../services/service.js';

async function donneesExemple(role = 'securite') {
  const donnees = await chargerTout(SourceExemple);
  donnees.session = { nom: 'Awa N.', role };
  return donnees;
}

function Rendu({ donnees, children }) {
  return <FournisseurDonnees donnees={donnees}>{children}</FournisseurDonnees>;
}

describe('mise en sommeil depuis la fiche équipement (A-02)', () => {
  it('exige un motif, puis affiche la suspension et son échéance', async () => {
    const donnees = await donneesExemple();
    const id = donnees.equipements[0].id;
    const { rerender } = render(<Rendu donnees={donnees}><FicheEquipement id={id}
      aller={vi.fn()} /></Rendu>);
    fireEvent.click(screen.getByText('Mettre en sommeil'));
    const confirmer = screen.getByText('Confirmer');
    expect(confirmer).toBeDisabled();
    fireEvent.change(screen.getByRole('dialog').querySelector('textarea'),
      { target: { value: 'Attente du roulement de rechange' } });
    fireEvent.click(confirmer);
    await waitFor(() => expect(donnees.suspensionDe(id)).not.toBeNull());
    rerender(<Rendu donnees={{ ...donnees }}><FicheEquipement id={id} aller={vi.fn()} /></Rendu>);
    expect(screen.getByText(/En sommeil jusqu’(à|au)/)).toBeInTheDocument();
    expect(screen.getByText(/urgence sur seuil fixe, qui passe toujours/)).toBeInTheDocument();
    await donnees.suspendre('sommeil', id, { actif: false });
  });

  it('ne propose pas la mise en sommeil au technicien', async () => {
    const donnees = await donneesExemple('technicien');
    render(<Rendu donnees={donnees}><FicheEquipement id={donnees.equipements[0].id}
      aller={vi.fn()} /></Rendu>);
    expect(screen.queryByText('Mettre en sommeil')).toBeNull();
    expect(screen.queryByText('Mettre en maintenance')).toBeNull();
  });
});

describe('permis de feu (A-12)', () => {
  it('délivre un permis sur les équipements cochés', async () => {
    const donnees = await donneesExemple();
    render(<Rendu donnees={donnees}><PermisFeu /></Rendu>);
    const premier = donnees.equipements[0];
    fireEvent.click(screen.getByLabelText(new RegExp(premier.id)));
    fireEvent.change(screen.getByLabelText(/Nature des travaux/),
      { target: { value: 'Soudure de la tuyauterie' } });
    fireEvent.click(screen.getByText('Délivrer le permis'));
    expect(await screen.findByText(/Permis P-\d+ ouvert/)).toBeInTheDocument();
    expect(donnees.suspensionDe(premier.id)?.type).toBe('permis_feu');
  });

  it('réserve la délivrance au responsable sécurité', async () => {
    const donnees = await donneesExemple('technicien');
    render(<Rendu donnees={donnees}><PermisFeu /></Rendu>);
    expect(screen.queryByText('Délivrer le permis')).toBeNull();
  });
});

describe('performance des alertes (A-01)', () => {
  it('affiche les indicateurs et leurs cibles', async () => {
    const donnees = await donneesExemple();
    donnees.performance = vi.fn().mockResolvedValue({
      alertes: 30,
      indicateurs: [{ clef: 'par_heure', libelle: 'Alertes par heure et par opérateur',
        valeur: 7.5, cible: '≤ 6', statut: 'à surveiller' }],
      repartition: { basse: { nombre: 24, part: 80, cible: 80 },
        moyenne: { nombre: 5, part: 16.7, cible: 15 }, haute: { nombre: 1, part: 3.3, cible: 5 } },
      inondations: [], oscillantes: [{ equipement: 'Z4-ARM-01', alertes_en_une_heure: 4 }],
      acquittement: { median_s: 300, mesures: 20 }, suspensions: {},
    });
    render(<Rendu donnees={donnees}><PerformanceAlertes /></Rendu>);
    expect(await screen.findByText('Alertes par heure et par opérateur')).toBeInTheDocument();
    expect(screen.getByText('7,5')).toBeInTheDocument();
    expect(screen.getByText('à surveiller')).toBeInTheDocument();
    expect(screen.getByText(/4 alertes en une heure/)).toBeInTheDocument();
  });
});

describe('bon d’intervention (A-05)', () => {
  it('se crée depuis l’alerte puis exige les travaux pour se terminer', async () => {
    const { default: PanneauIntervention } = await import('../composants/PanneauIntervention.jsx');
    const donnees = await donneesExemple('technicien');
    const alerte = donnees.alertes[0];
    render(<Rendu donnees={donnees}><PanneauIntervention alerte={alerte} /></Rendu>);
    fireEvent.click(await screen.findByText('Créer un bon d’intervention'));
    fireEvent.click(screen.getByText('Créer'));
    expect(await screen.findByText(/BI-\d{4}/)).toBeInTheDocument();
    fireEvent.click(screen.getByText('Terminer'));
    const terminer = screen.getAllByText('Terminer').at(-1);
    expect(terminer).toBeDisabled();
    fireEvent.change(screen.getByRole('dialog').querySelector('textarea'),
      { target: { value: 'Roulement remplacé' } });
    fireEvent.click(terminer);
    expect(await screen.findByText(/Terminé/)).toBeInTheDocument();
  });

  it('impose de cocher « clore malgré le bon » quand un bon reste ouvert', async () => {
    const { default: DialogueCloture } = await import('../composants/DialogueCloture.jsx');
    const donnees = await donneesExemple('technicien');
    const surCloture = vi.fn();
    render(<Rendu donnees={donnees}><DialogueCloture alerte={donnees.alertes[0]} ouvert
      bonOuvert={{ id: 'BI-0001' }} surFermeture={vi.fn()} surCloture={surCloture} /></Rendu>);
    const dialogue = screen.getByRole('dialog');
    fireEvent.change(dialogue.querySelector('textarea'), { target: { value: 'Fait' } });
    fireEvent.change(dialogue.querySelector('select'), { target: { value: 'non' } });
    const bouton = screen.getByText('Clôturer');
    expect(bouton).toBeDisabled();
    fireEvent.click(screen.getByLabelText(/Clore malgré le bon BI-0001/));
    fireEvent.click(bouton);
    expect(surCloture).toHaveBeenCalledWith(expect.objectContaining({ bon_ouvert_assume: true }));
  });

  it('lit la bibliothèque des causes telle que le serveur la renvoie', async () => {
    const { default: DialogueCloture } = await import('../composants/DialogueCloture.jsx');
    const donnees = await donneesExemple('technicien');
    const alerte = donnees.alertes[0];
    const famille = donnees.parId[alerte.equipement].famille;
    // forme réelle de /api/causes : dictionnaires { cause: [probabilité, intensité] }
    donnees.causes = vi.fn().mockResolvedValue({
      signatures: { derive_lente: { libelle: 'Dérive lente : usure', action: '' },
        derive_froid: { libelle: 'Dérive froide : sonde', action: '' } },
      par_famille: { [famille]: { derive_lente: [0.2, 6] } },
      froid: { derive_froid: [0.02, 1.5] },
    });
    render(<Rendu donnees={donnees}><DialogueCloture alerte={alerte} ouvert
      surFermeture={vi.fn()} surCloture={vi.fn()} /></Rendu>);
    await waitFor(() => expect(donnees.causes).toHaveBeenCalled());
    fireEvent.change(screen.getByRole('dialog').querySelector('select'), { target: { value: 'oui' } });
    expect(await screen.findByRole('option', { name: 'Dérive lente' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'Dérive froide' })).toBeInTheDocument();
  });
});
