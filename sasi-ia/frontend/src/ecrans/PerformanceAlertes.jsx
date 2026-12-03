import React, { useEffect, useState } from 'react';

import Panneau from '../composants/Panneau.jsx';
import { useDonnees } from '../services/donnees.jsx';
import { heure } from '../services/format.js';
import { DataTable, EmptyState, Field, Select, StatCard } from '../systeme.js';

const STATUTS = {
  conforme: 'conforme',
  'à surveiller': 'à surveiller',
  'hors cible': 'hors cible',
  information: 'information',
  'sans donnée': 'sans donnée',
};

/**
 * Performance du système d'alerte, au sens d'ISA-18.2 et d'EEMUA 191 (A-01).
 *
 * C'est la langue des responsables sécurité : trop d'alertes par heure, des
 * inondations ou des alertes qui oscillent signalent un système qui épuise
 * l'attention au lieu de la guider.
 */
export default function PerformanceAlertes() {
  const D = useDonnees();
  const [jours, setJours] = useState('7');
  const [operateurs, setOperateurs] = useState('1');
  const [bilan, setBilan] = useState(null);
  const [erreur, setErreur] = useState(null);

  useEffect(() => {
    let vivant = true;
    D.performance?.(Number(jours), Number(operateurs))
      .then((resultat) => { if (vivant) setBilan(resultat); })
      .catch((souci) => { if (vivant) setErreur(souci.message); });
    return () => { vivant = false; };
  }, [jours, operateurs]);

  return (
    <div className="onglet-contenu">
      <div className="filtres">
        <Field label="Période">
          <Select value={jours} onChange={(e) => setJours(e.target.value)}>
            <option value="1">24 heures</option>
            <option value="7">7 jours</option>
            <option value="30">30 jours</option>
          </Select>
        </Field>
        <Field label="Postes qui reçoivent les alertes">
          <Select value={operateurs} onChange={(e) => setOperateurs(e.target.value)}>
            {[1, 2, 3, 4].map((n) => <option key={n} value={n}>{n}</option>)}
          </Select>
        </Field>
      </div>

      {erreur && <p className="note" role="alert">{erreur}</p>}
      {!bilan ? (
        <EmptyState title="Indicateurs indisponibles" tone="neutral">
          Ils sont calculés par le serveur à partir de l’historique des alertes.
        </EmptyState>
      ) : (
        <>
          <Panneau titre="Indicateurs" complement={`${bilan.alertes} alertes sur la période`}>
            <DataTable
              rowKey="clef"
              rows={bilan.indicateurs}
              columns={[
                { key: 'libelle', label: 'Indicateur' },
                { key: 'valeur', label: 'Valeur', align: 'right', width: 120,
                  render: (i) => (i.valeur === null ? '—'
                    : `${String(i.valeur).replace('.', ',')}${i.unite ? ` ${i.unite}` : ''}`) },
                { key: 'cible', label: 'Cible', width: 140 },
                { key: 'statut', label: 'Statut', width: 140,
                  render: (i) => (
                    <span className={`statut-indicateur statut-${i.statut.replace(/\s/g, '-')}`}>
                      {STATUTS[i.statut] || i.statut}
                    </span>
                  ) },
              ]}
            />
            <p className="note">
              Cibles tirées de synthèses d’ISA-18.2 et d’EEMUA 191 ; elles restent à confirmer
              dans le texte des normes avec le responsable sécurité du site.
            </p>
          </Panneau>

          <div className="compteurs">
            {['basse', 'moyenne', 'haute'].map((p) => (
              <StatCard key={p} label={`Priorité ${p}`} size="lg"
                value={String(bilan.repartition[p].part).replace('.', ',')} unit="%"
                caption={`${bilan.repartition[p].nombre} alertes · cible ${bilan.repartition[p].cible} %`} />
            ))}
            <StatCard label="Prise en charge (médiane)" size="lg"
              value={bilan.acquittement.median_s === null ? '—'
                : String(Math.round(bilan.acquittement.median_s / 60))}
              unit="min" caption={`${bilan.acquittement.mesures} alertes prises en charge`} />
          </div>

          <div className="deux-colonnes">
            <Panneau titre="Inondations" complement="plus de 10 alertes en 10 minutes">
              {bilan.inondations.length === 0 ? <p className="note">Aucune.</p> : (
                <ul>
                  {bilan.inondations.map((p) => (
                    <li key={p.debut}>
                      {heure(p.debut * 1000)} → {heure(p.fin * 1000)} : {p.alertes} alertes
                    </li>
                  ))}
                </ul>
              )}
            </Panneau>
            <Panneau titre="Alertes oscillantes" complement="3 alertes ou plus en une heure">
              {bilan.oscillantes.length === 0 ? <p className="note">Aucune.</p> : (
                <ul>
                  {bilan.oscillantes.map((o) => (
                    <li key={o.equipement}>
                      {D.parId[o.equipement]?.nom || o.equipement} : {o.alertes_en_une_heure}
                      {' '}alertes en une heure — seuil ou réglage à revoir.
                    </li>
                  ))}
                </ul>
              )}
            </Panneau>
          </div>

          <Panneau titre="Suspensions" complement="un recours massif masque les défauts">
            {Object.keys(bilan.suspensions).length === 0 ? <p className="note">Aucune.</p> : (
              <ul>
                {Object.entries(bilan.suspensions).map(([type, s]) => (
                  <li key={type}>
                    {type === 'permis_feu' ? 'Permis de feu' : type} : {s.nombre}, soit
                    {' '}{s.duree_h.toFixed(1).replace('.', ',')} h
                  </li>
                ))}
              </ul>
            )}
          </Panneau>
        </>
      )}
    </div>
  );
}
