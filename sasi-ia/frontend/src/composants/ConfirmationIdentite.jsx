import React, { useEffect, useRef, useState } from 'react';

import { CONFIRMATION_DEMANDEE } from '../services/service.js';
import { confirmerIdentite } from '../services/session.js';
import { Dialog, Field, TextInput } from '../systeme.js';

/**
 * Reconfirmation de l'identité avant une action sensible (OWASP, ASVS 5.0).
 *
 * Le serveur répond 428 ; le client d'API émet CONFIRMATION_DEMANDEE et attend.
 * Ce dialogue demande la phrase de passe et le code du téléphone, puis laisse
 * l'action se rejouer. Une seule instance suffit, montée près de la racine.
 */
export default function ConfirmationIdentite() {
  const attente = useRef(null);
  const [ouvert, setOuvert] = useState(false);
  const [phrase, setPhrase] = useState('');
  const [code, setCode] = useState('');
  const [erreur, setErreur] = useState(null);

  useEffect(() => {
    const surDemande = (evenement) => {
      evenement.preventDefault();
      attente.current?.rejeter(new Error('Une autre confirmation a été demandée.'));
      attente.current = evenement.detail;
      setOuvert(true);
    };
    window.addEventListener(CONFIRMATION_DEMANDEE, surDemande);
    return () => window.removeEventListener(CONFIRMATION_DEMANDEE, surDemande);
  }, []);

  const fermer = () => {
    setOuvert(false); setPhrase(''); setCode(''); setErreur(null);
    attente.current = null;
  };

  const annuler = () => {
    attente.current?.rejeter(new Error('Action annulée : identité non confirmée.'));
    fermer();
  };

  const valider = async () => {
    try {
      await confirmerIdentite(phrase, code.trim());
      const { resoudre } = attente.current || {};
      fermer();
      resoudre?.();
    } catch (souci) {
      setErreur(souci.message || String(souci));
      setCode('');
    }
  };

  return (
    <Dialog open={ouvert} title="Confirmez votre identité" confirmLabel="Confirmer"
      cancelLabel="Annuler" confirmDisabled={!phrase}
      onCancel={annuler} onConfirm={valider}>
      <p className="note">
        Cette action est sensible : elle est autorisée pendant quelques minutes après
        confirmation, et inscrite au journal d’audit.
      </p>
      <Field label="Phrase de passe" required>
        <TextInput type="password" autoComplete="current-password" value={phrase}
          onChange={(e) => { setPhrase(e.target.value); setErreur(null); }} />
      </Field>
      <Field label="Code de l’application"
        hint="Si la double authentification est active sur ce serveur."
        error={erreur || undefined}>
        <TextInput value={code} autoComplete="one-time-code" inputMode="numeric"
          onChange={(e) => { setCode(e.target.value); setErreur(null); }} />
      </Field>
    </Dialog>
  );
}
