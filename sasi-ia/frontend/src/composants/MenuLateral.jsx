import React from 'react';

import { peut } from '../services/session.js';

// Tracés des icônes (trait de 1,8 px), repris du canevas du nouveau design.
const ICONES = {
  tableau: 'M4 4h6.5v6.5H4zM13.5 4H20v6.5h-6.5zM4 13.5h6.5V20H4zM13.5 13.5H20V20h-6.5z',
  suivi: 'M4 19V5M4 19h16M7.5 15l3.5-4.5 3 3L19 7.5',
  images: 'M4 7.5h3l2-2.5h6l2 2.5h3V19H4zM12 16.5a3.5 3.5 0 100-7 3.5 3.5 0 000 7z',
  mesures: 'M3 12h4l3-7 4 14 3-7h4',
  sante: 'M12 20s-7-4.4-7-9.5A4 4 0 0112 8a4 4 0 017 2.5C19 15.6 12 20 12 20z',
  risque: 'M12 3c1 3.5 5 5.5 5 10a5 5 0 01-10 0c0-2 1-3 2-4 .3 1.4 1 2 2 2-.5-3 0-5 1-8z',
  alertes: 'M6 16v-5a6 6 0 0112 0v5l1.5 2h-15zM10 20.5h4',
  equipements: 'M8 4h8v3H8zM6 7h12v13H6zM10 12h4M10 16h4',
  interventions: 'M14.5 6a4 4 0 005.2 5.2L11 20l-4-4 8.8-8.7M5 21l2-2',
  permis: 'M7 3.5h10V20.5H7zM10 8h4M10 12h4M10 16h2',
  discussion: 'M4 5h16v11H9l-5 4z',
  assistant: 'M10.5 17a6.5 6.5 0 100-13 6.5 6.5 0 000 13zM15.5 15.5L20 20',
  rapports: 'M7 3.5h7l4 4V20.5H7zM13.5 3.5V8H18M10 12.5h5M10 16h5',
  decisions: 'M5 5h14v14H5zM8.5 9.5h7M8.5 13h7M8.5 16.5h4',
  banc: 'M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3M7.5 15h9',
  administration: 'M12 15.2a3.2 3.2 0 100-6.4 3.2 3.2 0 000 6.4zM12 3.5v2.3M12 18.2v2.3M3.5 12h2.3'
    + 'M18.2 12h2.3M6 6l1.6 1.6M16.4 16.4L18 18M6 18l1.6-1.6M16.4 7.6L18 6',
};

// [groupe, [[écran, libellé, droit exigé ou null]]]
export const GROUPES = [
  ['Surveiller', [['tableau', 'Tableau de bord', null], ['suivi', 'Suivi des températures', null],
    ['images', 'Images thermiques', null], ['risque', 'Risque incendie', null],
    ['mesures', 'Mesures multigrandeurs', null]]],
  ['Agir', [['alertes', 'Alertes', null], ['equipements', 'Équipements', null],
    ['interventions', 'Interventions', null], ['permis', 'Permis de feu', null],
    ['discussion', 'Discussion avec l’IA', null], ['assistant', 'Recherche documentaire', null]]],
  ['Piloter', [['rapports', 'Rapports', 'rapports'], ['sante', 'Santé du système', null],
    ['decisions', 'Boîte noire', 'boite_noire'],
    ['banc', 'Banc d’essai', 'banc_essai'],
    ['administration', 'Administration', 'administrer']]],
];

/** Menu principal, groupé. Les entrées interdites au rôle ne sont pas affichées. */
export default function MenuLateral({ ecran, aller, nbAlertes, session }) {
  return (
    <nav className="menu" aria-label="Navigation principale">
      <div className="menu-titre">
        <span className="menu-marque" aria-hidden="true">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
            strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d={ICONES.risque} /></svg>
        </span>
        <span>SASI</span>
      </div>
      {GROUPES.map(([groupe, entrees]) => {
        const visibles = entrees.filter(([, , droit]) => !droit || peut(session, droit));
        if (!visibles.length) return null;
        return (
          <div key={groupe} className="menu-groupe">
            <div className="menu-groupe-titre">{groupe}</div>
            <ul>
              {visibles.map(([clef, libelle]) => (
                <li key={clef}>
                  <button type="button"
                    className={`menu-entree${ecran === clef ? ' active' : ''}`}
                    aria-current={ecran === clef ? 'page' : undefined}
                    onClick={() => aller(clef)}>
                    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                      strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"
                      aria-hidden="true" className="menu-icone"><path d={ICONES[clef]} /></svg>
                    <span>{libelle}</span>
                    {clef === 'alertes' && nbAlertes > 0 && (
                      <span className="menu-compteur">{nbAlertes}</span>
                    )}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        );
      })}
      <p className="menu-pied">Version 2</p>
    </nav>
  );
}
