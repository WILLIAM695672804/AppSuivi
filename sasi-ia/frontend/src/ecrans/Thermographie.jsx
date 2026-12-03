import React, { useEffect, useState } from 'react';

import Panneau from '../composants/Panneau.jsx';
import { useDonnees } from '../services/donnees.jsx';
import { Button, DataTable, EmptyState, Field, Select } from '../systeme.js';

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
      <div className="filtres">
        <Field label="Période">
          <Select value={jours} onChange={(e) => setJours(e.target.value)}>
            <option value="7">7 jours</option>
            <option value="30">30 jours</option>
            <option value="90">90 jours</option>
            <option value="365">12 mois</option>
          </Select>
        </Field>
        {url && (
          <span className="filtres-fin">
            <Button variant="secondary" size="sm"
              onClick={() => window.open(url, '_blank', 'noopener')}>
              Version imprimable
            </Button>
          </span>
        )}
      </div>
      {erreur && <p className="note" role="alert">{erreur}</p>}
      {!rapport ? (
        <EmptyState title="Rapport indisponible" tone="neutral">
          Il est calculé par le serveur à partir des mesures conservées.
        </EmptyState>
      ) : (
        <Panneau titre="Équipements" complement={ETATS.map(
          (e) => `${rapport.synthese[e] || 0} ${e}`).join(' · ')}>
          <DataTable
            rowKey="equipement"
            rows={rapport.equipements}
            columns={[
              { key: 'nom', label: 'Équipement', render: (l) => (
                <div><div className="cellule-forte">{l.nom}</div>
                  <div className="cellule-douce">{l.equipement} · zone {l.zone}</div></div>) },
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
          <p className="note">{rapport.reference}</p>
        </Panneau>
      )}
    </div>
  );
}
