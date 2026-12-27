import React, { useEffect, useRef, useState } from 'react';

import { peut } from '../services/session.js';
import { AlertCard, Button, LevelBadge } from '../systeme.js';

const PERIODE_QUESTIONS_MS = 60000;
const DUREE_CARTE_QUESTION_MS = 8000;
const CLEF_VUES = 'sasi.questions.vues';
const CLEF_SON = 'sasi.son.urgences';

function lireVues() {
  try { return new Set(JSON.parse(localStorage.getItem(CLEF_VUES) || '[]')); } catch (e) { return new Set(); }
}
function noterVue(id) {
  try {
    const vues = [...lireVues(), id].slice(-200);
    localStorage.setItem(CLEF_VUES, JSON.stringify(vues));
  } catch (e) { /* mode privé */ }
}

export function sonActive() {
  try { return localStorage.getItem(CLEF_SON) !== 'non'; } catch (e) { return true; }
}
export function reglerSon(actif) {
  try { localStorage.setItem(CLEF_SON, actif ? 'oui' : 'non'); } catch (e) { /* mode privé */ }
}

/** Deux bips discrets : le navigateur ne joue un son qu'après un premier geste. */
function biper() {
  try {
    const Contexte = window.AudioContext || window.webkitAudioContext;
    if (!Contexte) return;
    const audio = new Contexte();
    [0, 0.35].forEach((decalage) => {
      const oscillateur = audio.createOscillator();
      const volume = audio.createGain();
      oscillateur.frequency.value = 880;
      volume.gain.value = 0.08;
      oscillateur.connect(volume).connect(audio.destination);
      oscillateur.start(audio.currentTime + decalage);
      oscillateur.stop(audio.currentTime + decalage + 0.18);
    });
  } catch (e) { /* pas de son : le bandeau suffit */ }
}

/** Questions de l'IA ouvertes, relues chaque minute. */
export function useQuestions(D) {
  const [etat, setEtat] = useState({ ouvertes: [], budget: 3, posees_cette_semaine: 0 });
  const autorise = peut(D?.session, 'voir') && D?.mode === 'serveur' && Boolean(D?.questions);
  useEffect(() => {
    if (!autorise) return undefined;
    let vivant = true;
    const lire = () => D.questions().then((r) => { if (vivant) setEtat(r); }).catch(() => {});
    lire();
    const minuteur = setInterval(lire, PERIODE_QUESTIONS_MS);
    return () => { vivant = false; clearInterval(minuteur); };
  }, [autorise]);
  const retirer = (id) => setEtat((e) => ({ ...e, ouvertes: e.ouvertes.filter((q) => q.id !== id) }));
  return { ...etat, retirer };
}

function depuis(instant) {
  const minutes = Math.max(Math.round((Date.now() - instant) / 60000), 0);
  if (minutes < 1) return 'à l’instant';
  if (minutes < 60) return `depuis ${minutes} min`;
  return `depuis ${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, '0')}`;
}

function Reponses({ D, question, questions, surFin, plusTard }) {
  const [message, setMessage] = useState(null);
  const repondre = async (reponse) => {
    try {
      await D.repondreQuestion(question.id, reponse);
      questions.retirer(question.id);
      setMessage('Réponse enregistrée : elle servira au prochain entraînement.');
      surFin?.();
    } catch (souci) {
      setMessage(souci.message);
    }
  };
  if (!peut(D.session, 'repondre_questions')) {
    return <p className="petit">Lecture seule : la réponse revient au technicien ou au responsable sécurité.</p>;
  }
  return (
    <>
      <div className="lg">
        <Button variant="secondary" size="sm" onClick={() => repondre('normal')}>C’était normal</Button>
        <Button variant="secondary" size="sm" onClick={() => repondre('anomalie')}>Vrai défaut</Button>
        <Button variant="quiet" size="sm" onClick={() => repondre('inconnu')}>Je ne sais pas</Button>
        {plusTard && <Button variant="quiet" size="sm" onClick={plusTard}>Plus tard</Button>}
      </div>
      {message && <p className="petit" role="status">{message}</p>}
    </>
  );
}

