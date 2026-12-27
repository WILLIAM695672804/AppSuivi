import React, { useEffect, useMemo, useState } from 'react';

import EnAttente from '../composants/EnAttente.jsx';
import Panneau from '../composants/Panneau.jsx';
import { useDonnees } from '../services/donnees.jsx';
import {
  Button, Chip, DataTable, EmptyState, LevelBadge, Select, StatusBanner, TemperatureChart,
} from '../systeme.js';

const PERIODES = [[24, '24 h'], [168, '7 jours'], [720, '30 jours'], [0, 'tout']];
const MOTEURS = { temperature: 'IA de température', risque: 'Moteur de risque' };

function quand(secondes) {
  return new Date(secondes * 1000).toLocaleString('fr-FR', { dateStyle: 'short',
    timeStyle: 'medium' });
}

/** « eq:Z2-CHE-01@1767609170000 » : la décision la plus proche de cet instant. */
export function lireCible(cible) {
  // l'instant peut porter des décimales (millisecondes d'un horodatage flottant)
  const resultat = /^eq:([^@]+)@(\d+(?:\.\d+)?)$/.exec(cible || '');
  return resultat ? { equipement: resultat[1], instant: Number(resultat[2]) / 1000 } : null;
}

/**
 * Boîte noire : chaque décision de l'IA, enregistrée au moment où elle est prise.
 *
 * D'abord le récit, phrase par phrase, avec les nombres du calcul ; puis, sur
 * demande, le calcul complet. Chaque trace porte une empreinte, recopiée dans le
 * journal d'audit : une trace modifiée après coup est signalée.
 */
