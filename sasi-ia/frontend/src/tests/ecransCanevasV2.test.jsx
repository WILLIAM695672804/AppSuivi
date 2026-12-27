import { render, screen, within } from '@testing-library/react';
import React from 'react';
import { describe, expect, it, vi } from 'vitest';

import { GROUPES as GROUPES_MENU } from '../composants/MenuLateral.jsx';
import { GROUPES as GROUPES_ADMIN } from '../ecrans/administration/index.jsx';
import MessagesEnvoyes, { bilanEnvois, libelleResultat } from '../ecrans/administration/MessagesEnvoyes.jsx';
import RetoursTerrain from '../ecrans/administration/RetoursTerrain.jsx';
import ImagesThermiques from '../ecrans/ImagesThermiques.jsx';
import MesuresPilote, { variation } from '../ecrans/MesuresPilote.jsx';
import Perimetre from '../ecrans/Perimetre.jsx';
import SanteSysteme, { etapesChaine } from '../ecrans/SanteSysteme.jsx';
import { FournisseurDonnees } from '../services/donnees.jsx';
import { lireAdresse } from '../services/routeur.js';
import { chargerTout, SourceExemple } from '../services/service.js';

async function donnees(ajouts = {}) {
  const D = await chargerTout(SourceExemple);
  return { ...D, mode: 'serveur', session: { nom: 'Awa N.', role: 'administrateur' }, ...ajouts };
}

const afficher = (D, element) => render(<FournisseurDonnees donnees={D}>{element}</FournisseurDonnees>);

describe('écrans du canevas de la version 2 : navigation', () => {
  it('le menu et l’administration proposent les nouveaux écrans', () => {
    const menu = GROUPES_MENU.flatMap(([, liens]) => liens.map(([e]) => e));
    expect(menu).toEqual(expect.arrayContaining(['images', 'mesures', 'sante']));
    const admin = GROUPES_ADMIN.flatMap(([, liens]) => liens.map(([e]) => e));
    expect(admin).toEqual(expect.arrayContaining(['messages', 'retours']));
    expect(lireAdresse('#perimetre').ecran).toBe('perimetre');
    expect(lireAdresse('#images').ecran).toBe('images');
  });
});

describe('santé du système', () => {
  const sante = {
    maintenant: 1000, derniere_mesure: 990, serveur_de_messages: true, base_de_donnees: false,
    equipements_total: 3, equipements_suivis: 3, equipements_recents: 2,
    modele_en_service: 'v2', sfpp_actif: false, messages: 'journal', whatsapp: false,
    alertes_techniques: [], cameras: [{ id: 'CAM-Z1', zone: 1, etat: 'en service', equipements: 2, contours: 1 },
      { id: 'CAM-Z2', zone: 2, etat: 'muette', equipements: 1, contours: 0 }],
  };

  it('signale chaque maillon en défaut de la chaîne, et seulement ceux-là', () => {
    const etapes = etapesChaine(sante);
    const enDefaut = etapes.filter((e) => !e.ok).map((e) => e.nom);
    expect(enDefaut).toEqual(['Caméras', 'Mesures', 'Messages']);
    expect(etapes.find((e) => e.nom === 'Caméras').valeur).toBe('CAM-Z2 muette');
  });

  it('affiche la chaîne et les caméras, avec le lien vers le périmètre', async () => {
    const aller = vi.fn();
    const D = await donnees({ santeExploitation: vi.fn().mockResolvedValue(sante) });
    afficher(D, <SanteSysteme aller={aller} />);
    expect(await screen.findByText(/3 points à vérifier/)).toBeInTheDocument();
    expect(screen.getByText('De la mesure au message')).toBeInTheDocument();
    screen.getByRole('button', { name: 'Périmètre de surveillance' }).click();
    expect(aller).toHaveBeenCalledWith('perimetre');
  });
});

describe('périmètre de surveillance', () => {
  it('chiffre le site réel et dit ce que le système ne fait pas', async () => {
    const D = await donnees({ causes: vi.fn().mockResolvedValue({ signatures: { a: 1, b: 2 } }) });
    afficher(D, <Perimetre aller={vi.fn()} />);
    expect(await screen.findByText('2')).toBeInTheDocument();
    expect(screen.getByText(String(D.equipements.length))).toBeInTheDocument();
    expect(screen.getByText('Ce que le système ne fait pas')).toBeInTheDocument();
  });
});

