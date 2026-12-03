import React, { useEffect, useState } from 'react';

import Panneau from '../composants/Panneau.jsx';
import PanneauEtiquetage from '../composants/PanneauEtiquetage.jsx';
import { useDonnees } from '../services/donnees.jsx';
import { heure, pourcentage } from '../services/format.js';
import { DataTable, EmptyState, StatusBanner } from '../systeme.js';

const RAFRAICHISSEMENT_MS = 60_000;
const NIVEAUX_CLASSE = { C0: 'normal', C1: 'surveillance', C2: 'inspection', C3: 'urgence' };

/** Probabilité en pourcentage, en gras au-dessus du seuil d'alerte. */
function texteProbabilite(valeur) {
  return pourcentage(valeur * 100, valeur < 0.1 ? 1 : 0);
}

function Probabilite({ valeur, seuil }) {
  if (valeur === null || valeur === undefined) return '—';
  const texte = texteProbabilite(valeur);
  const bulle = seuil === undefined || seuil === null ? undefined
    : `seuil d’alerte de ce modèle : ${texteProbabilite(seuil)}`;
  return valeur >= (seuil ?? 1)
    ? <strong className="au-dessus-seuil" title={bulle}>{texte}</strong>
    : <span title={bulle}>{texte}</span>;
}

/** Courbe compacte d'une probabilité sur les dernières heures (SVG, sans bibliothèque). */
export function Courbe({ points, cle, seuil, titre }) {
  if (!points || points.length < 2) return <p className="note">Historique insuffisant.</p>;
  const largeur = 600;
  const hauteur = 120;
  const t0 = points[0].horodatage;
  const t1 = points[points.length - 1].horodatage;
  const maximum = Math.max(seuil || 0, ...points.map((p) => p[cle] || 0), 0.05);
  const x = (t) => ((t - t0) / Math.max(t1 - t0, 1)) * largeur;
  const y = (v) => hauteur - (v / maximum) * (hauteur - 10);
  const trace = points.map((p, i) => `${i ? 'L' : 'M'}${x(p.horodatage).toFixed(1)},${y(p[cle] || 0).toFixed(1)}`).join(' ');
  return (
    <svg viewBox={`0 0 ${largeur} ${hauteur}`} className="courbe-risque" role="img"
      aria-label={titre}>
      {seuil !== undefined && seuil !== null && (
        <line x1="0" x2={largeur} y1={y(seuil)} y2={y(seuil)} className="courbe-seuil" />
      )}
      <path d={trace} className="courbe-trace" fill="none" />
    </svg>
  );
}

/**
 * Risque incendie (niveau 5 du document SFPP) : pour chaque équipement, la
 * probabilité d'un départ de feu à 5, 15 et 30 minutes, la classe de risque,
 * le scénario probable, le niveau de confiance et l'action recommandée.
 */
