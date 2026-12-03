import React, { useEffect, useState } from 'react';

import { useDonnees } from '../services/donnees.jsx';
import { date, heure } from '../services/format.js';
import { DataTable, EmptyState } from '../systeme.js';
import Panneau from './Panneau.jsx';

export const TYPES_SUSPENSION = {
  sommeil: 'Mise en sommeil', maintenance: 'Maintenance', permis_feu: 'Permis de feu',
};

const instant = (secondes) => (secondes
  ? `${date(secondes * 1000)} ${heure(secondes * 1000)}` : '—');

/**
 * Journal des suspensions (A-02, A-12) : qui a fait taire quel équipement,
 * pourquoi, combien de temps, et qui a levé la suspension. C'est la trace
 * qu'attend l'ISA-18.2 pour toute alarme mise hors service.
 */
export default function JournalSuspensions({ type = null, titre = 'Journal des suspensions' }) {
  const D = useDonnees();
  const [journal, setJournal] = useState(null);
  const [erreur, setErreur] = useState(null);

  useEffect(() => {
    D.journalSuspensions?.()
      .then((liste) => setJournal(liste || []))
      .catch((souci) => { setJournal([]); setErreur(souci.message || String(souci)); });
  }, [D.suspensions]);

  if (journal === null) return null;
  const lignes = journal.filter((s) => !type || s.type === type);

  return (
    <Panneau titre={titre} complement="les plus récentes d’abord">
      {erreur && <p className="note" role="alert">{erreur}</p>}
      {lignes.length === 0 ? (
        <EmptyState title="Aucune suspension enregistrée" tone="neutral">
          Tous les équipements sont restés sous surveillance.
        </EmptyState>
      ) : (
        <DataTable
          rowKey="id"
          rows={lignes}
          columns={[
            { key: 'id', label: 'Réf.', width: 80 },
            ...(type ? [] : [{ key: 'type', label: 'Nature', width: 130,
              render: (s) => TYPES_SUSPENSION[s.type] || s.type }]),
            { key: 'equipements', label: 'Équipements',
              render: (s) => s.equipements.map((e) => D.parId[e]?.nom || e).join(', ') },
            { key: 'motif', label: 'Motif' },
            { key: 'par', label: 'Par', width: 120 },
            { key: 'debut', label: 'Début', width: 140, render: (s) => instant(s.debut) },
            { key: 'fin', label: 'Fin', width: 170, render: (s) => (s.fin
              ? `${instant(s.fin)}${s.levee_par ? ` · ${s.levee_par}` : ''}`
              : `prévue ${instant(s.fin_prevue)}`) },
          ]}
        />
      )}
    </Panneau>
  );
}