describe('mesures du pilote', () => {
  it('dit pourquoi l’écran est vide sans équipement instrumenté', async () => {
    const D = await donnees({ sfppRisque: vi.fn().mockResolvedValue({ actif: false, equipements: {} }) });
    afficher(D, <MesuresPilote />);
    expect(await screen.findByText('Aucun équipement instrumenté ne transmet')).toBeInTheDocument();
  });

  it('montre les grandeurs et la vibration par bande', async () => {
    const eq = (await donnees()).equipements[0].id;
    const prediction = (t, roulement) => ({ horodatage: t, grandeurs: {
      temperature_palier: 60 + roulement, vib_bande_1: 0.8, vib_bande_3: roulement, courant_l1: 41.8 } });
    const historique = [prediction(0, 1.0), prediction(3600 * 4, 1.4)];
    const D = await donnees({
      sfppRisque: vi.fn().mockResolvedValue({ actif: true, equipements: { [eq]: historique[1] } }),
      sfppHistorique: vi.fn().mockResolvedValue(historique),
    });
    afficher(D, <MesuresPilote />);
    expect(await screen.findByText('Vibration par bande')).toBeInTheDocument();
    expect(screen.getByText('200–2 000 Hz')).toBeInTheDocument();
    expect(await screen.findByText(/a augmenté de 40 % en quatre heures/)).toBeInTheDocument();
    expect(variation(historique, 'vib_bande_3')).toBeCloseTo(0.4);
  });
});

describe('images thermiques', () => {
  it('liste les caméras et signale l’absence d’image', async () => {
    const D = await donnees({ cameras: [{ id: 'CAM-Z1', zone: '1', etat: 'en service' },
      { id: 'CAM-Z2', zone: '2', etat: 'muette' }], contours: vi.fn().mockResolvedValue({ contours: [] }) });
    globalThis.fetch = vi.fn().mockResolvedValue({ ok: false });
    afficher(D, <ImagesThermiques aller={vi.fn()} />);
    expect(screen.getByText('2 caméras, 1 muette')).toBeInTheDocument();
    expect(await screen.findByText('Aucune image reçue de cette caméra')).toBeInTheDocument();
    expect(screen.getByText('Muette')).toBeInTheDocument();
  });
});

describe('administration : messages envoyés et retours du terrain', () => {
  it('compte les envois des dernières 24 heures et nomme les échecs', () => {
    const maintenant = 100000;
    const envois = [{ horodatage: maintenant - 10, resultat: 'envoye' },
      { horodatage: maintenant - 20, resultat: 'echec : URLError' },
      { horodatage: maintenant - 30, resultat: 'retenu (essai S1)' },
      { horodatage: maintenant - 90000, resultat: 'envoye' }];
    expect(bilanEnvois(envois, maintenant)).toEqual({ envoyes: 1, echecs: 1, retenus: 1 });
    expect(libelleResultat(envois[1])).toBe('Échec');
    expect(libelleResultat(envois[2])).toBe('Retenu (essai S1)');
  });

  it('affiche le journal des envois avec le numéro masqué', async () => {
    const D = await donnees({ envois: vi.fn().mockResolvedValue({ fournisseur: 'journal', whatsapp: false,
      envois: [{ horodatage: Date.now() / 1000, alerte: 'A-0007', motif: 'Urgence', nom: 'Awa N.',
        canal: 'sms', a: '2376…3311', resultat: 'envoye' }] }) });
    afficher(D, <MessagesEnvoyes />);
    const tableau = await screen.findByRole('table');
    expect(within(tableau).getByText('2376…3311')).toBeInTheDocument();
    expect(within(tableau).getByText('Envoyé')).toBeInTheDocument();
    expect(screen.getByText('Journal')).toBeInTheDocument();
  });

  it('affiche les retours et ce qui reste à apprendre', async () => {
    const D = await donnees();
    const eq = D.equipements[0];
    D.retours = vi.fn().mockResolvedValue({ total: 2, fausses_alertes: 1, manques: 1, confirmes: 0,
      en_attente: 1, derniers: [
        { id: 'R-0002', genre: 'manque', equipement: eq.id, motif: 'Moteur chaud à la ronde',
          par: 'Léa B.', enregistre_le: '2026-12-20T09:20:00+00:00', pris_en_compte_le: null },
        { id: 'R-0001', genre: 'fausse_alerte', equipement: eq.id, motif: 'Nettoyage en place',
          par: 'Awa N.', enregistre_le: '2026-12-19T15:10:00+00:00', pris_en_compte_le: '2026-12-20' }] });
    afficher(D, <RetoursTerrain />);
    expect(await screen.findByText('Échauffement manqué')).toBeInTheDocument();
    expect(screen.getByText('Au prochain entraînement')).toBeInTheDocument();
    expect(screen.getByText('Appris')).toBeInTheDocument();
  });
});
