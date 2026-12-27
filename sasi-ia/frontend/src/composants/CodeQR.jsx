import React, { useMemo } from 'react';

import { cheminQR, encoderQR } from '../services/qr.js';

/**
 * Code QR calculé dans le navigateur : son contenu (ici la clé secrète de la
 * double authentification) n'est envoyé à aucun service.
 */
export default function CodeQR({ texte, libelle, taille = 224 }) {
  const qr = useMemo(() => {
    try { return encoderQR(texte); } catch { return null; }
  }, [texte]);
  if (!qr) return null;
  const cote = qr.taille + 8;
  return (
    <svg className="code-qr" width={taille} height={taille} viewBox={`0 0 ${cote} ${cote}`}
      role="img" aria-label={libelle} shapeRendering="crispEdges">
      <rect width={cote} height={cote} fill="#fff" />
      <path d={cheminQR(qr.modules)} fill="#000" />
    </svg>
  );
}
