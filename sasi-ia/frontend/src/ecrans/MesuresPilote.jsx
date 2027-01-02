import React, { useEffect, useMemo, useState } from 'react';

import Panneau from '../composants/Panneau.jsx';
import { useDonnees } from '../services/donnees.jsx';
import { depuis } from '../services/format.js';
import { Chip, DataTable, EmptyState, StatCard, StatusBanner, TemperatureChart } from '../systeme.js';

const RAFRAICHISSEMENT_MS = 30000;
const QUATRE_HEURES_MS = 4 * 3600 * 1000;

// Catalogue des grandeurs (repris de sfpp/grandeurs.py) : libellé, unité, cadence indicative.
export const GRANDEURS = {
  temperature: ['Température (PT100)', '°C', '1 à 5 Hz'],
  temperature_palier: ['Température de palier', '°C', '1 à 5 Hz'],
  temperature_thermique: ['Température maximale (caméra)', '°C', '1 à 10 Hz'],
  temperature_haut: ['Température, haut du silo', '°C', '0,1 à 1 Hz'],
  temperature_milieu: ['Température, milieu du silo', '°C', '0,1 à 1 Hz'],
  temperature_bas: ['Température, bas du silo', '°C', '0,1 à 1 Hz'],
  courant: ['Courant', 'A', '1 à 10 Hz'],
  courant_l1: ['Courant, phase 1', 'A', '1 à 10 Hz'],
  courant_l2: ['Courant, phase 2', 'A', '1 à 10 Hz'],
  courant_l3: ['Courant, phase 3', 'A', '1 à 10 Hz'],
  tension_l1: ['Tension, phase 1', 'V', '1 à 10 Hz'],
  tension_l2: ['Tension, phase 2', 'V', '1 à 10 Hz'],
  tension_l3: ['Tension, phase 3', 'V', '1 à 10 Hz'],
  tension: ['Tension', 'V', '1 à 10 Hz'],
  vibration_rms: ['Vibration efficace', 'mm/s', '1 à 25,6 kHz au boîtier'],
  vib_bande_1: ['Vibration 10–30 Hz', 'mm/s', '1 à 25,6 kHz au boîtier'],
  vib_bande_2: ['Vibration 30–200 Hz', 'mm/s', '1 à 25,6 kHz au boîtier'],
  vib_bande_3: ['Vibration 200–2 000 Hz', 'mm/s', '1 à 25,6 kHz au boîtier'],
  vib_bande_4: ['Vibration 2–10 kHz', 'mm/s', '1 à 25,6 kHz au boîtier'],
  vitesse: ['Vitesse de rotation', 'tr/min', '1 à 10 Hz'],
  co: ['Monoxyde de carbone', 'ppm', '0,1 à 1 Hz'],
  gaz: ['Gaz combustible', '%LIE', '0,1 à 1 Hz'],
  humidite: ['Humidité', '%', '0,1 à 1 Hz'],
  pression: ['Pression', 'bar', '1 à 10 Hz'],
  fumee: ['Fumée (détecteur certifié)', '%/m', '0,1 à 1 Hz'],
  charge: ['Charge', '%', 'contexte'],
  t_ambiante: ['Ambiance', '°C', 'contexte'],
};

const BANDES = [
  ['vib_bande_1', '10–30 Hz', 'balourd, désalignement'],
  ['vib_bande_2', '30–200 Hz', 'transmission, frottement'],
  ['vib_bande_3', '200–2 000 Hz', 'roulement'],
  ['vib_bande_4', '2–10 kHz', 'chocs de roulement'],
];
const TEMPERATURES = ['temperature_palier', 'temperature', 'temperature_thermique', 'temperature_milieu'];

export function nombre(valeur, decimales = 1) {
  if (valeur === null || valeur === undefined || Number.isNaN(valeur)) return '—';
  return valeur.toLocaleString('fr-FR', { minimumFractionDigits: 0, maximumFractionDigits: decimales });
}

/** Variation d'une grandeur sur les quatre dernières heures, ou null faute d'historique. */
export function variation(historique, grandeur) {
  const points = historique.filter((p) => p.grandeurs?.[grandeur] != null);
  if (points.length < 2) return null;
  const dernier = points[points.length - 1];
  const limite = dernier.horodatage * 1000 - QUATRE_HEURES_MS;
  const ancien = points.find((p) => p.horodatage * 1000 >= limite);
  if (!ancien || ancien === dernier) return null;
  return dernier.grandeurs[grandeur] - ancien.grandeurs[grandeur];
}

