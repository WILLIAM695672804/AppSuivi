import React, { useEffect, useRef, useState } from 'react';

import { libelleRole } from '../services/session.js';
import { Button } from '../systeme.js';
import DialoguePhrase from './DialoguePhrase.jsx';
import { reglerSon, sonActive } from './Signalements.jsx';

function initiales(nom) {
  return String(nom || '?').split(/[\s.]+/).filter(Boolean).slice(0, 2)
    .map((m) => m[0].toUpperCase()).join('');
}

/** Menu du compte : thème, phrase de passe, déconnexion. Se ferme à Échap ou au clic dehors. */
function MenuCompte({ session, mode, theme, basculerTheme, seDeconnecter, changerPhrase }) {
  const [ouvert, setOuvert] = useState(false);
  const cadre = useRef(null);
  useEffect(() => {
    if (!ouvert) return undefined;
    const dehors = (e) => { if (cadre.current && !cadre.current.contains(e.target)) setOuvert(false); };
    const echap = (e) => { if (e.key === 'Escape') setOuvert(false); };
    document.addEventListener('mousedown', dehors);
    document.addEventListener('keydown', echap);
    return () => { document.removeEventListener('mousedown', dehors); document.removeEventListener('keydown', echap); };
  }, [ouvert]);
  const choisir = (action) => () => { setOuvert(false); action(); };
  return (
    <div className="barre-compte" ref={cadre}>
      <button type="button" className="barre-utilisateur" aria-haspopup="menu" aria-expanded={ouvert}
        aria-label={`Mon compte : ${session?.nom ?? ''}`} onClick={() => setOuvert(!ouvert)}>
        <span className="barre-avatar" aria-hidden="true">{initiales(session?.nom)}</span>
        {session?.nom} · {libelleRole(session)}
      </button>
      {ouvert && (
        <div className="barre-menu" role="menu">
          <button type="button" role="menuitem" onClick={choisir(basculerTheme)}>
            {theme === 'dark' ? 'Thème clair' : 'Thème sombre'}
          </button>
          {mode === 'serveur' && (
            <button type="button" role="menuitem" onClick={choisir(changerPhrase)}>Ma phrase de passe</button>
          )}
          <button type="button" role="menuitem" onClick={choisir(seDeconnecter)}>Se déconnecter</button>
        </div>
      )}
    </div>
  );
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
        <Button variant="quiet" size="sm" aria-pressed={son}
          onClick={() => { reglerSon(!son); setSon(!son); }}>
          Son des urgences : {son ? 'activé' : 'coupé'}
        </Button>
        {ouvrirATraiter && (
          <Button variant="secondary" size="sm" icon="bell" onClick={ouvrirATraiter}>
            À traiter · {nbATraiter}
          </Button>
        )}
        <MenuCompte session={session} mode={mode} theme={theme} basculerTheme={basculerTheme}
          seDeconnecter={seDeconnecter} changerPhrase={() => setPhrase(true)} />
      </div>
      <DialoguePhrase ouvert={phrase} surFermer={() => setPhrase(false)}
        surChangee={() => { setPhrase(false); seDeconnecter(); }} />
    </header>
  );
}
