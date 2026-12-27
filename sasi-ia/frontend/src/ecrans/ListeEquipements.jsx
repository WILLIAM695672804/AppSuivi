import React, { useState } from 'react';

import { useDonnees, useTemperatures } from '../services/donnees.jsx';
import { degres, heure } from '../services/format.js';
import { Chip, DataTable, LevelBadge, TextInput } from '../systeme.js';

const SUSPENSION = { sommeil: 'En sommeil', maintenance: 'En maintenance', permis_feu: 'Permis de feu' };

function Cran({ n, sur = 3 }) {
  return (
    <span className="cran" aria-hidden="true">
      {Array.from({ length: sur }, (_, i) => <i key={i} className={i < n ? 'on' : ''} />)}
    </span>
  );
}

export default function ListeEquipements({ aller }) {
  const D = useDonnees();
  const temperatures = useTemperatures();
  const suspensions = D.suspensions || [];
  const [recherche, setRecherche] = useState('');
  const [filtre, setFiltre] = useState(null);

  const suspension = (id) => suspensions.find((s) => (s.equipements || []).includes(id));
  const muette = D.alerteTechnique?.camera;
  const surveillance = (e) => {
    if (muette && e.camera === muette) return <span className="etat tech">Caméra muette</span>;
    const s = suspension(e.id);
    if (s) {
      return <span className="etat">{SUSPENSION[s.type] || 'Suspendu'}
        {s.fin_prevue ? ` jusqu’à ${heure(s.fin_prevue * 1000)}` : ''}</span>;
    }
    if (e.enApprentissage) {
      return <span className="etat tiret">Apprentissage, {e.joursApprentissage ?? 0} jours sur 28</span>;
    }
    return 'Active';
  };

  const texte = recherche.trim().toLowerCase();
  const lignes = D.equipements.filter((e) => (
    (!texte || e.nom.toLowerCase().includes(texte) || e.id.toLowerCase().includes(texte))
    && (filtre !== 'alerte' || e.niveau !== 'normal')
    && (filtre !== 'apprentissage' || e.enApprentissage)
    && (filtre !== 'suspendus' || suspension(e.id))
    && (filtre !== 'critiques' || Number(e.criticite) === 3)));

  const colonnes = [
    { key: 'niveau', label: 'Niveau', width: 150,
      render: (e) => <LevelBadge level={e.niveau} size="sm" /> },
    { key: 'nom', label: 'Équipement', render: (e) => (
      <div className="deux"><b>{e.nom}</b><span>{e.id}</span></div>
    ) },
    { key: 'zone', label: 'Zone', width: 220, render: (e) => `${e.zone} · ${D.zones[e.zone] ?? ''}` },
    { key: 'famille', label: 'Famille', width: 200, render: (e) => D.familles[e.famille] },
    { key: 'criticite', label: 'Criticité', width: 120,
      render: (e) => <span className="lg sans-coupure"><Cran n={Number(e.criticite)} />{e.criticite} sur 3</span> },
    { key: 'mesuree', label: 'Mesurée', width: 100, numeric: true, align: 'right',
      render: (e) => degres(temperatures[e.id]?.t) },
    { key: 'attendue', label: 'Attendue', width: 100, numeric: true, align: 'right',
      render: (e) => degres(temperatures[e.id]?.attendu) },
    { key: 'plage', label: 'Plage normale', width: 140, align: 'right',
      render: (e) => `${e.plageBasse} à ${e.plageHaute} °C` },
    { key: 'surveillance', label: 'Surveillance', width: 240, render: surveillance },
  ];
  const puce = (cle, libelle) => (
    <Chip selected={filtre === cle} label={libelle} onClick={() => setFiltre(filtre === cle ? null : cle)} />
  );
  return (
    <div className="ecran">
      <div className="titre">
        <h1>Équipements</h1>
        <span className="sous">{lignes.length === D.equipements.length
          ? `${D.equipements.length} équipements` : `${lignes.length} sur ${D.equipements.length} équipements`}</span>
      </div>
      <section className="panneau">
        <div className="lg">
          <div className="recherche-equipement">
            <TextInput placeholder="Rechercher un nom ou un identifiant" aria-label="Rechercher"
              value={recherche} onChange={(ev) => setRecherche(ev.target.value)} />
          </div>
          <Chip selected={!filtre} label="Tous" onClick={() => setFiltre(null)} />
          {puce('alerte', 'En alerte')}
          {puce('apprentissage', 'En apprentissage')}
          {puce('suspendus', 'Suspendus')}
          {puce('critiques', 'Criticité 3')}
        </div>
      </section>
      <section className="panneau">
        <div className="defile">
          <DataTable columns={colonnes} rows={lignes} rowKey="id"
            onRowOpen={(e) => aller('equipement', e.id)} />
        </div>
      </section>
    </div>
  );
}
