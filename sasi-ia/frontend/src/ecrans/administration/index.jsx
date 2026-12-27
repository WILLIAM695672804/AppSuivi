import React, { useState } from 'react';

import { EmplacementActions } from '../../composants/ActionAdmin.jsx';

import AlertesTechniques from './AlertesTechniques.jsx';
import Audit from './Audit.jsx';
import BancEssai from './BancEssai.jsx';
import Cameras from './Cameras.jsx';
import Equipements from './Equipements.jsx';
import MessagesEnvoyes from './MessagesEnvoyes.jsx';
import EssaisPresentation from './EssaisPresentation.jsx';
import Modele from './Modele.jsx';
import MoteurSFPP from './MoteurSFPP.jsx';
import QuestionsIA from './QuestionsIA.jsx';
import Raisonnement from './Raisonnement.jsx';
import RetoursTerrain from './RetoursTerrain.jsx';
import Signatures from './Signatures.jsx';
import Utilisateurs from './Utilisateurs.jsx';

// Navigation secondaire groupée (nouveau design) : plus de rangée de dix onglets.
export const GROUPES = [
  ['Site', [['cameras', 'Caméras et zones', Cameras], ['equipements', 'Équipements', Equipements]]],
  ['Personnes', [['utilisateurs', 'Utilisateurs et astreintes', Utilisateurs],
    ['messages', 'Messages envoyés', MessagesEnvoyes]]],
  ['Intelligence', [['modele', 'Modèle', Modele], ['sfpp', 'Moteur prédictif', MoteurSFPP],
    ['raisonnement', 'Raisonnement', Raisonnement],
    ['signatures', 'Signatures de défaillance', Signatures],
    ['retours', 'Retours du terrain', RetoursTerrain],
    ['questions', 'Questions de l’IA', QuestionsIA], ['essai', 'Banc d’essai', BancEssai]]],
  ['Contrôle', [['essais', 'Essais et présentation', EssaisPresentation],
    ['techniques', 'Alertes techniques', AlertesTechniques],
    ['audit', 'Journal d’audit', Audit]]],
];
const TOUS = GROUPES.flatMap(([, liens]) => liens);

export default function Administration({ id }) {
  const [onglet, setOnglet] = useState(TOUS.some(([clef]) => clef === id) ? id : 'cameras');
  const [emplacement, setEmplacement] = useState(null);
  const [, libelle, Contenu] = TOUS.find(([clef]) => clef === onglet) || TOUS[0];

  return (
    <div className="ecran">
      <div className="titre">
        <h1>Administration</h1><span className="sous">{libelle}</span>
        <div className="fin" ref={setEmplacement} />
      </div>
      <div className="adm">
        <nav aria-label="Administration" className="panneau adm-nav">
          {GROUPES.map(([nom, liens]) => (
            <div key={nom} className="adm-groupe">
              <div className="adm-titre">{nom}</div>
              {liens.map(([clef, texte]) => (
                <button key={clef} type="button" className="lien-adm"
                  aria-current={onglet === clef ? 'page' : undefined}
                  onClick={() => { setOnglet(clef); window.location.hash = `#administration/${clef}`; }}>
                  {texte}
                </button>
              ))}
            </div>
          ))}
        </nav>
        <div className="adm-contenu">
          <EmplacementActions.Provider value={emplacement}><Contenu key={onglet} /></EmplacementActions.Provider>
        </div>
      </div>
    </div>
  );
}
