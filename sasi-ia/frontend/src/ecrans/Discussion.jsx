import React, { useEffect, useMemo, useRef, useState } from 'react';

import EnAttente from '../composants/EnAttente.jsx';
import { useDonnees, useSerie } from '../services/donnees.jsx';
import { heure } from '../services/format.js';
import {
  Button, EmptyState, Select, StatusBanner, TemperatureChart, TextInput, Textarea,
} from '../systeme.js';

const SONDE_MS = 2000;
const EXEMPLES = {
  technicien: ['Pourquoi l’élévateur à godets chauffe-t-il ?',
    'Qu’a-t-on fait la dernière fois que la chaudière a chauffé ?'],
  securite: ['Quelles alertes sont en cours, et laquelle traiter d’abord ?',
    'Est-ce déjà arrivé sur la pompe de transfert ?'],
  direction: ['Combien d’alertes cette semaine, et combien étaient justifiées ?',
    'Quels équipements sont les plus exposés ?'],
  administrateur: ['Pourquoi l’IA a-t-elle changé de niveau sur le moulin ?',
    'Quelles alertes sont en cours ?'],
};

function groupe(instant) {
  const jour = new Date(instant * 1000).setHours(0, 0, 0, 0);
  const aujourdhui = new Date().setHours(0, 0, 0, 0);
  const ecart = Math.round((aujourdhui - jour) / 86400000);
  if (ecart <= 0) return 'Aujourd’hui';
  if (ecart === 1) return 'Hier';
  if (ecart < 7) return 'Sept derniers jours';
  return 'Plus ancien';
}

/** « eq:Z1-ELV-01 » ou « alerte:A-1033 » ouvre une discussion sur ce sujet. */
function lireCible(cible) {
  const [genre, valeur] = String(cible || '').split(':');
  if (genre === 'alerte' && valeur) return { alerte: valeur };
  if (genre === 'eq' && valeur) return { equipement: valeur };
  return cible ? { discussion: cible } : {};
}

