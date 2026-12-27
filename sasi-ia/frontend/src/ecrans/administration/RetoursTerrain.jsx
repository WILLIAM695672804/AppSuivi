import React, { useEffect, useState } from 'react';

import Panneau from '../../composants/Panneau.jsx';
import { useDonnees } from '../../services/donnees.jsx';
import { date, heure } from '../../services/format.js';
import { DataTable, EmptyState, StatCard } from '../../systeme.js';

export const NATURES = {
  fausse_alerte: 'Fausse alerte',
  manque: 'Échauffement manqué',
  confirme: 'Alerte confirmée',
  derive: 'Dérive du modèle',
  normal: 'Réponse à une question',
  incertain: 'Réponse à une question',
};

const ETAPES = [
  ['Une alerte est clôturée', 'Justifiée ou non, avec la cause constatée.'],
  ['Le retour est signé', 'Auteur, heure, motif, période concernée.'],
  ['L’apprentissage l’intègre', 'Fausse alerte : réapprise comme normale. Défaut manqué : retiré du normal.'],
  ['Une version est proposée', 'Sa mise en service reste une décision humaine.'],
];

/** Retours du terrain : la mémoire du site, qui rend l'IA plus juste à chaque entraînement. */
export default function RetoursTerrain() {
  const D = useDonnees();
  const [resume, setResume] = useState(null);
  const [erreur, setErreur] = useState(null);

  useEffect(() => {
    D.retours?.().then(setResume).catch((souci) => setErreur(souci.message || String(souci)));
  }, []);

  if (erreur) return <p className="note">Retours indisponibles : {erreur}</p>;
  if (!resume) return <p className="note">Chargement…</p>;

  const derniers = resume.derniers || [];

  return (
    <div className="st8 colonne-adm">
      <Panneau titre="Chaque réponse des équipes rend l’IA plus juste">
        <div className="compteurs">
          {ETAPES.map(([titre, texte], i) => (
            <div key={titre} className="st8">
              <b className="mono">{i + 1}</b><b>{titre}</b><p className="note">{texte}</p>
            </div>
          ))}
        </div>
      </Panneau>
      <div className="compteurs">
        <StatCard size="lg" label="Fausses alertes signalées" value={String(resume.fausses_alertes ?? 0)} />
        <StatCard size="lg" label="Échauffements manqués" value={String(resume.manques ?? 0)} />
        <StatCard size="lg" label="Alertes confirmées" value={String(resume.confirmes ?? 0)} />
        <StatCard size="lg" label="En attente d’entraînement" value={String(resume.en_attente ?? 0)}
          caption={`sur ${resume.total ?? 0} retours`} />
      </div>
      <Panneau titre="Registre des retours" complement="les dix plus récents">
        {derniers.length === 0 ? (
          <EmptyState title="Aucun retour pour l’instant" tone="neutral">
            Les retours naissent à la clôture des alertes, des réponses aux questions de l’IA et
            des échauffements manqués déclarés depuis la fiche d’un équipement.
          </EmptyState>
        ) : (
          <div className="defile">
            <DataTable rowKey="id" rows={derniers}
              columns={[
                { key: 'enregistre_le', label: 'Quand', width: 150, render: (r) => {
                  const t = Date.parse(r.enregistre_le);
                  return Number.isNaN(t) ? '—' : <span className="sans-coupure">{date(t)} {heure(t)}</span>;
                } },
                { key: 'genre', label: 'Nature', width: 200, render: (r) => NATURES[r.genre] || r.genre },
                { key: 'equipement', label: 'Équipement', width: 220,
                  render: (r) => D.parId[r.equipement]?.nom || r.equipement },
                { key: 'motif', label: 'Motif', render: (r) => r.motif || r.cause || '—' },
                { key: 'par', label: 'Par', width: 120, render: (r) => r.par || '—' },
                { key: 'pris_en_compte_le', label: 'Apprentissage', width: 200,
                  render: (r) => (r.pris_en_compte_le
                    ? <span className="etat">Appris</span>
                    : <span className="etat tech">Au prochain entraînement</span>) },
              ]} />
          </div>
        )}
      </Panneau>
    </div>
  );
}
