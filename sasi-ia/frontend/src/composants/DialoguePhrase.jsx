import React, { useState } from 'react';

import { useDonnees } from '../services/donnees.jsx';
import { Dialog, Field, TextInput } from '../systeme.js';

const LONGUEUR_MINIMALE = 15;     // NIST SP 800-63B-4, comme le serveur

/**
 * Changement de sa propre phrase de passe. Le serveur ferme ensuite toutes
 * les sessions du compte : on se reconnecte avec la nouvelle phrase.
 */
export default function DialoguePhrase({ ouvert, surFermer, surChangee }) {
  const D = useDonnees();
  const [ancienne, setAncienne] = useState('');
  const [phrase, setPhrase] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [erreur, setErreur] = useState(null);

  const vider = () => { setAncienne(''); setPhrase(''); setConfirmation(''); setErreur(null); };
  const tropCourte = phrase.length > 0 && phrase.length < LONGUEUR_MINIMALE;
  const differente = confirmation.length > 0 && confirmation !== phrase;

  const valider = async () => {
    setErreur(null);
    try {
      await D.changerPhrase(ancienne, phrase);
      vider();
      surChangee?.();
    } catch (souci) {
      setErreur(souci.message || String(souci));
    }
  };

  return (
    <Dialog open={ouvert} title="Changer ma phrase de passe" confirmLabel="Changer"
      cancelLabel="Annuler"
      confirmDisabled={!ancienne || phrase.length < LONGUEUR_MINIMALE || confirmation !== phrase}
      onCancel={() => { vider(); surFermer(); }} onConfirm={valider}>
      <Field label="Phrase actuelle" required>
        <TextInput type="password" autoComplete="current-password" value={ancienne}
          onChange={(e) => setAncienne(e.target.value)} />
      </Field>
      <Field label="Nouvelle phrase" required
        hint={`Au moins ${LONGUEUR_MINIMALE} caractères ; une courte phrase se retient mieux `
          + 'qu’un mot compliqué.'}
        error={tropCourte ? `Encore ${LONGUEUR_MINIMALE - phrase.length} caractères.` : undefined}>
        <TextInput type="password" autoComplete="new-password" value={phrase}
          onChange={(e) => setPhrase(e.target.value)} />
      </Field>
      <Field label="Confirmation" required
        error={differente ? 'Les deux phrases diffèrent.' : undefined}>
        <TextInput type="password" autoComplete="new-password" value={confirmation}
          onChange={(e) => setConfirmation(e.target.value)} />
      </Field>
      {erreur && <p className="note" role="alert">{erreur}</p>}
      <p className="note">Toutes vos sessions seront fermées : reconnectez-vous ensuite.</p>
    </Dialog>
  );
}