/** 29B — « À traiter » : alertes non prises en charge, problème technique, questions. */
export function ATraiter({ D, questions, ouvert, fermer, aller }) {
  if (!ouvert) return null;
  const nonPrises = D.alertes.filter((a) => a.etat === 'ouverte');
  const technique = D.alerteTechnique;
  const vide = !nonPrises.length && !technique && !questions.ouvertes.length;
  return (
    <aside className="a-traiter" aria-label="À traiter">
      <div className="panneau a-traiter-volet">
        <div className="ph">
          <h2>À traiter</h2>
          <span className="comp">{nonPrises.length + (technique ? 1 : 0) + questions.ouvertes.length}</span>
          <div className="fin"><Button variant="quiet" size="sm" onClick={fermer}>Fermer</Button></div>
        </div>
        {vide && <p className="sous">Rien à traiter : aucune alerte en attente, aucune question.</p>}
        {nonPrises.length > 0 && (
          <div className="st8">
            <div className="h3">Alertes non prises en charge</div>
            {nonPrises.map((a) => (
              <div key={a.id} className={`zone ${a.niveau}`}>
                <div className="lg">
                  <LevelBadge level={a.niveau} size="sm" tone="solid" />
                  <b>{D.parId[a.equipement]?.nom || a.equipement}</b>
                  <span className="petit fin">{depuis(a.debut)}</span>
                </div>
                <p>{a.raison}</p>
                <div className="lg">
                  {peut(D.session, 'prendre_en_charge') && (
                    <Button variant="primary" size="sm"
                      onClick={() => D.action(a.equipement, 'acquitter', { par: D.session.nom })}>
                      Prendre en charge</Button>
                  )}
                  <Button variant="quiet" size="sm" onClick={() => { fermer(); aller('alerte', a.id); }}>
                    Ouvrir</Button>
                </div>
              </div>
            ))}
          </div>
        )}
        {technique && (
          <div className="st8">
            <div className="h3">Problème technique</div>
            <div className="avert st8">
              <div className="lg">
                <b>{technique.camera ? `${technique.camera} muette` : technique.type}</b>
                {technique.depuis && <span className="petit fin">{depuis(technique.depuis)}</span>}
              </div>
              <p>{technique.message}</p>
              <div className="lg">
                <Button variant="secondary" size="sm" onClick={() => { fermer(); aller('images'); }}>
                  Voir la caméra</Button>
              </div>
            </div>
          </div>
        )}
        {questions.ouvertes.length > 0 && (
          <div className="st8">
            <div className="h3">Questions de l’IA</div>
            {questions.ouvertes.map((q) => (
              <div key={q.id} className="question">
                <p>{q.texte}</p>
                <Reponses D={D} question={q} questions={questions} />
              </div>
            ))}
          </div>
        )}
      </div>
    </aside>
  );
}

/** 29A — arrivée d'une question : carte discrète 8 s, jamais pendant une urgence. */
export function ArriveeQuestion({ D, questions, urgenceEnCours }) {
  const [carte, setCarte] = useState(null);
  useEffect(() => {
    if (carte || urgenceEnCours) return undefined;
    const vues = lireVues();
    const nouvelle = questions.ouvertes.find((q) => !vues.has(q.id));
    if (!nouvelle) return undefined;
    setCarte(nouvelle);
    const minuteur = setTimeout(() => { noterVue(nouvelle.id); setCarte(null); },
      DUREE_CARTE_QUESTION_MS);
    return () => clearTimeout(minuteur);
  }, [questions.ouvertes, urgenceEnCours, carte]);
  if (!carte || urgenceEnCours) return null;
  const replier = () => { noterVue(carte.id); setCarte(null); };
  return (
    <div className="arrivee-question question" role="status">
      <div className="lg">
        <span className="etat">Question de l’IA</span>
        <span className="petit">{questions.posees_cette_semaine} sur {questions.budget} cette semaine</span>
        <span className="petit fin">se replie dans « À traiter »</span>
      </div>
      <p>{carte.texte}</p>
      <Reponses D={D} question={carte} questions={questions} surFin={replier} plusTard={replier} />
    </div>
  );
}