export default function RisqueIncendie() {
  const D = useDonnees();
  const [etat, setEtat] = useState(null);
  const [choisi, setChoisi] = useState(null);
  const [historique, setHistorique] = useState([]);
  const [erreur, setErreur] = useState(null);

  useEffect(() => {
    let vivant = true;
    const charger = () => D.sfppRisque?.()
      .then((r) => { if (vivant) { setEtat(r); setErreur(null); } })
      .catch((souci) => vivant && setErreur(souci.message || String(souci)));
    charger();
    const minuteur = setInterval(charger, RAFRAICHISSEMENT_MS);
    return () => { vivant = false; clearInterval(minuteur); };
  }, []);

  useEffect(() => {
    if (!choisi) return;
    D.sfppHistorique?.(choisi, 6).then(setHistorique).catch(() => setHistorique([]));
  }, [choisi, etat]);

  if (erreur) return <div className="ecran"><StatusBanner kind="technique" title="Risque indisponible">{erreur}</StatusBanner></div>;
  if (!etat) return <div className="ecran"><p className="note">Chargement…</p></div>;

  const lignes = D.equipements
    .map((e) => ({ id: e.id, nom: e.nom, ...(etat.equipements?.[e.id] || {}) }))
    .filter((l) => etat.equipements && l.id in etat.equipements);
  const selection = lignes.find((l) => l.id === choisi);

  return (
    <div className="ecran">
      <h1>Risque incendie</h1>
      {!etat.actif && (
        <EmptyState title="Moteur prédictif SFPP inactif" tone="neutral">
          Aucune prédiction reçue. Le moteur fonctionne sur les sites équipés de capteurs
          multigrandeurs : lancer « lancer_sfpp.py --en-service », puis le service
          « python -m sfpp.service ».
        </EmptyState>
      )}
      {etat.actif && (
        <Panneau titre="Probabilité de départ de feu"
          complement="mise à jour chaque minute ; en gras, au-dessus du seuil d’alerte">
          <p className="note">
            Les seuils sont bas (souvent sous 2 %) : choisis pour anticiper 95 % des départs de
            feu de la validation, ils signalent une probabilité inhabituelle, non une certitude.
            Survolez une valeur pour voir son seuil.
          </p>
          <DataTable
            rowKey="id"
            rows={lignes}
            selectedKey={choisi}
            onRowOpen={(l) => setChoisi(l.id)}
            columns={[
              { key: 'nom', label: 'Équipement' },
              { key: 'classe', label: 'Classe', width: 150, render: (l) => (l.classe
                ? <span className={`classe-risque niveau-${NIVEAUX_CLASSE[l.classe]}`}>
                  {l.classe} · {etat.classes?.[l.classe]?.libelle}</span> : '—') },
              { key: 'p5', label: '5 min', width: 70,
                render: (l) => <Probabilite valeur={l.p5} seuil={l.seuils?.p5} /> },
              { key: 'p15', label: '15 min', width: 70,
                render: (l) => <Probabilite valeur={l.p15} seuil={l.seuils?.p15} /> },
              { key: 'p30', label: '30 min', width: 70,
                render: (l) => <Probabilite valeur={l.p30} seuil={l.seuils?.p30} /> },
              { key: 'scenario', label: 'Scénario probable',
                render: (l) => l.scenario_libelle || '—' },
              { key: 'confiance', label: 'Confiance', width: 90, render: (l) => l.confiance || '—' },
              { key: 'horodatage', label: 'À', width: 70,
                render: (l) => (l.horodatage ? heure(l.horodatage * 1000) : '—') },
            ]}
          />
        </Panneau>
      )}

      {selection && (
        <div className="deux-colonnes">
          <Panneau titre={selection.nom} complement={`modèle ${selection.version || '—'}`}>
            <dl className="details-risque">
              <dt>Score de risque R(t)</dt>
              <dd>{selection.risque?.toFixed(2)} (A {selection.score_anomalie?.toFixed(2)} ·
                C {selection.risque_classe?.toFixed(2)} · T {selection.derive?.toFixed(2)})</dd>
              <dt>Poids de la fusion</dt>
              <dd>{(selection.poids_fusion || []).map((w) => w.toFixed(2)).join(' / ')}</dd>
              <dt>Température prévue</dt>
              <dd>+5 min : {selection.prevision_5min} °C · +15 min : {selection.prevision_15min} °C ·
                +30 min : {selection.prevision_30min} °C</dd>
              <dt>Seuils d’alerte</dt>
              <dd>{selection.seuils ? ['p5', 'p15', 'p30'].map((h) => (selection.seuils[h] !== undefined
                ? `${h.slice(1)} min : ${texteProbabilite(selection.seuils[h])}` : null))
                .filter(Boolean).join(' · ') : '—'}</dd>
              <dt>Incertitude</dt>
              <dd>{selection.incertitude} ({selection.confiance})</dd>
              <dt>Action recommandée</dt>
              <dd>{selection.action}</dd>
            </dl>
            <h3>Probabilité à 30 minutes, six dernières heures</h3>
            <Courbe points={historique} cle="p30" seuil={selection.seuils?.p30}
              titre="Probabilité de départ de feu à 30 minutes" />
            <p className="note">
              Le score R(t) est un indicateur interne ; seules P5, P15 et P30 sont des
              probabilités, calibrées sur les campagnes d’essais du jumeau numérique.
            </p>
          </Panneau>
          <PanneauEtiquetage equipement={selection} classes={etat.classes} />
        </div>
      )}
    </div>
  );
}
