import React, { useState } from 'react';

import { useDonnees } from '../services/donnees.jsx';
import { Button, Field, Textarea } from '../systeme.js';
import Panneau from './Panneau.jsx';

/**
 * Assistant de diagnostic (I-07) : répond à partir des seuls documents du site
 * (fiches, comptes rendus, bons, signatures de défaillance) et cite ses sources.
 */
export default function PanneauAssistant({ equipement = null, surReponse }) {
  const D = useDonnees();
  const [question, setQuestion] = useState('');
  const [reponse, setReponse] = useState(null);
  const [attente, setAttente] = useState(false);
  const [erreur, setErreur] = useState(null);

  if (!D.assistant) return null;

  const demander = async () => {
    setAttente(true);
    setErreur(null);
    try {
      const obtenue = await D.assistant(question.trim(), equipement?.id ?? null);
      setReponse(obtenue);
      surReponse?.(question.trim(), obtenue);
    } catch (souci) {
      setErreur(souci.message || String(souci));
    } finally {
      setAttente(false);
    }
  };

  return (
    <Panneau titre="Interroger les documents"
      complement={equipement ? `${equipement.nom} · documents du site, sources citées`
        : 'tout le site · documents du site, sources citées'}>
      <Field label="Votre question"
        hint="Par exemple : qu’a-t-on fait la dernière fois que cet équipement a chauffé ?">
        <Textarea rows={2} value={question} onChange={(e) => setQuestion(e.target.value)} />
      </Field>
      <Button variant="secondary" size="sm" disabled={question.trim().length < 3 || attente}
        onClick={demander}>
        {attente ? 'Recherche…' : 'Demander'}
      </Button>
      {erreur && <p className="note" role="alert">{erreur}</p>}
      {reponse && (
        <div className="reponse-assistant" role="status">
          <p>{reponse.reponse}</p>
          {reponse.sources.length > 0 && (
            <>
              <h3>Sources</h3>
              <ul className="facteurs">
                {reponse.sources.map((s) => (
                  <li key={s.id}><strong>{s.titre}</strong> — {s.extrait}</li>
                ))}
              </ul>
            </>
          )}
          <p className="note">
            {reponse.mode === 'generatif'
              ? 'Réponse rédigée par une IA générative à partir de ces sources : à vérifier.'
              : 'Extraits des documents du site, sans IA générative.'}
          </p>
        </div>
      )}
    </Panneau>
  );
}
