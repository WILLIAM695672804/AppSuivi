import React, { useEffect, useState } from 'react';

import PanneauEtiquetage from '../composants/PanneauEtiquetage.jsx';
import { useDonnees } from '../services/donnees.jsx';
import { heure, pourcentage } from '../services/format.js';
import { EmptyState, StatCard, StatusBanner } from '../systeme.js';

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

const RANG_CLASSE = { C3: 4, C2: 3, C1: 2, C0: 1, C4: 1 };

function Cran({ n }) {
  return (
    <span className="cran" aria-hidden="true">
      {[0, 1, 2, 3].map((i) => <i key={i} className={i < n ? 'on' : ''} />)}
    </span>
  );
}

function degres(v) {
  return Number.isFinite(Number(v)) ? Number(v).toFixed(1).replace('.', ',') : '—';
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

  const lignes = !etat ? [] : D.equipements
    .map((e) => ({ id: e.id, nom: e.nom, ...(etat.equipements?.[e.id] || {}) }))
    .filter((l) => etat.equipements && l.id in etat.equipements)
    .sort((a, b) => (RANG_CLASSE[b.classe] || 0) - (RANG_CLASSE[a.classe] || 0)
      || (b.p30 || 0) - (a.p30 || 0));
  const selection = lignes.find((l) => l.id === choisi) || lignes[0];

  useEffect(() => {
    if (!selection) return;
    D.sfppHistorique?.(selection.id, 6).then(setHistorique).catch(() => setHistorique([]));
  }, [selection?.id, etat]);

  if (erreur) return <div className="ecran"><StatusBanner kind="technique" title="Risque indisponible">{erreur}</StatusBanner></div>;
  if (!etat) return <div className="ecran"><p className="note">Chargement…</p></div>;

  const debutCourbe = historique[0]?.horodatage;
  const finCourbe = historique.at(-1)?.horodatage;

  return (
    <div className="ecran">
      <div className="titre">
        <h1>Risque incendie</h1>
        <span className="sous">
          {etat.actif ? `${lignes.length} équipements instrumentés, prédiction chaque minute`
            : 'Probabilité d’un départ de feu à 5, 15 et 30 minutes'}
        </span>
      </div>
      {!etat.actif && (
        <section className="panneau">
          <EmptyState title="Prédiction inactive" tone="neutral">
            Aucune prédiction reçue. Elle fonctionne sur les sites équipés de capteurs
            multigrandeurs ; prévenez l’administrateur.
          </EmptyState>
        </section>
      )}
      {etat.actif && (
        <div className="g3">
          {lignes.map((l) => (
            <button type="button" key={l.id} aria-pressed={selection?.id === l.id}
              className={`panneau carte-risque${selection?.id === l.id ? ' choisie' : ''}`}
              onClick={() => setChoisi(l.id)}>
              <span className="lg"><b className="carte-risque-nom">{l.nom}</b>
                <span className="mono petit fin">{l.id}</span></span>
              <span className="lg">
                <Cran n={RANG_CLASSE[l.classe] || 0} />
                <span className={`fort classe-risque niveau-${NIVEAUX_CLASSE[l.classe] || 'normal'}`}>
                  {l.classe ? `${l.classe} · ${etat.classes?.[l.classe]?.libelle ?? ''}` : '—'}</span>
              </span>
              <span className="carte-risque-probas">
                {[['p5', '5 min'], ['p15', '15 min'], ['p30', '30 min']].map(([cle, libelle]) => (
                  <span key={cle}>
                    <span className="petit">{libelle}</span>
                    <b className="mono"><Probabilite valeur={l[cle]} seuil={l.seuils?.[cle]} /></b>
                    <span className="petit">{l.seuils?.[cle] !== undefined
                      ? `seuil ${texteProbabilite(l.seuils[cle])}` : ''}</span>
                  </span>
                ))}
              </span>
            </button>
          ))}
        </div>
      )}

      {etat.actif && selection && (
        <div className="large">
          <section className="panneau grand st">
            <div className="ph"><h2>{selection.nom}</h2>
              <span className="comp">
                scénario probable : {selection.scenario_libelle || '—'} · confiance {selection.confiance || '—'}
                {selection.horodatage ? ` · calculé à ${heure(selection.horodatage * 1000)}` : ''}
              </span>
            </div>
            {selection.action && (
              <div className="action"><h3>Action recommandée</h3><p>{selection.action}</p></div>
            )}
            <div className="g4">
              <StatCard size="md" label="Probabilité à 30 min"
                value={selection.p30 === undefined || selection.p30 === null ? '—'
                  : texteProbabilite(selection.p30).replace(/\s?%$/, '')} unit="%"
                caption={selection.seuils?.p30 !== undefined
                  ? `seuil d’alerte : ${texteProbabilite(selection.seuils.p30)}` : undefined} />
              <StatCard size="md" label="Température prévue, +5 min" value={degres(selection.prevision_5min)} unit="°C" />
              <StatCard size="md" label="Température prévue, +15 min" value={degres(selection.prevision_15min)} unit="°C" />
              <StatCard size="md" label="Température prévue, +30 min" value={degres(selection.prevision_30min)} unit="°C" />
            </div>
            <div className="st8">
              <div className="h3">Probabilité de départ de feu à 30 minutes, six dernières heures</div>
              <Courbe points={historique} cle="p30" seuil={selection.seuils?.p30}
                titre="Probabilité de départ de feu à 30 minutes" />
              {historique.length >= 2 && (
                <div className="lg petit legende-courbe">
                  <span>{heure(debutCourbe * 1000)}</span>
                  <span>Trait tireté : seuil d’alerte{selection.seuils?.p30 !== undefined
                    ? `, ${texteProbabilite(selection.seuils.p30)}` : ''}.</span>
                  <span>{heure(finCourbe * 1000)}</span>
                </div>
              )}
            </div>
            <details>
              <summary className="h3">Détails de calcul</summary>
              <dl className="dl details-calcul">
                <dt>Score interne R(t)</dt>
                <dd className="mono">{selection.risque?.toFixed(2)} (A {selection.score_anomalie?.toFixed(2)} ·
                  C {selection.risque_classe?.toFixed(2)} · T {selection.derive?.toFixed(2)})</dd>
                <dt>Poids de la fusion</dt>
                <dd className="mono">{(selection.poids_fusion || []).map((w) => w.toFixed(2)).join(' / ') || '—'}</dd>
                <dt>Incertitude</dt>
                <dd className="mono">{selection.incertitude ?? '—'}</dd>
                <dt>Seuils d’alerte</dt>
                <dd className="mono">{selection.seuils ? ['p5', 'p15', 'p30'].map((h) => (selection.seuils[h] !== undefined
                  ? `${h.slice(1)} min : ${texteProbabilite(selection.seuils[h])}` : null))
                  .filter(Boolean).join(' · ') : '—'}</dd>
                <dt>Modèle</dt>
                <dd className="mono">{selection.version || '—'}</dd>
              </dl>
            </details>
            <p className="pied">
              Le score R(t) est un indicateur interne. Seules les probabilités à 5, 15 et 30 minutes
              sont calibrées ; elles proviennent d’essais sur jumeau numérique et restent à confirmer
              sur une installation réelle. Les seuils sont bas : ils signalent une probabilité
              inhabituelle, non une certitude.
            </p>
          </section>
          <aside className="st">
            <PanneauEtiquetage equipement={selection} classes={etat.classes} />
          </aside>
        </div>
      )}
    </div>
  );
}