/** 29D — arrivée d'une alerte : urgence en bandeau, inspection en carte, le reste en compteur. */
export function ArriveeAlerte({ D, aller }) {
  const connues = useRef(null);
  const [masquees, setMasquees] = useState(new Set());
  const [cartes, setCartes] = useState([]);
  const urgences = D.alertes.filter((a) => a.niveau === 'urgence' && a.etat === 'ouverte'
    && !masquees.has(a.id));

  useEffect(() => {
    const ids = new Set(D.alertes.map((a) => a.id));
    if (connues.current === null) { connues.current = ids; return; }   // pas au chargement
    const nouvelles = D.alertes.filter((a) => !connues.current.has(a.id));
    connues.current = ids;
    if (nouvelles.some((a) => a.niveau === 'urgence') && sonActive()) biper();
    const inspections = nouvelles.filter((a) => a.niveau === 'inspection');
    if (inspections.length) setCartes((c) => [...inspections, ...c].slice(0, 3));
  }, [D.alertes]);

  return (
    <>
      {urgences.length > 0 && (
        <section className="arrivee-urgence" role="alert">
          <LevelBadge level="urgence" size="lg" tone="solid" />
          <div className="arrivee-urgence-texte">
            <h2>{urgences.length === 1
              ? (D.parId[urgences[0].equipement]?.nom || urgences[0].equipement)
              : `${urgences.length} urgences en cours`}</h2>
            <p>{urgences.length === 1 ? urgences[0].raison
              : urgences.map((a) => D.parId[a.equipement]?.nom || a.equipement).join(' · ')}</p>
          </div>
          <div className="lg">
            {urgences.length === 1 && peut(D.session, 'prendre_en_charge') && (
              <Button variant="primary" size="lg"
                onClick={() => D.action(urgences[0].equipement, 'acquitter', { par: D.session.nom })}>
                Prendre en charge</Button>
            )}
            <Button variant="secondary" size="lg" onClick={() => {
              setMasquees(new Set([...masquees, ...urgences.map((a) => a.id)]));
              if (urgences.length === 1) aller('alerte', urgences[0].id); else aller('alertes');
            }}>{urgences.length === 1 ? 'Voir l’alerte' : 'Voir les alertes'}</Button>
          </div>
        </section>
      )}
      {cartes.length > 0 && (
        <div className="arrivee-cartes" role="status">
          {cartes.map((a) => (
            <div key={a.id} className="arrivee-carte">
              <AlertCard level={a.niveau} state={a.etat}
                equipment={`${a.equipement} · ${D.parId[a.equipement]?.nom || ''}`}
                zone={`Zone ${D.parId[a.equipement]?.zone ?? '—'}`} since="à l’instant"
                reason={a.raison} measured={a.tMesuree} expected={a.tAttendue}
                onOpen={() => { setCartes(cartes.filter((c) => c.id !== a.id)); aller('alerte', a.id); }}
                onTakeOver={peut(D.session, 'prendre_en_charge') ? () => {
                  D.action(a.equipement, 'acquitter', { par: D.session.nom });
                  setCartes(cartes.filter((c) => c.id !== a.id));
                } : undefined} />
              <Button variant="quiet" size="sm"
                onClick={() => setCartes(cartes.filter((c) => c.id !== a.id))}>Fermer</Button>
            </div>
          ))}
        </div>
      )}
    </>
  );
}

export const _pourTests = { lireVues, noterVue };
