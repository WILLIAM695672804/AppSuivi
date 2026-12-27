import React, { useEffect, useState } from 'react';

import { useDonnees } from '../services/donnees.jsx';
import { peut } from '../services/session.js';
import { Button } from '../systeme.js';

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
    <>
      {etat.ouvertes.map((question) => (
        <section className="question" key={question.id} aria-label="Question de l’IA">
          <div className="lg">
            <span className="etat">Question de l’IA</span>
            <span className="petit">{etat.posees_cette_semaine} sur {etat.budget} cette semaine</span>
          </div>
          <p className="question-texte">{question.texte}</p>
          <div className="lg">
            <Button size="sm" variant="secondary"
              onClick={() => repondre(question, 'normal')}>C’était normal</Button>
            <Button size="sm" variant="secondary"
              onClick={() => repondre(question, 'anomalie')}>Vrai défaut</Button>
            <Button size="sm" variant="quiet"
              onClick={() => repondre(question, 'inconnu')}>Je ne sais pas</Button>
          </div>
        </section>
      ))}
      {message && <p className="note" role="status">{message}</p>}
    </>
  );
}