/** Une source de la réponse : numéro, titre, extrait, lien vers l'écran concerné. */
function Source({ source, choisie, aller }) {
  return (
    <div className={`ligne${choisie ? ' sel' : ''}`}>
      <span className="ref">{source.n}</span>
      <div className="corps">
        <b>{source.titre}</b>
        {source.extrait && <p className="sous">{source.extrait}</p>}
        {source.lien && (
          <button type="button" className="lien" onClick={() => {
            const [ecran, cibleLien] = source.lien.replace(/^#/, '').split('/');
            aller(ecran, cibleLien ? decodeURIComponent(cibleLien) : null);
          }}>Ouvrir</button>
        )}
      </div>
    </div>
  );
}

/** Texte de l'IA : paragraphes, et renvois « [2] » cliquables vers la source. */
function TexteIA({ texte, surSource }) {
  return String(texte || '').split(/\n{2,}/).map((paragraphe, i) => (
    <p key={i}>
      {paragraphe.split(/(\[\d+\])/).map((morceau, j) => {
        const renvoi = /^\[(\d+)\]$/.exec(morceau);
        return renvoi ? (
          <button key={j} type="button" className="ref" aria-label={`Source ${renvoi[1]}`}
            onClick={() => surSource(Number(renvoi[1]))}>{renvoi[1]}</button>
        ) : <React.Fragment key={j}>{morceau}</React.Fragment>;
      })}
    </p>
  ));
}

function Courbe({ equipement }) {
  const D = useDonnees();
  const eq = D.parId?.[equipement];
  const donnees = useSerie(eq, { heures: 8 });
  if (!eq) return null;
  return (
    <div className="st8">
      <div className="h3">{eq.id}, huit dernières heures</div>
      {!donnees ? <EnAttente hauteur={180} /> : (
        <TemperatureChart height={200}
          series={[{ id: eq.id, label: eq.nom, points: donnees.mesure }]}
          expected={{ points: donnees.attendu }}
          thresholds={[{ level: 'inspection', value: eq.seuilInspection }]}
          emptyMessage="Aucune mesure sur la période." />
      )}
    </div>
  );
}

/**
 * Discussion avec l'IA du site (écran 10B).
 *
 * L'IA est un LLM local, sur un poste du site, relié au serveur. Elle lit les
 * données du site par des outils en lecture seule, cite ses sources et ne
 * commande rien. Indisponible : l'écran renvoie vers la recherche documentaire.
 */
export default function Discussion({ id, aller }) {
  const D = useDonnees();
  const cible = useMemo(() => lireCible(id), [id]);
  const [etatIA, setEtatIA] = useState(null);
  const [liste, setListe] = useState(null);
  const [recherche, setRecherche] = useState('');
  const [courante, setCourante] = useState(null);
  const [texte, setTexte] = useState('');
  const [equipement, setEquipement] = useState(cible.equipement || '');
  const [choisie, setChoisie] = useState(null);        // réponse dont on montre les preuves
  const [sourceVue, setSourceVue] = useState(null);
  // réponses dont les preuves sont dépliées sous le texte
  const [deplies, setDeplies] = useState(new Set());
  const basculerPreuves = (id) => {
    setChoisie(id);
    setDeplies((anciens) => {
      const nouveaux = new Set(anciens);
      if (nouveaux.has(id)) nouveaux.delete(id); else nouveaux.add(id);
      return nouveaux;
    });
  };
  const [inexacte, setInexacte] = useState(null);      // { message, motif }
  const [erreur, setErreur] = useState(null);
  const bas = useRef(null);

  const recharger = () => D.discussions().then(setListe).catch((e) => setErreur(e.message));

  useEffect(() => {
    D.etatIA().then(setEtatIA).catch(() => setEtatIA({ en_ligne: false }));
    const minuteur = setInterval(() => D.etatIA().then(setEtatIA).catch(() => {}), 30000);
    recharger();
    return () => clearInterval(minuteur);
  }, []);

  // Ouverture : une discussion précise, ou une nouvelle sur une alerte / un équipement.
  useEffect(() => {
    if (cible.discussion) {
      D.discussion(cible.discussion).then(setCourante).catch((e) => setErreur(e.message));
    } else if (cible.alerte || cible.equipement) {
      D.ouvrirDiscussion(cible).then((d) => { setCourante(d); recharger(); })
        .catch((e) => setErreur(e.message));
    }
  }, [cible]);

  // Rédaction en cours : la réponse arrive mot à mot par un flux d'événements
  // (EventSource) ; sans lui, on relit la discussion toutes les deux secondes.
  const enCours = courante?.messages?.some((m) => m.role === 'ia'
    && ['en_attente', 'en_cours'].includes(m.statut));
  useEffect(() => {
    if (!enCours || typeof window.EventSource !== 'function') return undefined;
    const flux = new window.EventSource(`/api/discussions/${encodeURIComponent(courante.id)}/flux`);
    const appliquer = (evenement) => {
      const morceau = JSON.parse(evenement.data);
      setCourante((d) => (d ? { ...d, messages: d.messages.map((m) => (m.id === morceau.message
        ? { ...m, texte: morceau.texte, etape: morceau.etape, statut: morceau.statut } : m)) } : d));
    };
    flux.addEventListener('morceau', appliquer);
    flux.addEventListener('fin', (evenement) => {
      appliquer(evenement);
      flux.close();
      const { message } = JSON.parse(evenement.data);
      D.discussion(courante.id).then((d) => { setCourante(d); setChoisie(message); recharger(); })
        .catch(() => {});
    });
    flux.onerror = () => flux.close();          // la relecture de secours prend le relais
    return () => flux.close();
  }, [enCours, courante?.id]);

  useEffect(() => {
    if (!enCours || typeof window.EventSource === 'function') return undefined;
    const minuteur = setInterval(() => {
      D.discussion(courante.id).then((d) => {
        setCourante(d);
        const derniere = d.messages[d.messages.length - 1];
        if (derniere && !['en_attente', 'en_cours'].includes(derniere.statut)) {
          setChoisie(derniere.id);
          recharger();
        }
      }).catch(() => {});
    }, SONDE_MS);
    return () => clearInterval(minuteur);
  }, [enCours, courante?.id]);

  useEffect(() => { bas.current?.scrollIntoView?.({ block: 'nearest' }); }, [courante]);

  const envoyer = async () => {
    if (!texte.trim()) return;
    setErreur(null);
    try {
      let discussion = courante;
      if (!discussion) discussion = await D.ouvrirDiscussion(equipement ? { equipement } : {});
      const contexte = equipement && equipement !== discussion.contexte?.equipement
        ? { equipement } : {};
      setCourante(await D.poserQuestion(discussion.id, { texte: texte.trim(), ...contexte }));
      setTexte('');
      recharger();
    } catch (souci) {
      setErreur(souci.message);
    }
  };

  const reponses = (courante?.messages || []).filter((m) => m.role === 'ia');
  const preuve = reponses.find((m) => m.id === choisie) || reponses[reponses.length - 1];
  const groupes = useMemo(() => {
    const filtrees = (liste || []).filter((d) => d.titre.toLowerCase()
      .includes(recherche.toLowerCase()));
    return ['Aujourd’hui', 'Hier', 'Sept derniers jours', 'Plus ancien']
      .map((nom) => ({ nom, discussions: filtrees.filter((d) => groupe(d.maj_le) === nom) }))
      .filter((g) => g.discussions.length);
  }, [liste, recherche]);

  if (D.mode !== 'serveur') {
    return (
      <div className="ecran">
        <h1>Discussion avec l’IA</h1>
        <EmptyState title="Serveur nécessaire" tone="neutral">
          L’IA du site répond par le serveur de l’application.
        </EmptyState>
      </div>
    );
  }

  const contexte = courante?.contexte || {};
  const exemples = EXEMPLES[D.session?.role] || EXEMPLES.securite;

  return (
    <div className="ecran">
      <div className="titre">
        <h1>Discussion avec l’IA</h1>
        <span className="sous">
          IA du site, hébergée sur place{etatIA?.modele ? ` · ${etatIA.modele}` : ''}
        </span>
        <div className="fin">
          <button type="button" className="lien" onClick={() => aller('assistant')}>
            Recherche documentaire</button>
          <Button variant="secondary" size="sm"
            onClick={() => { setCourante(null); setChoisie(null); setEquipement(''); }}>
            Nouvelle discussion</Button>
        </div>
      </div>

      {etatIA && !etatIA.en_ligne && (
        <StatusBanner kind="liaison" title="IA du site indisponible"
          actionLabel="Recherche documentaire" onAction={() => aller('assistant')}>
          {etatIA.configuree
            ? 'Le poste qui héberge l’IA ne répond pas. Les questions attendront son retour ; '
              + 'la recherche documentaire reste disponible.'
            : 'Le relais de l’IA n’est pas configuré sur ce serveur.'}
        </StatusBanner>
      )}
      {erreur && <p className="note" role="alert">{erreur}</p>}

      <div className="discussion">
        <aside className="panneau discussion-liste">
          <TextInput placeholder="Rechercher une discussion" aria-label="Rechercher une discussion"
            value={recherche} onChange={(e) => setRecherche(e.target.value)} />
          {!liste ? <EnAttente hauteur={120} /> : groupes.length === 0 ? (
            <p className="note">Aucune discussion.</p>
          ) : groupes.map((g) => (
            <div className="st8" key={g.nom}>
              <div className="h3">{g.nom}</div>
              {g.discussions.map((d) => (
                <button key={d.id} type="button"
                  className={`clic${courante?.id === d.id ? ' actif' : ''}`}
                  onClick={() => D.discussion(d.id).then((x) => { setCourante(x); setChoisie(null); })}>
                  {d.titre}{d.en_attente ? ' · en cours' : ''}
                </button>
              ))}
            </div>
          ))}
        </aside>

        <section className="panneau discussion-fil" aria-live="polite">
          {(contexte.alerte || contexte.equipement) && (
            <div className="lg">
              <span className="etat">
                Contexte : {[contexte.alerte, contexte.equipement
                  && (D.parId?.[contexte.equipement]?.nom || contexte.equipement)]
                  .filter(Boolean).join(' · ')}
              </span>
            </div>
          )}

          {!courante?.messages?.length ? (
            <div className="st8">
              <p className="sous">Posez une question sur le site, un équipement ou une alerte.
                Par exemple :</p>
              {exemples.map((exemple) => (
                <button key={exemple} type="button" className="clic"
                  onClick={() => setTexte(exemple)}>{exemple}</button>
              ))}
            </div>
          ) : courante.messages.map((m) => (m.role === 'utilisateur' ? (
            <div key={m.id} className="msg"><p>{m.texte}</p></div>
          ) : (
            <div key={m.id} className={`rep${preuve?.id === m.id ? ' rep-choisie' : ''}`}>
              <div className="petit"><b>IA SASI</b> · {heure(m.horodatage * 1000)}</div>
              {['en_attente', 'en_cours'].includes(m.statut) ? (
                m.texte ? (
                  <div className="redaction">
                    <TexteIA texte={m.texte} surSource={() => {}} />
                    <span className="curseur" aria-hidden="true" />
                  </div>
                ) : (
                  <p className="sous" role="status">
                    {m.statut === 'en_attente' ? 'En attente du poste de l’IA…'
                      : (m.etape || 'Rédaction en cours…')}
                  </p>
                )
              ) : (
                <>
                  <TexteIA texte={m.texte}
                    surSource={(n) => {
                      setChoisie(m.id); setSourceVue(n);
                      setDeplies((anciens) => new Set([...anciens, m.id]));
                    }} />
                  {m.avis?.avis === 'inexacte' && (
                    <p className="note">Signalée inexacte : {m.avis.motif}</p>
                  )}
                  {m.statut === 'terminee' && (
                    <div className="lg">
                      <Button variant="quiet" size="sm" disabled={Boolean(m.avis)}
                        onClick={() => D.avisReponse(courante.id, m.id, 'utile')
                          .then(() => D.discussion(courante.id).then(setCourante))}>
                        {m.avis?.avis === 'utile' ? 'Jugée utile' : 'Utile'}</Button>
                      <Button variant="quiet" size="sm" disabled={Boolean(m.avis)}
                        onClick={() => setInexacte({ message: m.id, motif: '' })}>Inexacte</Button>
                      <Button variant="quiet" size="sm"
                        onClick={() => navigator.clipboard?.writeText(m.texte)}>Copier</Button>
                      <Button variant="quiet" size="sm" disabled={!m.sources?.length}
                        aria-expanded={deplies.has(m.id)}
                        onClick={() => basculerPreuves(m.id)}>
                        {!m.sources?.length ? 'Aucune source'
                          : deplies.has(m.id) ? 'Masquer les preuves'
                            : `Preuves (${m.sources.length})`}</Button>
                    </div>
                  )}
                  {deplies.has(m.id) && m.sources?.length > 0 && (
                    <div className="preuves-depliees" role="region" aria-label="Preuves de la réponse">
                      {m.sources.map((s) => (
                        <Source key={s.n} source={s} aller={aller}
                          choisie={preuve?.id === m.id && sourceVue === s.n} />
                      ))}
                    </div>
                  )}
                  {inexacte?.message === m.id && (
                    <div className="saisie">
                      <Textarea rows={2} aria-label="Ce qui est inexact" value={inexacte.motif}
                        placeholder="Ce qui est inexact (obligatoire)"
                        onChange={(e) => setInexacte({ ...inexacte, motif: e.target.value })} />
                      <div className="lg">
                        <Button variant="secondary" size="sm" disabled={!inexacte.motif.trim()}
                          onClick={() => D.avisReponse(courante.id, m.id, 'inexacte', inexacte.motif)
                            .then(() => { setInexacte(null); return D.discussion(courante.id); })
                            .then(setCourante).catch((e) => setErreur(e.message))}>
                          Signaler</Button>
                        <Button variant="quiet" size="sm" onClick={() => setInexacte(null)}>
                          Annuler</Button>
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>
          )))}
          <span ref={bas} />

          <div className="saisie discussion-saisie">
            <Textarea rows={2} aria-label="Votre message" value={texte}
              placeholder="Poser une question sur le site, un équipement ou une alerte"
              onChange={(e) => setTexte(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); envoyer(); } }} />
            <div className="lg">
              <Select aria-label="Équipement concerné" value={equipement}
                onChange={(e) => setEquipement(e.target.value)}>
                <option value="">Aucun équipement précis</option>
                {D.equipements.map((e) => <option key={e.id} value={e.id}>{e.nom}</option>)}
              </Select>
              <div className="fin">
                {enCours ? (
                  <Button variant="secondary" size="sm"
                    onClick={() => D.interrompreReponse(courante.id).then(setCourante)}>
                    Interrompre</Button>
                ) : (
                  <Button variant="primary" size="sm" disabled={!texte.trim()} onClick={envoyer}>
                    Envoyer</Button>
                )}
              </div>
            </div>
          </div>
          <p className="petit">
            Réponse rédigée par l’IA à partir des données du site : à vérifier sur place.
            Elle ne prend en charge, ne clôture et ne commande rien.
          </p>
        </section>

        <aside className="panneau discussion-preuves">
          <div className="ph"><h2>Preuves de la réponse</h2>
            {preuve?.horodatage && <span className="comp">{heure(preuve.horodatage * 1000)}</span>}
          </div>
          {contexte.equipement && <Courbe equipement={contexte.equipement} />}
          {!preuve?.sources?.length ? (
            <p className="note">Les sources de la réponse s’affichent ici.</p>
          ) : preuve.sources.map((s) => (
            <Source key={s.n} source={s} aller={aller} choisie={sourceVue === s.n} />
          ))}
        </aside>
      </div>
    </div>
  );
}