export default function BoiteNoire({ id, aller }) {
  const D = useDonnees();
  const depuisAlerte = lireCible(id);
  const [equipement, setEquipement] = useState(depuisAlerte?.equipement || '');
  const [heures, setHeures] = useState(depuisAlerte ? 0 : 168);
  const [liste, setListe] = useState(null);
  const [choisie, setChoisie] = useState(depuisAlerte ? null : id);
  const [trace, setTrace] = useState(null);
  const [calcul, setCalcul] = useState(false);
  const [erreur, setErreur] = useState(null);

  useEffect(() => {
    let vivant = true;
    setListe(null);
    D.boiteNoire({ equipement, heures, nombre: 200 }).then((resultat) => {
      if (!vivant) return;
      setListe(resultat);
      if (depuisAlerte && resultat.length) {
        const proche = [...resultat].sort((a, b) => Math.abs(a.secondes - depuisAlerte.instant)
          - Math.abs(b.secondes - depuisAlerte.instant))[0];
        setChoisie(proche.id);
      } else if (!choisie && resultat.length) {
        setChoisie(resultat[0].id);
      }
    }).catch((souci) => { if (vivant) setErreur(souci.message); });
    return () => { vivant = false; };
  }, [equipement, heures]);

  useEffect(() => {
    if (!choisie) { setTrace(null); return undefined; }
    let vivant = true;
    setTrace(null);
    setCalcul(false);
    D.trace(choisie).then((t) => { if (vivant) setTrace(t); })
      .catch((souci) => { if (vivant) setErreur(souci.message); });
    return () => { vivant = false; };
  }, [choisie]);

  const courbe = useMemo(() => {
    if (!trace?.points?.length) return null;
    return {
      mesure: trace.points.map((p) => ({ t: p.secondes * 1000, v: p.t_mesuree })),
      attendu: trace.points.map((p) => ({ t: p.secondes * 1000, v: p.t_attendue })),
    };
  }, [trace]);

  if (D.mode !== 'serveur') {
    return (
      <div className="ecran">
        <h1>Boîte noire</h1>
        <EmptyState title="Serveur nécessaire" tone="neutral">
          Les décisions de l’IA sont enregistrées par les services du serveur.
        </EmptyState>
      </div>
    );
  }

  return (
    <div className="ecran">
      <div className="titre">
        <h1>Boîte noire</h1>
        <span className="sous">chaque décision de l’IA, et pourquoi</span>
      </div>
      {erreur && <StatusBanner kind="technique" title="Lecture impossible">{erreur}</StatusBanner>}

      <section className="panneau"><div className="lg filtres-boite">
        <span className="petit">Équipement</span>
        <Select value={equipement} onChange={(e) => { setEquipement(e.target.value); setChoisie(null); }}>
          <option value="">Tous</option>
          {D.equipements.map((e) => <option key={e.id} value={e.id}>{e.nom}</option>)}
        </Select>
        <span className="petit filtre-suivant">Période</span>
        {PERIODES.map(([valeur, libelle]) => (
          <Chip key={valeur} label={libelle} selected={heures === valeur}
            onClick={() => { setHeures(valeur); setChoisie(null); }} />
        ))}
      </div></section>

      <div className="deux-colonnes deux-colonnes-boite">
        <Panneau titre="Décisions" complement={liste ? `${liste.length}` : ''}>
          {!liste ? <EnAttente hauteur={200} /> : liste.length === 0 ? (
            <EmptyState title="Aucune décision sur la période" tone="neutral">
              Une décision est enregistrée à chaque changement de niveau d’un équipement.
            </EmptyState>
          ) : (
            <DataTable rowKey="id" rows={liste} selectedKey={choisie}
              onRowOpen={(l) => setChoisie(l.id)} columns={[
                { key: 'secondes', label: 'Quand', width: 110, render: (l) => {
                  const [jour, ...h] = quand(l.secondes).split(' ');
                  return <div className="deux"><b className="sans-coupure">{h.join(' ')}</b><span>{jour}</span></div>;
                } },
                { key: 'nom', label: 'Équipement', render: (l) => (
                  <div className="deux"><b>{l.nom}</b><span>{l.equipement}</span></div>
                ) },
                { key: 'niveau', label: 'Niveau', width: 150,
                  render: (l) => <LevelBadge level={l.niveau} size="sm" /> },
              ]} />
          )}
        </Panneau>

        <div>
          {!choisie ? null : !trace ? <EnAttente hauteur={300} libelle="Lecture de la décision…" /> : (
            <>
              <Panneau titre={`${trace.nom} · ${trace.niveau_precedent} → ${trace.niveau}`}
                complement={`${MOTEURS[trace.moteur] || trace.moteur} · ${quand(trace.secondes)}`}
                actions={<Button variant="quiet" size="sm"
                  onClick={() => aller('equipement', trace.equipement)}>Fiche équipement</Button>}>
                {trace.integre === false && (
                  <StatusBanner kind="technique" title="Trace modifiée">
                    Son contenu ne correspond plus à son empreinte : elle a été changée après
                    avoir été écrite.
                  </StatusBanner>
                )}
                {trace.scelle && !trace.scelle.conforme && (
                  <StatusBanner kind="technique" title="Scellé non conforme">
                    L’empreinte inscrite au journal d’audit (entrée {trace.scelle.n}) diffère.
                  </StatusBanner>
                )}
                <ol className="recit">
                  {trace.recit.map((phrase, i) => <li key={i}>{phrase}</li>)}
                </ol>
                <p className="note">
                  {trace.integre ? 'Trace intacte' : 'Trace altérée'}
                  {trace.scelle ? ` · scellée au journal d’audit (entrée ${trace.scelle.n})`
                    : ' · scellé non retrouvé (serveur de messages absent lors de la décision)'}
                  {' · '}empreinte <code>{trace.empreinte?.slice(0, 16)}…</code>
                </p>
              </Panneau>

              {courbe && (
                <Panneau titre="Les minutes qui ont précédé"
                  complement="mesurée en trait plein, attendue en pointillé">
                  <TemperatureChart height={220}
                    series={[{ id: trace.equipement, label: trace.nom, points: courbe.mesure }]}
                    expected={{ points: courbe.attendu }}
                    emptyMessage="Aucune mesure avant la décision." />
                </Panneau>
              )}

              <Panneau titre="Le calcul complet"
                actions={<Button variant="secondary" size="sm" onClick={() => setCalcul(!calcul)}>
                  {calcul ? 'Masquer' : 'Afficher'}</Button>}>
                {!calcul ? (
                  <p className="note">
                    Toutes les valeurs utilisées : entrées du modèle, influence de chacune,
                    signaux, seuils, prévision, causes comparées.
                  </p>
                ) : trace.calcul.map((section) => (
                  <section key={section.titre} className="section-calcul">
                    <h3>{section.titre}</h3>
                    <dl className="proprietes proprietes-calcul">
                      {section.lignes.map(([libelle, valeur, unite], i) => (
                        <React.Fragment key={`${libelle}-${i}`}>
                          <dt>{libelle}</dt>
                          <dd>{typeof valeur === 'number'
                            ? valeur.toLocaleString('fr-FR', { maximumFractionDigits: 4 })
                            : String(valeur ?? '—')}{unite ? ` ${unite}` : ''}</dd>
                        </React.Fragment>
                      ))}
                    </dl>
                  </section>
                ))}
              </Panneau>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