/** Mesures brutes des équipements instrumentés (moteur prédictif multigrandeurs). */
export default function MesuresPilote() {
  const D = useDonnees();
  const [etat, setEtat] = useState(null);
  const [erreur, setErreur] = useState(null);
  const [choisi, setChoisi] = useState(null);
  const [historique, setHistorique] = useState([]);

  useEffect(() => {
    let vivant = true;
    const charger = () => D.sfppRisque?.()
      .then((r) => { if (vivant) { setEtat(r); setErreur(null); } })
      .catch((souci) => vivant && setErreur(souci.message || String(souci)));
    charger();
    const minuteur = setInterval(charger, RAFRAICHISSEMENT_MS);
    return () => { vivant = false; clearInterval(minuteur); };
  }, []);

  const instrumentes = useMemo(() => Object.entries(etat?.equipements || {})
    .filter(([, p]) => p && p.grandeurs).map(([id]) => id), [etat]);
  const courant = choisi && instrumentes.includes(choisi) ? choisi : instrumentes[0];

  useEffect(() => {
    if (!courant) return;
    D.sfppHistorique?.(courant, 24).then((h) => setHistorique(h || [])).catch(() => setHistorique([]));
  }, [courant, etat]);

  if (erreur) {
    return <div className="ecran"><StatusBanner kind="technique" title="Mesures indisponibles">{erreur}</StatusBanner></div>;
  }
  if (!etat) return <div className="ecran"><p className="note">Chargement…</p></div>;

  const titre = (
    <div className="titre">
      <h1>Mesures multigrandeurs</h1>
      <span className="sous">grandeurs physiques des équipements instrumentés</span>
      {instrumentes.length > 1 && (
        <div className="fin">
          {instrumentes.map((id) => (
            <Chip key={id} label={D.parId[id]?.nom || id} selected={id === courant}
              onClick={() => setChoisi(id)} />
          ))}
        </div>
      )}
    </div>
  );

  if (!courant) {
    return (
      <div className="ecran">
        {titre}
        <EmptyState title="Aucun équipement instrumenté ne transmet" tone="neutral">
          Cet écran montre les grandeurs reçues par le moteur prédictif : courants, tensions,
          vibration par bande, pression, CO, gaz, fumée. Il se remplit dès que les capteurs
          multigrandeurs (réels ou virtuels) transmettent et que le service « python -m sfpp.service »
          tourne.
        </EmptyState>
      </div>
    );
  }

  const derniere = etat.equipements[courant];
  const grandeurs = derniere.grandeurs || {};
  const presentes = Object.keys(grandeurs).filter((g) => g in GRANDEURS && g !== 'etat');
  const cartes = presentes.filter((g) => !g.startsWith('vib_bande')).slice(0, 8);
  const temperature = TEMPERATURES.find((g) => g in grandeurs);
  const bandes = BANDES.filter(([g]) => g in grandeurs);
  const maxBande = Math.max(...bandes.map(([g]) => grandeurs[g]), 0.001);
  const variationRoulement = variation(historique, 'vib_bande_3');
  const ancienRoulement = variationRoulement != null
    ? grandeurs.vib_bande_3 - variationRoulement : null;
  const recu = derniere.horodatage * 1000;

  return (
    <div className="ecran">
      {titre}
      <div className="compteurs">
        {cartes.map((g) => {
          const ecart = variation(historique, g);
          const [libelle, unite] = GRANDEURS[g];
          const notable = ecart != null && Math.abs(ecart) >= 0.05 * Math.max(Math.abs(grandeurs[g]), 1);
          return (
            <StatCard key={g} size="md" label={libelle} value={nombre(grandeurs[g])} unit={unite}
              delta={notable ? { text: `${ecart > 0 ? '+' : '−'}${nombre(Math.abs(ecart))} ${unite}`,
                direction: ecart > 0 ? 'up' : 'down' } : undefined}
              caption={ecart == null ? 'historique insuffisant' : notable ? 'sur 4 heures' : 'stable sur 4 heures'} />
          );
        })}
      </div>
      <div className="deux-colonnes deux-colonnes-large">
        <Panneau titre={temperature ? GRANDEURS[temperature][0] : 'Température'}
          complement="moyenne par minute, 24 heures">
          {temperature ? (
            <TemperatureChart height={260}
              series={[{ id: temperature, label: GRANDEURS[temperature][0],
                points: historique.filter((p) => p.grandeurs?.[temperature] != null)
                  .map((p) => ({ t: p.horodatage * 1000, v: p.grandeurs[temperature] })) }]}
              emptyMessage="Historique en cours de constitution." />
          ) : <p className="note">Aucune température transmise par cet équipement.</p>}
        </Panneau>
        <Panneau titre="Vibration par bande" complement="valeur efficace en mm/s, calculée au boîtier">
          {bandes.length === 0 ? <p className="note">Aucune mesure de vibration pour cet équipement.</p> : (
            <div className="bandes">
              {bandes.map(([g, nom, sens]) => (
                <div key={g} className="bande">
                  <div className="lg"><b>{nom}</b><span className="petit">{sens}</span>
                    <b className="mono fin">{nombre(grandeurs[g], 2)}</b></div>
                  <span className="jauge-piste"><span className="jauge-valeur"
                    style={{ width: `${Math.round((100 * grandeurs[g]) / maxBande)}%` }} /></span>
                </div>
              ))}
            </div>
          )}
          {variationRoulement != null && ancienRoulement > 0 && Math.abs(variationRoulement) >= 0.05 && (
            <p className="pied">
              La bande 200–2 000 Hz, liée au roulement, a {variationRoulement > 0 ? 'augmenté' : 'baissé'} de{' '}
              {nombre(Math.abs((100 * variationRoulement) / ancienRoulement), 0)} % en quatre heures.
            </p>
          )}
        </Panneau>
      </div>
      <Panneau titre="Grandeurs reçues" complement={`dernière minute close ${depuis(recu, D.maintenant)}`}>
        <DataTable rowKey="id" dense
          rows={presentes.map((g) => ({ id: g, libelle: GRANDEURS[g][0], unite: GRANDEURS[g][1],
            cadence: GRANDEURS[g][2], valeur: grandeurs[g] }))}
          columns={[
            { key: 'libelle', label: 'Grandeur' },
            { key: 'valeur', label: 'Dernière valeur', width: 160, align: 'right',
              render: (l) => `${nombre(l.valeur, 2)} ${l.unite}` },
            { key: 'cadence', label: 'Cadence d’acquisition', width: 220 },
          ]} />
        <p className="note">
          Valeurs moyennées sur la minute par le moteur prédictif ; les cadences sont celles
          proposées pour les essais du pilote, à ajuster après mise en service.
        </p>
      </Panneau>
    </div>
  );
}
