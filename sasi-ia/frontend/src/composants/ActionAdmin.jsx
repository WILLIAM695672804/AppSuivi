import React, { createContext, useContext } from 'react';
import { createPortal } from 'react-dom';

/** Emplacement des actions principales, dans l'en-tête de l'administration. */
export const EmplacementActions = createContext(null);

/**
 * Place ses enfants dans l'en-tête « Administration », à droite du titre,
 * comme sur les maquettes. Hors de l'administration (tests, autre écran),
 * ils restent là où le composant est écrit.
 */
export default function ActionAdmin({ children }) {
  const cible = useContext(EmplacementActions);
  return cible ? createPortal(children, cible) : <div className="lg action-admin">{children}</div>;
}
