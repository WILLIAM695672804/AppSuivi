import React, { useEffect, useState } from 'react';

import { useDonnees } from '../services/donnees.jsx';
import { peut } from '../services/session.js';
import { Button } from '../systeme.js';
import Panneau from './Panneau.jsx';

const PERIODE_MS = 60000;

/**
 * Questions de l'IA à l'équipe (I-05).
 *
 * Quelques questions par semaine, sur les chauffes où l'IA a hésité. Une
 * réponse en un geste ; elle devient un retour du terrain signé, que le
 * prochain entraînement exploite.
 */
export default function QuestionsIA() {
  const D = useDonnees();
  const [etat, setEtat] = useState(null);
  const [message, setMessage] = useState(null);
  const autorise = peut(D.session, 'repondre_questions');

  useEffect(() => {
    if (!autorise || !D.questions) return undefined;
    let vivant = true;
    const lire = () => D.questions()
      .then((resultat) => { if (vivant) setEtat(resultat); })
      .catch(() => {});
    lire();
    const minuteur = setInterval(lire, PERIODE_MS);
    return () => { vivant = false; clearInterval(minuteur); };
  }, [autorise]);

  if (!autorise || !etat || (etat.ouvertes.length === 0 && !message)) return null;

  const repondre = async (question, reponse) => {
    try {
      await D.repondreQuestion(question.id, reponse);
      setEtat({ ...etat, ouvertes: etat.ouvertes.filter((q) => q.id !== question.id) });
      setMessage('Merci : votre réponse servira au prochain entraînement.');
    } catch (souci) {
      setMessage(souci.message || String(souci));
    }
  };

  return (
    <Panneau titre="L’IA a une question"
      complement={`${etat.posees_cette_semaine} sur ${etat.budget} cette semaine`}>
      {etat.ouvertes.map((question) => (
        <div className="question-ia" key={question.id}>
          <p>{question.texte}</p>
          <div className="cellule-actions">
            <Button size="sm" variant="secondary"
              onClick={() => repondre(question, 'normal')}>C’était normal</Button>
            <Button size="sm" variant="secondary"
              onClick={() => repondre(question, 'anomalie')}>Vrai défaut</Button>
            <Button size="sm" variant="quiet"
              onClick={() => repondre(question, 'inconnu')}>Je ne sais pas</Button>
          </div>
        </div>
      ))}
      {message && <p className="note" role="status">{message}</p>}
    </Panneau>
  );
}
