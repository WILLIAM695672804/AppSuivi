import React, { useState } from 'react';

import JournalSuspensions from '../composants/JournalSuspensions.jsx';
import Panneau from '../composants/Panneau.jsx';
import { useDonnees } from '../services/donnees.jsx';
import { heure } from '../services/format.js';
import { peut } from '../services/session.js';
import {
  Button, Checkbox, DataTable, EmptyState, Field, Select, TextInput, Textarea,
} from '../systeme.js';

const DUREES = [[60, '1 heure'], [120, '2 heures'], [240, '4 heures'], [480, '8 heures'],
  [720, '12 heures (maximum)']];

/**
 * Permis de feu (A-12) : soudure, découpage, meulage près d'un équipement surveillé.
 *
 * La chaleur est voulue : sans permis, ces travaux déclenchent de fausses
 * alertes, et l'IA apprendrait ensuite à ne plus voir une vraie chauffe à cet
 * endroit. Le permis suspend les équipements désignés jusqu'à son échéance ;
 * une urgence sur seuil fixe passe toujours.
 */
export default function PermisFeu() {
  const D = useDonnees();
  const [choisis, setChoisis] = useState([]);
  const [motif, setMotif] = useState('');
  const [responsable, setResponsable] = useState('');
  const [duree, setDuree] = useState('240');
  const [message, setMessage] = useState(null);
  const autorise = peut(D.session, 'permis_feu');
  const permis = (D.suspensions || []).filter((s) => s.type === 'permis_feu');

  const basculer = (identifiant) => setChoisis(choisis.includes(identifiant)
    ? choisis.filter((e) => e !== identifiant) : [...choisis, identifiant]);

  const ouvrir = async () => {
    setMessage(null);
    try {
      const reponse = await D.ouvrirPermis({ equipements: choisis, motif: motif.trim(),
        responsable: responsable.trim(), duree_min: Number(duree) });
      setMessage(`Permis ${reponse.reference} ouvert jusqu’à ${heure(reponse.fin_prevue * 1000)}.`);
      setChoisis([]);
      setMotif('');
      setResponsable('');
    } catch (souci) {
      setMessage(souci.message || String(souci));
    }
  };

  return (
    <div className="ecran">
      <h1>Permis de feu<span className="titre-compte">{permis.length} en cours</span></h1>

      <Panneau titre="Permis en cours">
        {permis.length === 0 ? (
          <EmptyState title="Aucun permis de feu en cours" tone="neutral">
            Tous les équipements sont surveillés normalement.
          </EmptyState>
        ) : (
          <DataTable
            rowKey="id"
            rows={permis}
            columns={[
              { key: 'id', label: 'Permis', width: 110 },
              { key: 'equipements', label: 'Équipements',
                render: (p) => p.equipements.map((e) => D.parId[e]?.nom || e).join(', ') },
              { key: 'motif', label: 'Travaux' },
              { key: 'par', label: 'Délivré par', width: 140 },
              { key: 'fin_prevue', label: 'Jusqu’à', width: 100,
                render: (p) => heure(p.fin_prevue * 1000) },
              { key: 'actions', label: '', width: 120, render: (p) => (autorise ? (
                <Button size="sm" variant="quiet"
                  onClick={(e) => { e.stopPropagation(); D.clorePermis(p.id); }}>
                  Clore
                </Button>
              ) : null) },
            ]}
          />
        )}
      </Panneau>

      {autorise ? (
        <Panneau titre="Délivrer un permis">
          <Field label="Équipements proches des travaux" required>
            <div className="liste-cases">
              {D.equipements.map((e) => (
                <Checkbox key={e.id} label={`${e.nom} (${e.id})`}
                  checked={choisis.includes(e.id)} onChange={() => basculer(e.id)} />
              ))}
            </div>
          </Field>
          <Field label="Nature des travaux" required>
            <Textarea rows={2} value={motif} onChange={(e) => setMotif(e.target.value)} />
          </Field>
          <Field label="Responsable des travaux">
            <TextInput value={responsable} onChange={(e) => setResponsable(e.target.value)} />
          </Field>
          <Field label="Durée" required>
            <Select value={duree} onChange={(e) => setDuree(e.target.value)}>
              {DUREES.map(([valeur, libelle]) => (
                <option key={valeur} value={valeur}>{libelle}</option>
              ))}
            </Select>
          </Field>
          <Button variant="primary" disabled={!choisis.length || motif.trim().length < 3}
            onClick={ouvrir}>
            Délivrer le permis
          </Button>
          {message && <p className="note" role="status">{message}</p>}
          <p className="note">
            Une urgence sur seuil fixe passe toujours, même sous permis de feu.
          </p>
        </Panneau>
      ) : (
        <p className="note">Délivrance réservée au responsable sécurité.</p>
      )}

      <JournalSuspensions type="permis_feu" titre="Historique des permis" />
    </div>
  );
}
