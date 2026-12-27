import React, { useEffect, useState } from 'react';

import Panneau from '../composants/Panneau.jsx';
import { date } from '../services/format.js';
import { useDonnees } from '../services/donnees.jsx';
import { Button, Chip, DataTable, EmptyState, StatCard } from '../systeme.js';

const ETATS = ['critique', 'à inspecter', 'à surveiller', 'conforme', 'sans mesure'];

const nombre = (valeur, unite = '') => (valeur === null || valeur === undefined ? '—'
  : `${String(valeur).replace('.', ',')}${unite}`);

/**
 * Rapport périodique de thermographie (A-07) : chaque équipement, sa
 * température la plus haute, l'écart électrique selon NETA, ses alertes et
 * ses interventions. Format inspiré de NFPA 70B, lisible par un assureur.
 */
export default function Thermographie() {
  const D = useDonnees();
  const [jours, setJours] = useState('30');
  const [rapport, setRapport] = useState(null);
  const [erreur, setErreur] = useState(null);

  useEffect(() => {
    let vivant = true;
    setErreur(null);
    D.thermographie?.(Number(jours))
      .then((resultat) => { if (vivant) setRapport(resultat); })
      .catch((souci) => { if (vivant) setErreur(souci.message); });
    return () => { vivant = false; };
  }, [jours]);

  const url = D.urlThermographie?.(Number(jours));

  return (
    <div className="onglet-contenu">
      <section className="panneau">
        <div className="lg" role="group" aria-label="Période du rapport">
          <span className="petit">Période</span>
          {[['7', '7 jours'], ['30', '30 jours'], ['90', '90 jours'], ['365', '12 mois']].map(([v, l]) => (
            <Chip key={v} label={l} selected={String(jours) === v} onClick={() => setJours(v)} />
          ))}
          {url && (
            <span className="fin">
              <Button variant="secondary" size="sm" icon="print"
                onClick={() => window.open(url, '_blank', 'noopener')}>
                Version imprimable
              </Button>
            </span>
          )}
        </div>
      </section>
      {erreur && <p className="note" role="alert">{erreur}</p>}
      {!rapport ? (
        <EmptyState title="Rapport indisponible" tone="neutral">
          Il est calculé par le serveur à partir des mesures conservées.
        </EmptyState>
      ) : (
        <>
        <div className="g5">
          {ETATS.map((e) => (
            <StatCard key={e} size="lg" label={e.charAt(0).toUpperCase() + e.slice(1)}
              value={String(rapport.synthese[e] || 0)} />
          ))}
        </div>
        <Panneau titre="Équipements" complement={rapport.periode_couverte?.[0] ? `du ${date(rapport.periode_couverte[0] * 1000)} au ${date(rapport.periode_couverte[1] * 1000)}` : undefined}>
          <DataTable
            rowKey="equipement"
            rows={rapport.equipements}
            columns={[
              { key: 'nom', label: 'Équipement', render: (l) => (
                <div className="deux"><b>{l.nom}</b><span>{l.equipement} · zone {l.zone}</span></div>) },
              { key: 't_max', label: 'T max', align: 'right', width: 90,
                render: (l) => nombre(l.t_max, ' °C') },
              { key: 'part_hors_plage', label: 'Hors plage', align: 'right', width: 110,
                render: (l) => nombre(l.part_hors_plage, ' %') },
              { key: 'ecart_neta_max', label: 'Écart NETA', align: 'right', width: 120,
                render: (l) => nombre(l.ecart_neta_max, ' °C') },
              { key: 'alertes', label: 'Alertes', numeric: true, align: 'right', width: 80 },
              { key: 'interventions', label: 'Bons', numeric: true, align: 'right', width: 70 },
              { key: 'etat', label: 'État', width: 120,
                render: (l) => <strong>{l.etat}</strong> },
              { key: 'motif', label: 'Pourquoi',
                render: (l) => <span className="cellule-raison">{l.motif || '—'}</span> },
            ]}
          />
          <p className="pied">{rapport.reference}</p>
        </Panneau>
        </>
      )}
    </div>
  );
}
