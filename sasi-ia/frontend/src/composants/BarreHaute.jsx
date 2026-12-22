import React, { useState } from 'react';

import { libelleRole } from '../services/session.js';
import { Button } from '../systeme.js';
import DialoguePhrase from './DialoguePhrase.jsx';
import { reglerSon, sonActive } from './Signalements.jsx';

function initiales(nom) {
  return String(nom || '?').split(/[\s.]+/).filter(Boolean).slice(0, 2)
    .map((m) => m[0].toUpperCase()).join('');
}

export default function BarreHaute({
  nomSite, mode, liaison, theme, session, basculerTheme, seDeconnecter, nbATraiter = 0,
  ouvrirATraiter,
}) {
  const [phrase, setPhrase] = useState(false);
  const [son, setSon] = useState(sonActive);
  const etat = mode === 'exemple'
    ? 'données d’exemple'
    : liaison ? 'Mise à jour en direct' : 'Liaison interrompue';
  return (
    <header className="barre">
      <span className="barre-site">
        <i className={`barre-point${liaison ? ' en-ligne' : ''}`} aria-hidden="true" />
        {nomSite} · {etat}
      </span>
      <div className="barre-actions">
        <Button variant="quiet" size="sm" onClick={basculerTheme}>
          {theme === 'dark' ? 'Thème clair' : 'Thème sombre'}
        </Button>
        <Button variant="quiet" size="sm" aria-pressed={son}
          onClick={() => { reglerSon(!son); setSon(!son); }}>
          Son des urgences : {son ? 'activé' : 'coupé'}
        </Button>
        {ouvrirATraiter && (
          <Button variant="secondary" size="sm" icon="bell" onClick={ouvrirATraiter}>
            À traiter · {nbATraiter}
          </Button>
        )}
        <span className="barre-utilisateur">
          <span className="barre-avatar" aria-hidden="true">{initiales(session?.nom)}</span>
          {session?.nom} · {libelleRole(session)}
        </span>
        {mode === 'serveur' && (
          <Button variant="quiet" size="sm" onClick={() => setPhrase(true)}>
            Ma phrase de passe
          </Button>
        )}
        <Button variant="quiet" size="sm" onClick={seDeconnecter}>Se déconnecter</Button>
      </div>
      <DialoguePhrase ouvert={phrase} surFermer={() => setPhrase(false)}
        surChangee={() => { setPhrase(false); seDeconnecter(); }} />
    </header>
  );
}
