import React, { useEffect, useState } from 'react';

import DialogueFinBon from '../composants/DialogueFinBon.jsx';
import Panneau from '../composants/Panneau.jsx';
import { STATUTS } from '../composants/PanneauIntervention.jsx';
import { useDonnees } from '../services/donnees.jsx';
import { date, heure } from '../services/format.js';
import { peut } from '../services/session.js';
import {
  Button, DataTable, Dialog, EmptyState, Field, Select, StatCard, Textarea,
} from '../systeme.js';

const FILTRES = [
  ['ouverts', 'Ouverts et en cours'],
  ['termine', 'Terminés'],
  ['annule', 'Annulés'],
  ['tous', 'Tous'],
];
const OUVERTS = ['ouvert', 'en_cours'];

function retenir(bons, filtre) {
  if (filtre === 'tous') return bons;
  if (filtre === 'ouverts') return bons.filter((b) => OUVERTS.includes(b.statut));
  return bons.filter((b) => b.statut === filtre);
}

/**
 * Registre des bons d'intervention (A-05) : tous les bons du site, pas
 * seulement ceux d'une alerte. Le technicien y retrouve son travail du jour,
 * le responsable de maintenance ce qui reste ouvert et depuis quand.
 */
export default function Interventions({ aller }) {
  const D = useDonnees();
  const [bons, setBons] = useState(null);
  const [filtre, setFiltre] = useState('ouverts');
  const [fin, setFin] = useState(null);
  const [annulation, setAnnulation] = useState(null);
  const [motif, setMotif] = useState('');
  const [message, setMessage] = useState(null);
  const autorise = peut(D.session, 'intervenir');

  const recharger = () => D.interventions?.()
    .then((liste) => setBons([...liste].sort((a, b) => b.cree_le - a.cree_le)))
    .catch((souci) => { setBons([]); setMessage(souci.message || String(souci)); });
  useEffect(() => { recharger(); }, []);

  const executer = async (identifiant, corps) => {
    setMessage(null);
    try {
      await D.modifierIntervention(identifiant, corps);
      await recharger();
      return true;
    } catch (souci) {
      setMessage(souci.message || String(souci));
      return false;
    }
  };

  if (bons === null) return <div className="ecran"><p className="note">Chargement…</p></div>;

  const affiches = retenir(bons, filtre);
  const ouverts = bons.filter((b) => OUVERTS.includes(b.statut));
  const immediats = ouverts.filter((b) => b.priorite === 'immédiate');

  return (
    <div className="ecran">
      <h1>Bons d’intervention<span className="titre-compte">{ouverts.length} ouverts</span></h1>

      <div className="compteurs">
        <StatCard label="Ouverts ou en cours" value={ouverts.length} />
        <StatCard label="Priorité immédiate" value={immediats.length}
          level={immediats.length ? 'urgence' : undefined} />
        <StatCard label="Terminés" value={bons.filter((b) => b.statut === 'termine').length} />
      </div>

      <Panneau titre="Registre des bons">
        <Field label="Afficher">
          <Select value={filtre} onChange={(e) => setFiltre(e.target.value)}>
            {FILTRES.map(([valeur, libelle]) => (
              <option key={valeur} value={valeur}>{libelle}</option>
            ))}
          </Select>
        </Field>
        {message && <p className="note" role="alert">{message}</p>}
        {affiches.length === 0 ? (
          <EmptyState title="Aucun bon dans cette sélection" tone="neutral">
            Un bon se crée depuis la fiche d’une alerte ouverte.
          </EmptyState>
        ) : (
          <DataTable
            rowKey="id"
            rows={affiches}
            onRowOpen={(b) => aller?.('alerte', b.alerte)}
            columns={[
              { key: 'id', label: 'Bon', width: 90 },
              { key: 'equipement', label: 'Équipement',
                render: (b) => D.parId[b.equipement]?.nom || b.equipement },
              { key: 'priorite', label: 'Priorité', width: 120,
                render: (b) => b.priorite || '—' },
              { key: 'statut', label: 'Statut', width: 90, render: (b) => STATUTS[b.statut] },
              { key: 'assigne_a', label: 'Confié à', width: 130,
                render: (b) => b.assigne_a || '—' },
              { key: 'cree_le', label: 'Créé le', width: 140,
                render: (b) => `${date(b.cree_le * 1000)} ${heure(b.cree_le * 1000)}` },
              { key: 'diagnostic', label: 'Diagnostic figé',
                render: (b) => b.diagnostic?.cause || b.diagnostic?.raison || '—' },
              { key: 'travaux', label: 'Travaux', render: (b) => b.travaux || '—' },
              { key: 'actions', label: '', width: 230, render: (b) => (
                autorise && OUVERTS.includes(b.statut) ? (
                  <div className="cellule-actions" onClick={(e) => e.stopPropagation()}>
                    {b.statut === 'ouvert' && (
                      <Button size="sm" variant="quiet"
                        onClick={() => executer(b.id, { statut: 'en_cours' })}>
                        Commencer
                      </Button>
                    )}
                    <Button size="sm" variant="secondary" onClick={() => setFin(b)}>
                      Terminer
                    </Button>
                    <Button size="sm" variant="quiet" onClick={() => setAnnulation(b)}>
                      Annuler
                    </Button>
                  </div>
                ) : null) },
            ]}
          />
        )}
        <p className="note">
          Une alerte ne se clôture pas tant qu’un de ses bons reste ouvert, sauf choix
          explicite consigné au journal.
        </p>
      </Panneau>

      <DialogueFinBon bon={fin} surAnnuler={() => setFin(null)}
        surConfirmer={async (corps) => { if (await executer(fin.id, corps)) setFin(null); }} />

      <Dialog open={Boolean(annulation)} title={annulation ? `Annuler ${annulation.id}` : ''}
        confirmLabel="Annuler le bon" cancelLabel="Revenir"
        confirmDisabled={motif.trim().length < 3}
        onCancel={() => { setAnnulation(null); setMotif(''); }}
        onConfirm={async () => {
          const corps = { statut: 'annule', travaux: `Annulé : ${motif.trim()}` };
          if (await executer(annulation.id, corps)) {
            setAnnulation(null);
            setMotif('');
          }
        }}>
        <Field label="Motif de l’annulation" required>
          <Textarea rows={2} value={motif} onChange={(e) => setMotif(e.target.value)} />
        </Field>
      </Dialog>
    </div>
  );
}
