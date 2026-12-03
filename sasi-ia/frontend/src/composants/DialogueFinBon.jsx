import React, { useEffect, useState } from 'react';

import { Dialog, Field, TextInput, Textarea } from '../systeme.js';

/**
 * Clôture d'un bon d'intervention : les travaux réalisés sont obligatoires
 * (le serveur refuse un bon terminé sans eux), les pièces et la durée servent
 * au rapport de thermographie et à l'historique de l'équipement.
 */
export default function DialogueFinBon({ bon, surAnnuler, surConfirmer }) {
  const [travaux, setTravaux] = useState('');
  const [pieces, setPieces] = useState('');
  const [duree, setDuree] = useState('');

  useEffect(() => {
    setTravaux(bon?.travaux || '');
    setPieces(bon?.pieces || '');
    setDuree(bon?.duree_min ? String(bon.duree_min) : '');
  }, [bon?.id]);

  const dureeValide = duree === '' || (Number(duree) >= 0 && Number(duree) <= 10000);

  return (
    <Dialog open={Boolean(bon)} title={bon ? `Terminer ${bon.id}` : ''} confirmLabel="Terminer"
      cancelLabel="Annuler" confirmDisabled={!travaux.trim() || !dureeValide}
      onCancel={surAnnuler}
      onConfirm={() => surConfirmer({
        statut: 'termine', travaux: travaux.trim(), pieces: pieces.trim(),
        ...(duree !== '' ? { duree_min: Number(duree) } : {}),
      })}>
      <Field label="Travaux réalisés" required>
        <Textarea rows={3} value={travaux} onChange={(e) => setTravaux(e.target.value)} />
      </Field>
      <Field label="Pièces remplacées">
        <TextInput value={pieces} onChange={(e) => setPieces(e.target.value)} />
      </Field>
      <Field label="Durée de l’intervention (minutes)"
        error={dureeValide ? undefined : 'Entre 0 et 10 000 minutes.'}>
        <TextInput type="number" min="0" value={duree}
          onChange={(e) => setDuree(e.target.value)} />
      </Field>
    </Dialog>
  );
}
