import React, { useEffect, useState } from 'react';

import Panneau from '../composants/Panneau.jsx';
import { useDonnees } from '../services/donnees.jsx';
import { StatCard } from '../systeme.js';

// Ce que SASI fait : chaque ligne correspond à une fonction présente dans cette version.
const BLOCS = [
  ['Surveiller', 'à chaque instant', [
    'Niveau de chaque équipement sur le tableau de bord',
    'Température mesurée face à la température attendue',
    'Images thermiques et contours des équipements',
    'Comparaison d’équipements jumeaux',
  ]],
  ['Anticiper', 'avant que le seuil soit franchi', [
    'Trois signes : plus chaud que d’habitude, chauffe trop vite, plus chaud que son voisin',
    'Probabilité d’atteindre un seuil et délai restant',
    'Risque de départ de feu à 5, 15 et 30 minutes sur les équipements instrumentés',
  ]],
  ['Expliquer', 'toujours dire pourquoi', [
    'Raison en une phrase et facteurs d’influence',
    'Cause probable parmi les signatures de défaillance',
    'Critère électrique NETA pour la thermographie, mesure peu fiable signalée',
    'Boîte noire : chaque décision racontée et scellée',
  ]],
  ['Alerter', 'la bonne personne, à temps', [
    'SMS et WhatsApp, prise en charge par réponse « OK »',
    'Escalade à 10 puis 20 minutes, astreintes',
    'Alarme vocale sur place, même sans Internet',
  ]],
  ['Agir et prouver', 'tout est tracé', [
    'Prise en charge, assignation, bons d’intervention',
    'Maintenance, mise en sommeil, permis de feu',
    'Image figée, relecture, rapport d’incident',
    'Journal d’audit scellé',
  ]],
  ['Apprendre', 'avec les équipes', [
    'Alerte justifiée ou non, cause constatée',
    'Trois questions de l’IA par semaine au plus',
    'Réentraînement, versions, retour en arrière',
    'Banc d’essai et contrôle du raisonnement',
  ]],
];

const LIMITES = [
  ['Il ne remplace rien', 'Ni détecteurs, ni extincteurs, ni contrôles réglementaires : il s’y ajoute.'],
  ['Il ne commande rien', 'Aucune machine, aucun dispositif de sécurité : il observe et prévient.'],
  ['Il ne garantit pas tout', 'Un feu sans échauffement préalable ne laisse aucun signe à détecter.'],
  ['Il ne couvre pas encore', 'Gaz ambiants, poussières et niveaux : versions suivantes.'],
];

/** Périmètre de surveillance : ce que SASI fait sur ce site, et ce qu'il ne fait pas. */
export default function Perimetre({ aller }) {
  const D = useDonnees();
  const [signatures, setSignatures] = useState(null);

  useEffect(() => {
    D.causes?.().then((b) => setSignatures(Object.keys(b?.signatures || {}).length || null))
      .catch(() => setSignatures(null));
  }, []);

  const familles = Object.keys(D.familles || {}).length;
  const zones = Object.keys(D.zones || {}).length;
  const cameras = (D.cameras || []).length;

  return (
    <div className="ecran">
      <div>
        <button type="button" className="lien" onClick={() => aller?.('sante')}>‹ Santé du système</button>
      </div>
      <div className="titre">
        <h1>Périmètre de surveillance</h1>
        <span className="sous">Ce que SASI fait{D.nomSite ? ` sur le site « ${D.nomSite} »` : ''}, et ce qu’il ne fait pas</span>
      </div>
      <div className="grille-auto">
        <StatCard size="lg" label="Équipements surveillés" value={String(D.equipements.length)}
          caption={[familles && `${familles} familles`, zones && `${zones} zones`].filter(Boolean).join(', ') || undefined} />
        <StatCard size="lg" label="Caméras thermiques" value={String(cameras)}
          caption={zones ? `pour ${zones} zones` : undefined} />
        <StatCard size="lg" label="Signatures reconnues" value={signatures ? String(signatures) : '—'}
          caption="formes de montée en température" />
      </div>
      <div className="perimetre-blocs">
        {BLOCS.map(([titre, sous, lignes]) => (
          <Panneau key={titre} titre={titre} complement={sous}>
            <ul>{lignes.map((l) => <li key={l}>{l}</li>)}</ul>
          </Panneau>
        ))}
      </div>
      <Panneau titre="Ce que le système ne fait pas" className="perimetre-non">
        <div className="compteurs">
          {LIMITES.map(([titre, texte]) => (
            <div key={titre} className="st8"><b>{titre}</b><p className="note">{texte}</p></div>
          ))}
        </div>
      </Panneau>
    </div>
  );
}
