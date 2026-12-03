import React, { useEffect, useState } from 'react';

import { useDonnees } from '../services/donnees.jsx';
import { heure } from '../services/format.js';
import { peut } from '../services/session.js';
import { Button, Dialog, Field, TextInput, Textarea } from '../systeme.js';
import DialogueFinBon from './DialogueFinBon.jsx';
import Panneau from './Panneau.jsx';

export const STATUTS = { ouvert: 'Ouvert', en_cours: 'En cours', termine: 'Terminé', annule: 'Annulé' };

/**
 * Bon d'intervention (A-05) : créé depuis l'alerte en un geste, avec le
 * diagnostic du moment figé dedans, puis suivi jusqu'à sa fin.
 */
export default function PanneauIntervention({ alerte, surBons }) {
  const D = useDonnees();
  const [bons, setBons] = useState([]);
  const [creation, setCreation] = useState(false);
  const [assigne, setAssigne] = useState('');
  const [consigne, setConsigne] = useState('');
  const [fin, setFin] = useState(null);
  const [message, setMessage] = useState(null);
  const autorise = peut(D.session, 'intervenir');

  const recharger = () => D.interventions?.(alerte.id)
    .then((liste) => { setBons(liste); surBons?.(liste); })
    .catch(() => {});
  useEffect(() => { recharger(); }, [alerte.id]);

  const executer = async (operation) => {
    setMessage(null);
    try {
      await operation();
      await recharger();
      return true;
    } catch (souci) {
      setMessage(souci.message || String(souci));
      return false;
    }
  };

  const creer = async () => {
    if (await executer(() => D.creerIntervention(alerte.equipement,
      { assigne_a: assigne.trim(), consigne: consigne.trim() }, alerte))) {
      setCreation(false);
      setAssigne('');
      setConsigne('');
    }
  };

  const terminer = async (corps) => {
    if (await executer(() => D.modifierIntervention(fin.id, corps))) setFin(null);
  };

  const ouvert = bons.find((b) => ['ouvert', 'en_cours'].includes(b.statut));

  return (
    <Panneau titre="Bon d’intervention">
      {bons.length === 0 && <p className="note">Aucun bon pour cette alerte.</p>}
      {bons.map((b) => (
        <div key={b.id} className="bon">
          <p>
            <strong>{b.id}</strong> · {STATUTS[b.statut]} · créé à {heure(b.cree_le * 1000)}
            {b.assigne_a && ` · confié à ${b.assigne_a}`}
          </p>
          {b.consigne && <p className="note">{b.consigne}</p>}
          {b.travaux && <p>Travaux : {b.travaux}</p>}
          {autorise && ['ouvert', 'en_cours'].includes(b.statut) && (
            <div className="cellule-actions">
              {b.statut === 'ouvert' && (
                <Button size="sm" variant="quiet"
                  onClick={() => executer(() => D.modifierIntervention(b.id,
                    { statut: 'en_cours' }))}>
                  Commencer
                </Button>
              )}
              <Button size="sm" variant="secondary" onClick={() => setFin(b)}>Terminer</Button>
            </div>
          )}
        </div>
      ))}
      {autorise && !ouvert && alerte.etat !== 'cloturee' && (
        <Button variant="secondary" onClick={() => setCreation(true)}>
          Créer un bon d’intervention
        </Button>
      )}
      {message && <p className="note" role="alert">{message}</p>}

      <Dialog open={creation} title="Créer un bon d’intervention" confirmLabel="Créer"
        cancelLabel="Annuler" onCancel={() => setCreation(false)} onConfirm={creer}>
        <p className="note">
          Le diagnostic du moment (températures, cause probable, action conseillée) est
          joint au bon et ne changera plus.
        </p>
        <Field label="Confié à">
          <TextInput value={assigne} onChange={(e) => setAssigne(e.target.value)} />
        </Field>
        <Field label="Consigne">
          <Textarea rows={2} value={consigne} onChange={(e) => setConsigne(e.target.value)} />
        </Field>
      </Dialog>

      <DialogueFinBon bon={fin} surAnnuler={() => setFin(null)} surConfirmer={terminer} />
    </Panneau>
  );
}
