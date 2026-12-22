import React, { useEffect, useState } from 'react';

import Panneau from '../../composants/Panneau.jsx';
import { useDonnees } from '../../services/donnees.jsx';
import { peut } from '../../services/session.js';
import { Button, DataTable, EmptyState } from '../../systeme.js';

const REPONSES = { normal: 'C’était normal', anomalie: 'Vrai défaut', inconnu: 'Je ne sais pas' };
const STATUTS = { ouverte: 'Ouverte', repondue: 'Répondue', remplacee: 'Remplacée', expiree: 'Expirée' };
const EFFETS = {
  normal: 'Période confirmée comme normale dans l’apprentissage.',
  anomalie: 'Période retirée de l’apprentissage : c’était un défaut.',
  inconnu: 'Aucun effet sur l’apprentissage.',
};

/**
 * 29C — Registre des questions de l'IA : ouvertes, répondues, remplacées, et
 * l'effet de chaque réponse sur l'apprentissage. Direction et administrateur
 * lisent sans répondre.
 */
export default function QuestionsIA() {
  const D = useDonnees();
  const [etat, setEtat] = useState(null);
  const [message, setMessage] = useState(null);
  const repondre = peut(D.session, 'repondre_questions');

  const lire = () => D.questions().then(setEtat).catch((e) => setMessage(e.message));
  useEffect(() => { lire(); }, []);

  if (!etat) return <p className="note">Chargement…</p>;

  const envoyer = async (question, reponse) => {
    try {
      await D.repondreQuestion(question.id, reponse);
      setMessage('Réponse enregistrée : elle servira au prochain entraînement.');
      lire();
    } catch (souci) {
      setMessage(souci.message);
    }
  };

  return (
    <div className="onglet-contenu">
      <div className="titre">
        <h2 className="titre-section">Questions de l’IA</h2>
        <span className="sous">{etat.posees_cette_semaine} sur {etat.budget} cette semaine</span>
      </div>
      {message && <p className="note" role="status">{message}</p>}
      <Panneau titre="Questions ouvertes" complement={`${etat.ouvertes.length}`}>
        {etat.ouvertes.length === 0 ? (
          <EmptyState title="Aucune question ouverte" tone="neutral">
            L’IA pose une question quand une chauffe retombe sans alerte et qu’elle hésite.
          </EmptyState>
        ) : etat.ouvertes.map((q) => (
          <section key={q.id} className="question">
            <div className="lg"><span className="etat">Question de l’IA</span>
              <span className="mono petit">{q.id}</span></div>
            <p className="raison">{q.texte}</p>
            {repondre ? (
              <div className="lg">
                {Object.entries(REPONSES).map(([cle, libelle]) => (
                  <Button key={cle} variant={cle === 'inconnu' ? 'quiet' : 'secondary'}
                    onClick={() => envoyer(q, cle)}>{libelle}</Button>
                ))}
              </div>
            ) : <p className="petit">Lecture seule pour votre rôle.</p>}
          </section>
        ))}
        <p className="pied">
          « C’était normal » confirme cette période dans l’apprentissage ; « Vrai défaut » l’en
          retire ; « Je ne sais pas » ne change rien.
        </p>
      </Panneau>
      <Panneau titre="Questions précédentes">
        <DataTable rowKey="id" rows={(etat.recentes || []).filter((q) => q.statut !== 'ouverte')}
          empty={<p className="note">Aucune question précédente.</p>}
          columns={[
            { key: 'id', label: 'Question', width: 100 },
            { key: 'equipement', label: 'Équipement', render: (q) => D.parId[q.equipement]?.nom
              || q.equipement },
            { key: 'statut', label: 'État', width: 110, render: (q) => STATUTS[q.statut] || q.statut },
            { key: 'reponse', label: 'Réponse', width: 150, render: (q) => REPONSES[q.reponse] || '—' },
            { key: 'effet', label: 'Effet sur l’apprentissage',
              render: (q) => EFFETS[q.reponse] || '—' },
            { key: 'repondu_le', label: 'Le', width: 110, render: (q) => (q.repondu_le
              ? new Date(q.repondu_le * 1000).toLocaleDateString('fr-FR') : '—') },
          ]} />
        <p className="pied">
          L’IA ne pose que quelques questions par semaine, sur les cas où elle hésite le plus,
          en commençant par les équipements les plus critiques.
        </p>
      </Panneau>
    </div>
  );
}
