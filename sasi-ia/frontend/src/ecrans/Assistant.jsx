import React, { useState } from 'react';

import Panneau from '../composants/Panneau.jsx';
import { useDonnees } from '../services/donnees.jsx';
import { heure } from '../services/format.js';
import {
  Button, Chip, EmptyState, Field, Select, TextInput,
} from '../systeme.js';

/** Écran et identifiant visés par une source « bon:BI-0001 », « alerte:A-0003 »… */
function destination(source) {
  const [nature, cible] = String(source.id || '').split(':');
  if (nature === 'bon') return ['interventions'];
  if (nature === 'alerte' && cible) return ['alerte', cible];
  if (nature === 'equipement' && cible) return ['equipement', cible];
  return null;
}

/**
 * Assistant de diagnostic à l'échelle du site (I-07).
 *
 * Même moteur que dans la fiche équipement, mais sans équipement imposé :
 * « quelles chaudières ont eu un défaut de brûleur ce mois-ci ? ». Choisir un
 * équipement fait seulement remonter ses documents en tête. Les questions de
 * la séance restent affichées ; rien n'est conservé côté navigateur.
 */
export default function Assistant({ aller }) {
  const D = useDonnees();
  const [cible, setCible] = useState('');
  const [question, setQuestion] = useState('');
  const [seance, setSeance] = useState([]);
  const [attente, setAttente] = useState(false);
  const [erreur, setErreur] = useState(null);
  const equipement = cible ? D.parId[cible] : null;
  const derniere = seance[0];

  const demander = async () => {
    const texte = question.trim();
    setAttente(true);
    setErreur(null);
    try {
      const reponse = await D.assistant(texte, equipement?.id ?? null);
      setSeance((avant) => [{ instant: Date.now(), question: texte,
        cible: equipement?.nom || 'tout le site', reponse }, ...avant].slice(0, 10));
    } catch (souci) {
      setErreur(souci.message || String(souci));
    } finally {
      setAttente(false);
    }
  };

  return (
    <div className="ecran">
      <div className="titre">
        <h1>Assistant de diagnostic</h1>
        <div className="fin">
          <Chip label="Recherche documentaire" selected />
          <button type="button" className="lien" onClick={() => aller?.('discussion')}>
            Discussion avec l’IA
          </button>
        </div>
      </div>

      <form className="panneau grand st" onSubmit={(e) => { e.preventDefault(); if (question.trim().length >= 3) demander(); }}>
        <div className="assistant-champs">
          <Field label="Votre question">
            <TextInput value={question} onChange={(e) => setQuestion(e.target.value)}
              placeholder="Qu’a-t-on fait la dernière fois que cet équipement a chauffé ?" />
          </Field>
          <Field label="Équipement concerné">
            <Select value={cible} onChange={(e) => setCible(e.target.value)}>
              <option value="">Tout le site</option>
              {D.equipements.map((e) => (
                <option key={e.id} value={e.id}>{e.nom} ({e.id})</option>
              ))}
            </Select>
          </Field>
        </div>
        <div className="lg">
          <Button type="submit" variant="primary" icon="search"
            disabled={question.trim().length < 3 || attente || !D.assistant}>
            {attente ? 'Recherche…' : 'Demander'}
          </Button>
          <span className="petit">
            {derniere?.reponse.mode === 'generatif'
              ? 'Réponse rédigée par une IA générative à partir des sources : à vérifier.'
              : 'Extraits des documents du site, sans IA générative.'}
          </span>
        </div>
        {erreur && <p className="note" role="alert">{erreur}</p>}
      </form>

      <div className="large x">
        <Panneau titre="Réponse" complement={derniere
          ? `${derniere.cible} · extraite de ${derniere.reponse.sources.length} document${derniere.reponse.sources.length > 1 ? 's' : ''}`
          : undefined}>
          {derniere ? (
            <p className="raison" role="status">{derniere.reponse.reponse}</p>
          ) : (
            <EmptyState title="Aucune question posée" tone="neutral">
              Posez une question : la réponse cite toujours les documents du site dont elle provient.
            </EmptyState>
          )}
          {seance.length > 1 && (
            <div className="st8">
              <div className="h3">Questions précédentes de la séance</div>
              <ol className="hist">
                {seance.slice(1).map((s) => (
                  <li key={s.instant}>
                    <span className="h">{heure(s.instant)}</span>
                    <span>{s.question} <span className="petit">· {s.cible}</span></span>
                  </li>
                ))}
              </ol>
            </div>
          )}
          <p className="pied">
            L’assistant ne répond qu’à partir des fiches, comptes rendus, bons
            d’intervention et signatures de défaillance du site. Les noms des
            personnes n’y figurent jamais.
          </p>
        </Panneau>

        <Panneau titre="Sources">
          {derniere?.reponse.sources.length ? derniere.reponse.sources.map((s, i) => {
            const vers = destination(s);
            return (
              <div className="ligne ligne-source" key={s.id || i}>
                <span className="ref">{i + 1}</span>
                <div className="corps"><b>{s.titre}</b><p className="sous">{s.extrait}</p></div>
                {vers && (
                  <Button variant="quiet" size="sm" onClick={() => aller?.(...vers)}>Ouvrir</Button>
                )}
              </div>
            );
          }) : <p className="note">Les documents consultés s’affichent ici.</p>}
        </Panneau>
      </div>
    </div>
  );
}
