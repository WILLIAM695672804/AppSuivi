import React, { useState } from 'react';

import DialogueCloture from '../composants/DialogueCloture.jsx';
import { useDonnees } from '../services/donnees.jsx';
import { peut, rolesAutorises } from '../services/session.js';
import { duree, heure } from '../services/format.js';
import {
  Button, Chip, DataTable, EmptyState, LEVEL_LABEL, LevelBadge, NIVEAUX, STATE_LABEL,
} from '../systeme.js';

const ETATS = ['ouverte', 'acquittee', 'assignee', 'cloturee'];

function exporter(lignes, D) {
  const entetes = ['id', 'equipement', 'nom', 'zone', 'niveau', 'etat', 'debut',
    'duree', 'en_charge', 'raison'];
  const echapper = (valeur) => `"${String(valeur ?? '').replace(/"/g, '""')}"`;
  const contenu = [entetes.join(';')].concat(lignes.map((l) => [
    l.id, l.equipement, D.parId[l.equipement]?.nom, D.parId[l.equipement]?.zone,
    LEVEL_LABEL[l.niveau], STATE_LABEL[l.etat], new Date(l.debut).toISOString(),
    duree(l.debut, l.fin, D.maintenant), l.assignee || '', l.raison,
  ].map(echapper).join(';'))).join('\n');

  const lien = document.createElement('a');
  lien.href = URL.createObjectURL(new Blob([`﻿${contenu}`], { type: 'text/csv' }));
  lien.download = 'alertes.csv';
  lien.click();
  URL.revokeObjectURL(lien.href);
}

const GRAVITE = { normal: 0, information: 1, surveillance: 2, inspection: 3, urgence: 4 };

/** Tri stable par colonne ; le niveau suit la gravité, à égalité la plus récente d'abord. */
export function trier(lignes, { key, dir }) {
  const sens = dir === 'asc' ? 1 : -1;
  const valeur = (l) => (key === 'niveau' ? GRAVITE[l.niveau] ?? -1 : l[key]);
  return [...lignes].sort((a, b) => {
    const va = valeur(a);
    const vb = valeur(b);
    if (va !== vb) {
      if (va === undefined || va === null) return 1;
      if (vb === undefined || vb === null) return -1;
      return (va < vb ? -1 : 1) * sens;
    }
    return (b.debut || 0) - (a.debut || 0);
  });
}

const JOUR = 24 * 3600 * 1000;

function degres(v) {
  return Number.isFinite(Number(v)) ? `${Number(v).toFixed(1).replace('.', ',')} °C` : '—';
}

/** Lecture rapide de l'alerte choisie, avec les actions permises au rôle. */
function LectureRapide({ alerte, D, aller, surCloture }) {
  const e = D.parId[alerte.equipement];
  const ecart = Number.isFinite(alerte.tMesuree) && Number.isFinite(alerte.tAttendue)
    ? alerte.tMesuree - alerte.tAttendue : null;
  const ouverte = alerte.etat !== 'cloturee';
  return (
    <aside className="panneau st lecture-rapide" aria-label={`Lecture rapide de ${alerte.id}`}>
      <div className="lg">
        <LevelBadge level={alerte.niveau} tone="solid" />
        <span className="mono">{alerte.id}</span>
        <span className="fin petit">Lecture rapide</span>
      </div>
      <div>
        <h2 className="lecture-titre">{e?.nom ?? alerte.equipement}</h2>
        <p className="petit">
          {alerte.equipement} · Zone {e?.zone ?? '—'} · {STATE_LABEL[alerte.etat]?.toLowerCase()}
          {' '}depuis {duree(alerte.debut, alerte.fin, D.maintenant)}
        </p>
      </div>
      <p>{alerte.raison}</p>
      {alerte.action && (
        <div className="action"><h3>Action conseillée</h3><p className="action-texte">{alerte.action}</p></div>
      )}
      <dl className="dl">
        <dt>Mesurée</dt><dd className="mono">{degres(alerte.tMesuree)}</dd>
        <dt>Attendue</dt><dd className="mono">{degres(alerte.tAttendue)}</dd>
        <dt>Écart</dt><dd className="mono">{ecart === null ? '—' : `${ecart >= 0 ? '+' : ''}${degres(ecart)}`}</dd>
      </dl>
      <div className="st8">
        {ouverte && alerte.etat === 'ouverte' && peut(D.session, 'prendre_en_charge') && (
          <Button variant="primary"
            onClick={() => D.action(alerte.equipement, 'acquitter', { par: D.session.nom })}>
            Prendre en charge
          </Button>
        )}
        {ouverte && peut(D.session, 'assigner') && (
          <Button variant="secondary"
            onClick={() => D.action(alerte.equipement, 'assigner', { par: D.session.nom, a_qui: 'technicien' })}>
            {alerte.assignee ? 'Réassigner à un technicien' : 'Assigner à un technicien'}
          </Button>
        )}
        {ouverte && peut(D.session, 'cloturer') && (
          <Button variant="secondary" onClick={() => surCloture(alerte)}>Clôturer</Button>
        )}
        <Button variant="quiet" onClick={() => aller('alerte', alerte.id)}>Ouvrir la fiche</Button>
      </div>
      {alerte.relance && (
        <p className="pied">Relance envoyée : aucune prise en charge en 10 minutes.</p>
      )}
      {!ouverte && alerte.justifiee !== undefined && alerte.justifiee !== null && (
        <p className="pied">{alerte.justifiee ? 'Alerte jugée justifiée à la clôture.' : 'Fausse alerte, signalée à la clôture.'}</p>
      )}
    </aside>
  );
}

