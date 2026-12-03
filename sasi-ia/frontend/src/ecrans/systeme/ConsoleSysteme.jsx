import React, { useEffect, useState } from 'react';

import ConfirmationIdentite from '../../composants/ConfirmationIdentite.jsx';
import DialoguePhrase from '../../composants/DialoguePhrase.jsx';
import { FournisseurDonnees } from '../../services/donnees.jsx';
import { appelerServeur } from '../../services/service.js';
import { libelleRole } from '../../services/session.js';
import { Button } from '../../systeme.js';
import Comptes from './Comptes.jsx';
import JournalAudit from './JournalAudit.jsx';
import JournauxServices from './JournauxServices.jsx';
import Reglages from './Reglages.jsx';
import Sante from './Sante.jsx';
import Sessions from './Sessions.jsx';
import Urgence from './Urgence.jsx';
import VueSecurite from './VueSecurite.jsx';

export const SECTIONS = [
  { clef: 'securite', libelle: 'Vue de sécurité', composant: VueSecurite },
  { clef: 'comptes', libelle: 'Comptes et rôles', composant: Comptes },
  { clef: 'sessions', libelle: 'Sessions ouvertes', composant: Sessions },
  { clef: 'audit', libelle: 'Journal d’audit', composant: JournalAudit },
  { clef: 'journaux', libelle: 'Journaux des services', composant: JournauxServices },
  { clef: 'reglages', libelle: 'Réglages de sécurité', composant: Reglages },
  { clef: 'urgence', libelle: 'Accès d’urgence', composant: Urgence },
  { clef: 'sante', libelle: 'Santé du système', composant: Sante },
];

function sectionDepuisAdresse() {
  const [ecran, section] = window.location.hash.replace(/^#/, '').split('/');
  return ecran === 'console' && SECTIONS.some((s) => s.clef === section) ? section : 'securite';
}

/**
 * Console du super-administrateur (étude des normes, 01/12/2026).
 *
 * Espace séparé de l'exploitation : le super-administrateur gère comptes,
 * sessions, journaux et réglages ; il ne voit ni ne traite les alertes.
 */
export default function ConsoleSysteme({ session, theme, basculerTheme, seDeconnecter }) {
  const [section, setSection] = useState(sectionDepuisAdresse);
  const [phrase, setPhrase] = useState(false);

  useEffect(() => {
    window.location.hash = `#console/${section}`;
    const titre = SECTIONS.find((s) => s.clef === section)?.libelle;
    document.title = `${titre} · Console système — SASI`;
  }, [section]);

  const Contenu = (SECTIONS.find((s) => s.clef === section) || SECTIONS[0]).composant;
  const donnees = {
    mode: 'serveur', session,
    changerPhrase: (ancienne, nouvelle) => appelerServeur(
      'POST', '/api/session/phrase', { ancienne, phrase: nouvelle }),
  };

  return (
    <FournisseurDonnees donnees={donnees}>
      <div className="application console-systeme">
        <nav className="menu" aria-label="Console système">
          <div className="menu-titre">
            <span className="menu-marque" aria-hidden="true">◈</span>
            <span>SASI</span>
          </div>
          <p className="console-etiquette">Console système</p>
          <ul>
            {SECTIONS.map(({ clef, libelle }) => (
              <li key={clef}>
                <button type="button"
                  className={`menu-entree${section === clef ? ' active' : ''}`}
                  aria-current={section === clef ? 'page' : undefined}
                  onClick={() => { setSection(clef); window.scrollTo(0, 0); }}>
                  <span>{libelle}</span>
                </button>
              </li>
            ))}
          </ul>
          <p className="menu-pied">
            Administration du système seulement : l’exploitation se fait avec un compte
            ordinaire.
          </p>
        </nav>
        <main>
          <header className="barre">
            <span className="barre-site">Console système</span>
            <div className="barre-actions">
              <Button variant="quiet" size="sm" onClick={basculerTheme}>
                {theme === 'dark' ? 'Thème clair' : 'Thème sombre'}
              </Button>
              <span className="barre-utilisateur">{session.nom} · {libelleRole(session)}</span>
              <Button variant="quiet" size="sm" onClick={() => setPhrase(true)}>
                Ma phrase de passe
              </Button>
              <Button variant="quiet" size="sm" onClick={seDeconnecter}>Se déconnecter</Button>
            </div>
          </header>
          <div className="ecran">
            <Contenu session={session} aller={setSection} />
          </div>
        </main>
        <DialoguePhrase ouvert={phrase} surFermer={() => setPhrase(false)}
          surChangee={() => { setPhrase(false); seDeconnecter(); }} />
        <ConfirmationIdentite />
      </div>
    </FournisseurDonnees>
  );
}
