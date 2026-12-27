import React, { useEffect, useState } from 'react';

import Panneau from '../../composants/Panneau.jsx';
import { useDonnees } from '../../services/donnees.jsx';
import { date, heure } from '../../services/format.js';
import { Chip, DataTable, EmptyState } from '../../systeme.js';

const NATURES = {
  camera_muette: 'Caméra muette',
  camera_figee: 'Caméra figée',
  derive_modele: 'Dérive du modèle',
  mesure_ecartee: 'Mesure écartée',
};

/** Instant d'une alerte technique, quelle que soit sa provenance. */
export function instantTechnique(a) {
  if (a.secondes) return a.secondes * 1000;
  if (a.horodatage) return Date.parse(a.horodatage);
  return a.debut || null;
}

/**
 * Alertes techniques (circuit séparé des alertes incendie) : caméras muettes
 * ou figées, mesures écartées et dérives lentes du modèle (I-04). Une dérive
 * appelle une vérification sur place avant tout réentraînement.
 */
export default function AlertesTechniques() {
  const D = useDonnees();
  const [liste, setListe] = useState(null);
  const [nature, setNature] = useState(null);

  useEffect(() => {
    D.alertesTechniques?.().then((l) => setListe(l || [])).catch(() => setListe([]));
  }, [D.alerteTechnique]);

  if (liste === null) return <p className="note">Chargement…</p>;
  const derives = liste.filter((a) => a.type === 'derive_modele').length;

  const affichees = liste.filter((a) => !nature || a.type === nature);
  return (
    <div className="st">
    <div className="avert">
      <b>Ce ne sont jamais des alertes incendie.</b> Elles signalent que la surveillance
      elle-même demande une vérification.
    </div>
    <Panneau titre="Alertes techniques"
      complement={`${liste.length} récentes, dont ${derives} `
        + `dérive${derives > 1 ? 's' : ''} du modèle`}>
      <div className="lg" role="group" aria-label="Nature de l’alerte technique">
        <Chip label="Toutes" selected={!nature} onClick={() => setNature(null)} />
        {Object.entries(NATURES).map(([clef, libelle]) => (
          <Chip key={clef} label={libelle} selected={nature === clef} onClick={() => setNature(clef)} />
        ))}
      </div>
      {affichees.length === 0 ? (
        <EmptyState title="Aucune alerte technique" tone="neutral">
          Caméras et modèles fonctionnent normalement.
        </EmptyState>
      ) : (
        <DataTable
          rowKey="rang"
          rows={affichees.map((a, rang) => ({ ...a, rang }))}
          columns={[
            { key: 'instant', label: 'Quand', width: 140, render: (a) => {
              const t = instantTechnique(a);
              return t ? `${date(t)} ${heure(t)}` : '—';
            } },
            { key: 'type', label: 'Nature', width: 140,
              render: (a) => NATURES[a.type] || a.type || 'Technique' },
            { key: 'source', label: 'Source', width: 160, render: (a) => (a.equipement
              ? D.parId[a.equipement]?.nom || a.equipement : a.camera || '—') },
            { key: 'message', label: 'Constat', render: (a) => a.message || a.raison || '—' },
          ]}
        />
      )}
      <p className="pied">
        Une dérive du modèle signale un écart lent entre mesure et prédiction
        (encrassement, capteur déréglé, changement de régime) : à vérifier sur place
        avant tout réentraînement.
      </p>
    </Panneau>
    </div>
  );
}
