import React, { useState } from 'react';

import { useDonnees } from '../services/donnees.jsx';
import { date, heure } from '../services/format.js';
import { peut } from '../services/session.js';
import { Button, Dialog, Field, Select, StatusBanner, Textarea } from '../systeme.js';

const LIBELLES = {
  maintenance: 'En maintenance',
  sommeil: 'En sommeil',
  permis_feu: 'Permis de feu',
};

const DUREES = {
  sommeil: [[30, '30 minutes'], [60, '1 heure'], [120, '2 heures'], [240, '4 heures'],
    [480, '8 heures'], [720, '12 heures (maximum)']],
  maintenance: [[240, '4 heures'], [480, '8 heures'], [1440, '24 heures'],
    [4320, '3 jours'], [10080, '7 jours (maximum)']],
};

/** « à 14 h 05 » le jour même, « au 04/12/2026 à 14 h 05 » sinon. */
export function echeance(instant, maintenant = Date.now()) {
  const memeJour = new Date(instant).toDateString() === new Date(maintenant).toDateString();
  return memeJour ? `à ${heure(instant)}` : `au ${date(instant)} à ${heure(instant)}`;
}

/**
 * Suspension d'un équipement : maintenance ou mise en sommeil (A-02).
 *
 * Toute suspension a un motif, un auteur et une échéance ; elle se lève seule.
 * Le bandeau rappelle qu'une urgence sur seuil fixe passe toujours.
 */
export default function PanneauSuspension({ equipement }) {
  const D = useDonnees();
  const [nature, setNature] = useState(null);
  const [motif, setMotif] = useState('');
  const [duree, setDuree] = useState('240');
  const suspension = D.suspensionDe?.(equipement.id) || null;

  const ouvrir = (choix) => {
    setNature(choix);
    setMotif('');
    setDuree(choix === 'maintenance' ? '1440' : '240');
  };

  const confirmer = async () => {
    await D.suspendre(nature, equipement.id, { motif: motif.trim(), dureeMin: Number(duree) });
    setNature(null);
  };

  const lever = () => D.suspendre(suspension.type === 'maintenance' ? 'maintenance' : 'sommeil',
    equipement.id, { actif: false });

  const peutLever = suspension && (suspension.type === 'maintenance'
    ? peut(D.session, 'maintenance')
    : peut(D.session, suspension.type === 'permis_feu' ? 'permis_feu' : 'sommeil'));

  return (
    <>
      {suspension && (
        <StatusBanner kind="maintenance" title={`${LIBELLES[suspension.type]} jusqu’${
          echeance(suspension.fin_prevue * 1000)}`}>
          {suspension.motif} — décidé par {suspension.par}. Les alertes de cet équipement
          sont retenues, sauf urgence sur seuil fixe, qui passe toujours.
          {peutLever && (
            <Button size="sm" variant="quiet" onClick={lever}>Lever maintenant</Button>
          )}
        </StatusBanner>
      )}

      {!suspension && peut(D.session, 'maintenance') && (
        <Button variant="secondary" onClick={() => ouvrir('maintenance')}>
          Mettre en maintenance
        </Button>
      )}
      {!suspension && peut(D.session, 'sommeil') && (
        <Button variant="quiet" onClick={() => ouvrir('sommeil')}>Mettre en sommeil</Button>
      )}

      <Dialog
        open={Boolean(nature)}
        title={nature === 'maintenance' ? 'Mettre en maintenance' : 'Mettre en sommeil'}
        confirmLabel="Confirmer"
        cancelLabel="Annuler"
        confirmDisabled={motif.trim().length < 3}
        onCancel={() => setNature(null)}
        onConfirm={confirmer}
      >
        <Field label="Motif" required
          hint="Il figure au journal d’audit et dans le tableau de performance.">
          <Textarea rows={2} value={motif} onChange={(e) => setMotif(e.target.value)} />
        </Field>
        <Field label="Durée" required hint="La suspension se lève seule à l’échéance.">
          <Select value={duree} onChange={(e) => setDuree(e.target.value)}>
            {(DUREES[nature] || []).map(([valeur, libelle]) => (
              <option key={valeur} value={valeur}>{libelle}</option>
            ))}
          </Select>
        </Field>
        <p className="note">
          Une urgence sur seuil fixe passera toujours : c’est la protection de dernier recours.
        </p>
      </Dialog>
    </>
  );
}
