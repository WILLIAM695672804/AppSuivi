// Utilitaires communs aux sections de la console.

import { useCallback, useEffect, useState } from 'react';

/** Date lisible, depuis une chaîne ISO (UTC) ou un nombre de secondes. */
export function quand(valeur) {
  if (valeur === null || valeur === undefined || valeur === '') return '—';
  const instant = typeof valeur === 'number' ? new Date(valeur * 1000) : new Date(valeur);
  if (Number.isNaN(instant.getTime())) return String(valeur);
  return instant.toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' });
}

export function octets(valeur) {
  if (!valeur && valeur !== 0) return '—';
  const unites = ['o', 'Ko', 'Mo', 'Go', 'To'];
  let v = valeur; let i = 0;
  while (v >= 1024 && i < unites.length - 1) { v /= 1024; i += 1; }
  return `${v.toLocaleString('fr-FR', { maximumFractionDigits: i ? 1 : 0 })} ${unites[i]}`;
}

/** Charge une ressource et donne de quoi la recharger : { valeur, erreur, recharger }. */
export function useChargement(charger, dependances = []) {
  const [valeur, setValeur] = useState(null);
  const [erreur, setErreur] = useState(null);
  const recharger = useCallback(() => {
    setErreur(null);
    return charger().then(setValeur).catch((souci) => setErreur(souci.message || String(souci)));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, dependances);
  useEffect(() => { recharger(); }, [recharger]);
  return { valeur, erreur, recharger, setValeur };
}
