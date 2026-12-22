import React, { useEffect, useState } from 'react';

import Panneau from '../../composants/Panneau.jsx';
import RapportMarkdown from '../../composants/RapportMarkdown.jsx';
import { useDonnees } from '../../services/donnees.jsx';
import { DataTable, EmptyState } from '../../systeme.js';

/**
 * Moteur prédictif SFPP : versions, version en service, GMAO reliée et
 * rapport du protocole de validation (sensibilité, précision, PR-AUC, Brier,
 * délai d'anticipation, fausses alertes, comparaison aux modèles de référence).
 */
export default function MoteurSFPP() {
  const D = useDonnees();
  const [etat, setEtat] = useState(null);
  const [erreur, setErreur] = useState(null);

  useEffect(() => {
    D.sfppModele?.().then(setEtat).catch((souci) => setErreur(souci.message || String(souci)));
  }, []);

  if (erreur) return <p className="note" role="alert">{erreur}</p>;
  if (!etat) return <p className="note">Chargement…</p>;

  return (
    <>
      <Panneau titre="Versions du moteur prédictif"
        complement={`en service : ${etat.en_service || 'aucune'} · GMAO : ${etat.gmao}`}>
        {etat.versions.length === 0 ? (
          <EmptyState title="Aucune version entraînée" tone="neutral">
            Lancer le protocole : « ./venv/bin/python lancer_sfpp.py --en-service ».
          </EmptyState>
        ) : (
          <DataTable
            rowKey="version"
            rows={[...etat.versions].reverse()}
            columns={[
              { key: 'version', label: 'Version', width: 90 },
              { key: 'le', label: 'Entraînée le', width: 200,
                render: (v) => new Date(v.le).toLocaleString('fr-FR') },
              { key: 'en_service', label: 'En service', width: 100,
                render: (v) => (v.en_service ? 'oui' : '') },
              { key: 'resume', label: 'Événements anticipés (test)', render: (v) => Object.entries(
                v.rapport?.resume || {},
              ).map(([e, r]) => `${e} : ${Math.round((r.sensibilite_evenements || 0) * 100)} %`)
                .join(' · ') || '—' },
            ]}
          />
        )}
      </Panneau>
      {etat.rapport && (
        <Panneau titre="Rapport du protocole de validation">
          <RapportMarkdown texte={etat.rapport} />
        </Panneau>
      )}
    </>
  );
}
