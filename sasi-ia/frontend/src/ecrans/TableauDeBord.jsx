import React, { useEffect, useState } from 'react';

import Panneau from '../composants/Panneau.jsx';
import QuestionsIA from '../composants/QuestionsIA.jsx';
import { useDonnees, useTemperatures } from '../services/donnees.jsx';
import { degres, depuis } from '../services/format.js';
import {
  AlertCard, Button, EmptyState, LevelBadge, NIVEAUX, StatCard, StatusBanner, LEVEL_LABEL,
} from '../systeme.js';

const RANG = Object.fromEntries(NIVEAUX.map((n, i) => [n, i]));

/** Essai du banc ou présentation Blender en cours : personne ne confond avec le réel. */
function BandeauEssai({ aller }) {
  const D = useDonnees();
  const [mode, setMode] = useState(null);
  useEffect(() => {
    if (D.mode !== 'serveur' || !D.modeEssai) return undefined;
    let vivant = true;
    const lire = () => D.modeEssai().then((m) => vivant && setMode(m)).catch(() => {});
    lire();
    const minuteur = setInterval(lire, 10000);
    return () => { vivant = false; clearInterval(minuteur); };
  }, [D]);
  if (!mode?.en_direct) return null;
  const blender = mode.mode === 'blender';
  return (
    <StatusBanner kind="demonstration"
      title={blender ? 'Présentation : mesures du jumeau Blender' : 'Banc d’essai : scénario en cours'}
      actionLabel={blender ? undefined : 'Suivre l’essai'}
      onAction={blender ? undefined : () => aller('banc')}>
      {mode.scenario ? `« ${mode.scenario} ». ` : ''}Les mesures affichées sont simulées ;
      {' '}SMS et WhatsApp sont retenus.
    </StatusBanner>
  );
}

function pluriel(n, un, plusieurs) { return n === 1 ? un : plusieurs; }

export default function TableauDeBord({ aller }) {
  const D = useDonnees();
  const temperatures = useTemperatures();
  const compte = Object.fromEntries(
    NIVEAUX.map((n) => [n, D.equipements.filter((e) => e.niveau === n).length]));
  const normaux = D.equipements.filter((e) => e.niveau === 'normal').length;
  const plusHaut = NIVEAUX.find((n) => compte[n] > 0);
  const alertes = [...D.alertes].sort((a, b) => (RANG[a.niveau] ?? 9) - (RANG[b.niveau] ?? 9));
  const premiere = alertes[0];
  const muette = D.alerteTechnique?.camera;
  const cameras = new Set(D.equipements.map((e) => e.camera).filter(Boolean));
  const urgence = plusHaut === 'urgence';
  const nomPremiere = premiere ? D.parId[premiere.equipement]?.nom : null;

  return (
    <div className="ecran">
      <BandeauEssai aller={aller} />

      <section className={`hero${urgence ? ' urgence' : ''}`}>
        <LevelBadge level={plusHaut || 'normal'} size="lg" tone={urgence ? 'solid' : 'soft'} />
        <div className="hero-texte">
          <h1>{urgence ? 'Une urgence en cours' : plusHaut ? 'Des alertes en cours' : 'Tout va bien'}</h1>
          <p>
            {urgence && nomPremiere ? `${nomPremiere}, zone ${D.parId[premiere.equipement]?.zone}. ` : ''}
            {normaux} équipements sur {D.equipements.length} sont normaux
            {' · '}{D.alertes.length} {pluriel(D.alertes.length, 'alerte en cours', 'alertes en cours')}
          </p>
        </div>
        {premiere && (
          <Button variant="secondary" size="lg" onClick={() => aller('alerte', premiere.id)}>
            Voir l’alerte {premiere.id}
          </Button>
        )}
      </section>

      {D.alerteTechnique && (
        <StatusBanner kind="technique" title="Caméra muette" actionLabel="Voir la caméra"
          onAction={() => aller('images')}>
          {D.alerteTechnique.raison}
        </StatusBanner>
      )}

      {D.inondation && (
        <StatusBanner kind="technique" title="Inondation d’alertes en cours">
          Plus de 10 alertes en 10 minutes : les SMS individuels sont regroupés, sauf urgence.
          Traitez d’abord les urgences, puis les alertes par zone.
        </StatusBanner>
      )}

      <div className="g4">
        {NIVEAUX.map((niveau) => (
          <StatCard key={niveau} size="lg" level={niveau} plain={compte[niveau] === 0}
            label={LEVEL_LABEL[niveau]} value={String(compte[niveau])}
            caption={compte[niveau] === 0 ? 'aucun équipement'
              : pluriel(compte[niveau], 'équipement concerné', 'équipements concernés')} />
        ))}
      </div>

      <div className="large x">
        <Panneau titre="Plan du site"
          complement={`${Object.keys(D.zones).length} zones, ${D.equipements.length} équipements, ${cameras.size} caméras`}>
          <div className="zones">
            {Object.entries(D.zones).map(([numero, nom]) => {
              const liste = D.equipements.filter((e) => String(e.zone) === String(numero));
              const aveugle = Boolean(muette) && liste.some((e) => e.camera === muette);
              const pire = aveugle ? 'technique'
                : liste.some((e) => e.niveau === 'urgence') ? 'urgence'
                  : liste.some((e) => e.niveau === 'inspection') ? 'inspection' : '';
              return (
                <div className={`zone ${pire}`.trim()} key={numero}>
                  <h3>Zone {numero} — {nom}</h3>
                  {liste.map((e) => (
                    <button type="button" key={e.id} className="eq" title={e.id}
                      onClick={() => aller('equipement', e.id)}>
                      {!aveugle && <LevelBadge level={e.niveau} size="sm" iconOnly />}
                      <span className="n">{e.nom}</span>
                      <span className="t">{aveugle ? 'non surveillé' : degres(temperatures[e.id]?.t)}</span>
                    </button>
                  ))}
                </div>
              );
            })}
          </div>
        </Panneau>

        <div className="st">
          <Panneau titre="Alertes en cours" complement="par gravité">
            {alertes.length === 0 ? (
              <EmptyState title="Aucune alerte en cours" tone="ok">
                Tous les équipements sont dans leur comportement habituel.
              </EmptyState>
            ) : (
              <div className="st8">
                {alertes.map((a) => (
                  <AlertCard
                    key={a.id}
                    level={a.niveau}
                    state={a.etat}
                    equipment={`${a.equipement} · ${D.parId[a.equipement]?.nom ?? ''}`}
                    zone={`Zone ${D.parId[a.equipement]?.zone ?? '—'}`}
                    since={depuis(a.debut, D.maintenant)}
                    reason={a.raison}
                    measured={a.tMesuree}
                    expected={a.tAttendue}
                    assignee={a.assignee}
                    overdue={a.relance}
                    density="compact"
                    onOpen={() => aller('alerte', a.id)}
                  />
                ))}
              </div>
            )}
          </Panneau>
          <QuestionsIA />
        </div>
      </div>
    </div>
  );
}
