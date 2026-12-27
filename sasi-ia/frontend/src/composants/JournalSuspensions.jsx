import React, { useEffect, useState } from 'react';

import { useDonnees } from '../services/donnees.jsx';
import { date, heure } from '../services/format.js';
import { Chip, DataTable, EmptyState, StatCard } from '../systeme.js';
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
export default function JournalSuspensions({ type = null, titre = 'Journal des suspensions', synthese = false }) {
  const D = useDonnees();
  const [filtre, setFiltre] = useState(null);
  const [journal, setJournal] = useState(null);
  const [erreur, setErreur] = useState(null);

  useEffect(() => {
    D.journalSuspensions?.()
      .then((liste) => setJournal(liste || []))
      .catch((souci) => { setJournal([]); setErreur(souci.message || String(souci)); });
  }, [D.suspensions]);

  if (journal === null) return null;
  const choisi = type || filtre;
  const lignes = journal.filter((s) => !choisi || s.type === choisi);
  const depuis = D.maintenant / 1000 - 7 * 86400;
  const heures = (nature) => journal.filter((s) => s.type === nature).reduce((total, s) => {
    const debut = Math.max(s.debut || 0, depuis);
    const fin = Math.min(s.fin || s.fin_prevue || D.maintenant / 1000, D.maintenant / 1000);
    return total + Math.max(0, fin - debut) / 3600;
  }, 0).toLocaleString('fr-FR', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const suspendus = new Set((D.suspensions || []).flatMap((s) => s.equipements || [])).size;

  const panneau = (
    <Panneau titre={titre} complement="les plus récentes d’abord">
      {!type && synthese && (
        <div className="lg" role="group" aria-label="Nature de la suspension">
          <Chip label="Toutes" selected={!filtre} onClick={() => setFiltre(null)} />
          {Object.entries(TYPES_SUSPENSION).map(([clef, libelle]) => (
            <Chip key={clef} label={libelle} selected={filtre === clef} onClick={() => setFiltre(clef)} />
          ))}
        </div>
      )}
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
      {synthese && (
        <p className="pied">Une urgence sur seuil fixe outrepasse toujours la suspension ; l’événement est alors inscrit dans l’historique de l’alerte.</p>
      )}
    </Panneau>
  );
  if (!synthese) return panneau;
  return (
    <div className="st">
      <div className="g4">
        <StatCard size="lg" label="Suspendus en ce moment" value={String(suspendus)}
          caption={`sur ${D.equipements.length} équipements`} />
        <StatCard size="lg" label="Permis de feu" value={heures('permis_feu')} unit="h" caption="sur 7 jours" />
        <StatCard size="lg" label="Maintenance" value={heures('maintenance')} unit="h" caption="sur 7 jours" />
        <StatCard size="lg" label="Sommeil" value={heures('sommeil')} unit="h" caption="sur 7 jours" />
      </div>
      {panneau}
    </div>
  );
}