export default function ListeAlertes({ aller }) {
  const D = useDonnees();
  const [niveaux, setNiveaux] = useState([]);
  const [etats, setEtats] = useState(['ouverte', 'acquittee', 'assignee']);
  const [zone, setZone] = useState(null);
  const [jours, setJours] = useState(7);
  const [relance, setRelance] = useState(false);
  const [tri, setTri] = useState({ key: 'niveau', dir: 'desc' });
  const [choisie, setChoisie] = useState(null);
  const [aCloturer, setACloturer] = useState(null);
  const peutCloturer = peut(D.session, 'cloturer');

  const bascule = (valeur, liste, majorer) => majorer(
    liste.includes(valeur) ? liste.filter((v) => v !== valeur) : [...liste, valeur]);
  const toutEffacer = () => { setNiveaux([]); setEtats([]); setRelance(false); setZone(null); };

  // Le tableau du système visuel affiche le sens du tri sans trier : c'est ici
  // qu'on trie, à chaque rendu, pour que l'ordre tienne quand le direct ajoute
  // ou modifie une alerte. Une alerte en cours reste visible quelle que soit la période.
  const toutes = [...D.alertes, ...D.historique];
  const lignes = trier(toutes.filter((a) => (
    (niveaux.length === 0 || niveaux.includes(a.niveau))
    && (etats.length === 0 || etats.includes(a.etat))
    && (!zone || String(D.parId[a.equipement]?.zone) === zone)
    && (a.etat !== 'cloturee' || !a.debut || a.debut >= D.maintenant - jours * JOUR)
    && (!relance || a.relance))), tri);
  const enCours = lignes.filter((l) => l.etat !== 'cloturee').length;
  const selection = lignes.find((l) => l.id === choisie) || lignes[0];

  const colonnes = [
    { key: 'niveau', label: 'Niveau', sortable: true, width: 150,
      render: (l) => (
        <LevelBadge level={l.niveau} size="sm"
          tone={['inspection', 'urgence'].includes(l.niveau) && l.etat !== 'cloturee' ? 'solid' : 'soft'} />
      ) },
    { key: 'id', label: 'Alerte', width: 90, render: (l) => <span className="mono sans-coupure">{l.id}</span> },
    { key: 'equipement', label: 'Équipement', width: 210, render: (l) => (
      <div className="deux">
        <b>{D.parId[l.equipement]?.nom ?? l.equipement}</b>
        <span>{l.equipement} · Zone {D.parId[l.equipement]?.zone}</span>
      </div>
    ) },
    { key: 'etat', label: 'État', width: 120,
      render: (l) => <span className={`etat${l.etat === 'cloturee' ? ' tiret' : ''}`}>{STATE_LABEL[l.etat]}</span> },
    { key: 'debut', label: 'Début', sortable: true, width: 80,
      render: (l) => heure(l.debut) },
    { key: 'duree', label: 'Durée', numeric: true, align: 'right', width: 80,
      render: (l) => <span className="sans-coupure">{duree(l.debut, l.fin, D.maintenant)}</span> },
    { key: 'raison', label: 'Raison', render: (l) => (
      <div className="deux">
        <span className="cellule-raison">{l.raison}</span>
        {l.relance && <span>Relance envoyée, plus de 10 min</span>}
      </div>
    ) },
    { key: 'assignee', label: 'En charge', width: 100, render: (l) => l.assignee || '—' },
  ];

  return (
    <div className="ecran">
      <div className="titre">
        <h1>Alertes</h1>
        <span className="sous">{lignes.length} affichée{lignes.length > 1 ? 's' : ''}, dont {enCours} en cours</span>
        <div className="fin">
          <Button variant="secondary" size="sm" icon="download" onClick={() => exporter(lignes, D)}>
            Exporter la liste filtrée
          </Button>
        </div>
      </div>
      {!peutCloturer && (
        <p className="note">
          La clôture, avec la réponse « alerte justifiée ? » qui fait apprendre l’IA, est
          réservée au rôle {rolesAutorises('cloturer')}.
        </p>
      )}

      <section className="panneau filtres-panneau">
        <div className="lg">
          <span className="petit filtres-titre">Niveau</span>
          {NIVEAUX.map((n) => (
            <Chip key={n} selected={niveaux.includes(n)} label={LEVEL_LABEL[n]}
              onClick={() => bascule(n, niveaux, setNiveaux)} />
          ))}
          <span className="petit filtres-suite">Zone</span>
          <Chip selected={!zone} label="Toutes" onClick={() => setZone(null)} />
          {Object.keys(D.zones).map((z) => (
            <Chip key={z} selected={zone === z} label={z} title={D.zones[z]}
              aria-label={`Zone ${z}`} onClick={() => setZone(zone === z ? null : z)} />
          ))}
          <span className="petit filtres-suite">Période</span>
          <Chip selected={jours === 7} label="7 jours" onClick={() => setJours(7)} />
          <Chip selected={jours === 30} label="30 jours" onClick={() => setJours(30)} />
        </div>
        <div className="lg">
          <span className="petit filtres-titre">État</span>
          {ETATS.map((e) => (
            <Chip key={e} selected={etats.includes(e)} label={STATE_LABEL[e]}
              onClick={() => bascule(e, etats, setEtats)} />
          ))}
          <Chip selected={relance} label="Relance envoyée" onClick={() => setRelance(!relance)} />
          <div className="fin">
            <Button variant="quiet" size="sm" onClick={toutEffacer}>Tout effacer</Button>
          </div>
        </div>
      </section>

      {toutes.length === 0 ? (
        <section className="panneau">
          <EmptyState title="Aucune alerte en cours" tone="ok">
            Tous les équipements sont dans leur comportement habituel.
          </EmptyState>
        </section>
      ) : (
        <div className="large lecture">
          <section className="panneau">
            <div className="defile">
              <DataTable
                columns={colonnes}
                rows={lignes}
                rowKey="id"
                sort={tri}
                selectedKey={selection?.id}
                onSort={(key, dir) => setTri({ key, dir })}
                onRowOpen={(l) => setChoisie(l.id)}
                rowClassName={(l) => (l.niveau === 'urgence' && l.etat !== 'cloturee' ? 'ligne-urgence' : undefined)}
                empty={(
                  <EmptyState title="Aucune alerte ne correspond" tone="neutral"
                    action={<Button variant="secondary" onClick={toutEffacer}>Effacer les filtres</Button>}>
                    Élargissez la période ou retirez un filtre.
                  </EmptyState>
                )}
              />
            </div>
            {lignes.length > 0 && <p className="petit">1 à {lignes.length} sur {lignes.length}</p>}
          </section>
          {selection ? (
            <LectureRapide alerte={selection} D={D} aller={aller} surCloture={setACloturer} />
          ) : <aside className="panneau"><p className="note">Choisissez une alerte.</p></aside>}
        </div>
      )}

      <DialogueCloture
        alerte={aCloturer}
        ouvert={Boolean(aCloturer)}
        surFermeture={() => setACloturer(null)}
        surCloture={(reponse) => D.action(aCloturer.equipement, 'cloturer',
          { par: D.session.nom, ...reponse })}
      />
    </div>
  );
}
