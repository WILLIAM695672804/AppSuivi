import React, { useState } from 'react';

import EnAttente from '../composants/EnAttente.jsx';
import Panneau from '../composants/Panneau.jsx';
import { useDonnees, useSerie, useSeries } from '../services/donnees.jsx';
import { depuis } from '../services/format.js';
import { Button, Chip, StatCard, TemperatureChart } from '../systeme.js';

const PERIODES = [[2, '2 h'], [24, '24 h'], [168, '7 jours'], [720, '30 jours']];
const MINUTE = 60000;

function virgule(valeur, decimales = 1) {
  return Number.isFinite(valeur) ? valeur.toFixed(decimales).replace('.', ',') : '—';
}

/** Pente en °C par minute sur les 40 dernières minutes de la série (null si trop peu de points). */
export function pente(points, minutes = 40) {
  const valides = (points || []).filter((p) => Number.isFinite(p.v));
  if (valides.length < 2) return null;
  const fin = valides.at(-1);
  const debut = valides.find((p) => p.t >= fin.t - minutes * MINUTE) || valides[0];
  const ecart = (fin.t - debut.t) / MINUTE;
  return ecart >= 1 ? (fin.v - debut.v) / ecart : null;
}

/** Fichier CSV des courbes affichées, horodatage ISO, une ligne par mesure. */
function exporter(nom, courbes) {
  const lignes = ['equipement;horodatage;temperature_mesuree'];
  courbes.forEach(({ id, points }) => (points || []).forEach((p) => {
    if (Number.isFinite(p.v)) lignes.push(`${id};${new Date(p.t).toISOString()};${p.v}`);
  }));
  const lien = document.createElement('a');
  lien.href = URL.createObjectURL(new Blob([lignes.join('\n')], { type: 'text/csv' }));
  lien.download = `${nom}.csv`;
  lien.click();
  setTimeout(() => URL.revokeObjectURL(lien.href), 1000);
}

export default function SuiviTemperatures() {
  const D = useDonnees();
  const [zone, setZone] = useState(Object.keys(D.zones)[0]);
  const [heures, setHeures] = useState(24);
  const [choisi, setChoisi] = useState(null);

  const liste = D.equipements.filter((e) => String(e.zone) === String(zone));
  const seul = liste.length === 1 || Boolean(choisi);
  const cible = choisi ? D.parId[choisi] : liste[0];
  const comparees = liste.slice(0, 5);

  const brutes = useSeries(seul ? [] : comparees, { heures });
  const donnees = useSerie(cible, { heures });

  // Libellé court : les noms complets débordent du graphique en comparaison.
  const series = (brutes || []).map((s, i) => ({
    id: comparees[i].id, label: comparees[i].id, points: s.mesure,
  }));
  const derniere = donnees?.mesure?.filter((p) => Number.isFinite(p.v)).at(-1);
  const attendue = donnees?.attendu?.filter((p) => Number.isFinite(p.v)).at(-1);
  const p40 = pente(donnees?.mesure);
  const periodes = seul && cible
    ? D.alertes.filter((a) => a.equipement === cible.id && a.debut)
      .map((a) => ({ from: a.debut, to: a.fin || D.maintenant, level: a.niveau, id: a.id }))
    : [];
  const pret = seul ? Boolean(donnees) : Boolean(brutes);

  return (
    <div className="ecran">
      <div className="titre">
        <h1>Suivi des températures</h1>
        <div className="fin">
          <Button variant="secondary" size="sm" icon="download" disabled={!pret}
            onClick={() => exporter(seul ? cible.id : `zone-${zone}`, seul
              ? [{ id: cible.id, points: donnees.mesure }] : series)}>
            Exporter les données
          </Button>
        </div>
      </div>

      <section className="panneau filtres-panneau">
        <div className="lg">
          <span className="petit">Zone</span>
          {Object.entries(D.zones).map(([numero, nom]) => (
            <Chip key={numero} selected={String(zone) === numero} title={nom} label={`Zone ${numero}`}
              onClick={() => { setZone(numero); setChoisi(null); }} />
          ))}
        </div>
        <div className="lg">
          <span className="petit">Période</span>
          {PERIODES.map(([valeur, libelle]) => (
            <Chip key={valeur} selected={heures === valeur} label={libelle}
              onClick={() => setHeures(valeur)} />
          ))}
          <span className="petit filtres-suite">Équipements</span>
          {liste.map((e) => (
            <Chip key={e.id} selected={choisi === e.id} label={e.nom}
              onClick={() => setChoisi(choisi === e.id ? null : e.id)} />
          ))}
        </div>
      </section>

      <Panneau className="panneau-courbe grand"
        titre={seul ? `${cible?.nom} · ${cible?.id}` : `Zone ${zone} · ${D.zones[zone]}`}
        complement={seul ? `famille ${D.familles?.[cible?.famille] ?? cible?.famille ?? '—'}`
          : `${comparees.length} équipements comparés`}>
        {!pret ? <EnAttente hauteur={360} /> : (
          <TemperatureChart
            series={seul ? [{ id: cible.id, label: cible.nom, points: donnees.mesure }] : series}
            expected={seul ? { points: donnees.attendu } : undefined}
            normalRange={seul ? [cible.plageBasse, cible.plageHaute] : undefined}
            thresholds={seul ? [
              { level: 'inspection', value: cible.seuilInspection },
              { level: 'urgence', value: cible.seuilUrgence },
            ] : undefined}
            periods={periodes}
            height={360}
            selectedId={choisi}
            onSelect={(id) => setChoisi(id === choisi ? null : id)}
            caption={seul
              ? 'Mesure en trait plein, température attendue en pointillé. Une interruption n’est pas comblée : la caméra n’a pas mesuré.'
              : 'Cliquez une courbe pour n’afficher qu’un équipement.'}
            emptyMessage="Aucune mesure sur cette période. Choisissez une autre période."
          />
        )}
      </Panneau>

      {pret && seul && (
        <div className="g4">
          <StatCard size="md" label="Température mesurée" value={virgule(derniere?.v)} unit="°C"
            caption={derniere ? depuis(derniere.t, D.maintenant) : 'aucune mesure'} />
          <StatCard size="md" label="Température attendue" value={virgule(attendue?.v)} unit="°C"
            caption="selon la charge, l’ambiance et la marche" />
          <StatCard size="md" label="Pente sur 40 min" value={p40 === null ? '—' : `${p40 >= 0 ? '+' : ''}${virgule(p40, 2)}`}
            unit="°C/min" caption={p40 === null ? 'trop peu de mesures'
              : p40 > 0.05 ? 'la montée se poursuit' : p40 < -0.05 ? 'la température baisse' : 'température stable'} />
          <StatCard size="md" label="Plage normale" value={`${virgule(cible.plageBasse, 0)}–${virgule(cible.plageHaute, 0)}`}
            unit="°C" caption={`inspection à ${virgule(cible.seuilInspection, 0)} °C, urgence à ${virgule(cible.seuilUrgence, 0)} °C`} />
        </div>
      )}
      {pret && !seul && (
        <div className="g4">
          {series.slice(0, 4).map((s, i) => {
            const v = s.points?.filter((p) => Number.isFinite(p.v)).at(-1);
            const a = brutes[i]?.attendu?.filter((p) => Number.isFinite(p.v)).at(-1);
            return (
              <StatCard key={s.id} size="md" label={comparees[i].nom} value={virgule(v?.v)} unit="°C"
                caption={a ? `attendue ${virgule(a.v)} °C` : s.id} />
            );
          })}
        </div>
      )}
    </div>
  );
}
