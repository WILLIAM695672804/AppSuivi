import React, { useCallback, useEffect, useMemo, useState } from 'react';

import EnAttente from '../composants/EnAttente.jsx';
import Panneau from '../composants/Panneau.jsx';
import { useDonnees } from '../services/donnees.jsx';
import {
  Button, DataTable, Dialog, EmptyState, Field, LevelBadge, LEVEL_LABEL, Select,
  StatusBanner, Textarea, TextInput, TemperatureChart,
} from '../systeme.js';

const FACTEURS = [10, 30, 60, 120, 240];
const PHASES = {
  verification: 'Vérification : le site doit être silencieux',
  mise_en_route: 'Mise en route : trois heures d’historique publiées d’une traite',
  deroulement: 'Déroulement du scénario',
  ecoute: 'Fin du scénario : SASI a encore vingt secondes pour répondre',
  termine: 'Essai terminé',
  arrete: 'Essai arrêté avant la fin',
  erreur: 'Essai interrompu',
};
const VERDICTS = { 'réussi': 'Réussi', partiel: 'Partiel', 'échec': 'Échec' };

function duree(secondes) {
  if (secondes < 90) return `${Math.round(secondes)} s`;
  return `${Math.round(secondes / 60)} min`;
}

function minutes(m) {
  return m === null || m === undefined ? '—' : `${Math.round(m)} min`;
}

/** Points [minute, °C] → points du graphique, datés depuis le début du scénario. */
function enPoints(liste, debut) {
  const base = Date.parse(debut);
  return (liste || []).map(([m, v]) => ({ t: base + m * 60000, v }));
}

/** Historique des niveaux de SASI → périodes colorées du graphique. */
function periodes(historique, debut, fin) {
  const base = Date.parse(debut);
  const sortie = [];
  (historique || []).forEach(([m, niveau], k) => {
    if (niveau === 'normal' || !LEVEL_LABEL[niveau]) return;
    const suivant = historique[k + 1]?.[0] ?? fin;
    sortie.push({ from: base + m * 60000, to: base + suivant * 60000, level: niveau });
  });
  return sortie;
}

/** Éditeur des paramètres : durée, facteur, et chaque panne. */
function Parametres({ brouillon, changer, catalogue }) {
  const majPanne = (rang, champ, valeur) => changer({
    ...brouillon,
    pannes: brouillon.pannes.map((p, k) => (k === rang ? { ...p, [champ]: valeur } : p)),
  });
  return (
    <div className="st8">
      <div className="banc-champs">
        <Field label="Durée simulée (min)">
          <TextInput type="number" min={catalogue.bornes.duree[0]} max={catalogue.bornes.duree[1]}
            value={brouillon.duree_min}
            onChange={(e) => changer({ ...brouillon, duree_min: Number(e.target.value) })} />
        </Field>
        <Field label="Début (temps du scénario)">
          <TextInput value={brouillon.debut}
            onChange={(e) => changer({ ...brouillon, debut: e.target.value })} />
        </Field>
        <Field label="Graine du hasard" hint="Même graine, mêmes mesures.">
          <TextInput type="number" value={brouillon.graine}
            onChange={(e) => changer({ ...brouillon, graine: Number(e.target.value) })} />
        </Field>
      </div>
      {brouillon.pannes.length === 0 ? (
        <p className="note">Scénario témoin, sans panne : seul compte le silence de SASI.</p>
      ) : (
        <table className="banc-pannes">
          <thead>
            <tr><th>Équipement</th><th>Panne</th><th>Début (min)</th><th>Durée (min)</th>
              <th>Intensité</th></tr>
          </thead>
          <tbody>
            {brouillon.pannes.map((p, rang) => {
              const eq = catalogue.equipements[p.equipement];
              return (
                <tr key={p.id_panne}>
                  <td>
                    <Select aria-label="Équipement" value={p.equipement}
                      onChange={(e) => majPanne(rang, 'equipement', e.target.value)}>
                      {Object.entries(catalogue.equipements).map(([id, e]) => (
                        <option key={id} value={id}>{id} — {e.nom}</option>))}
                    </Select>
                  </td>
                  <td>
                    <Select aria-label="Type de panne" value={p.type}
                      onChange={(e) => majPanne(rang, 'type', e.target.value)}>
                      {(eq?.pannes_possibles || [p.type]).map((t) => (
                        <option key={t} value={t}>{catalogue.libelles[t] || t}</option>))}
                    </Select>
                  </td>
                  <td><TextInput aria-label="Début de la panne" type="number" min={0}
                    value={p.debut_min}
                    onChange={(e) => majPanne(rang, 'debut_min', Number(e.target.value))} /></td>
                  <td><TextInput aria-label="Durée de la panne" type="number" min={1}
                    value={p.duree_min}
                    onChange={(e) => majPanne(rang, 'duree_min', Number(e.target.value))} /></td>
                  <td>
                    <TextInput aria-label="Intensité" type="number" step="0.1" min={0.1}
                      value={p.intensite}
                      onChange={(e) => majPanne(rang, 'intensite', Number(e.target.value))} />
                    <span className="sous banc-unite">{catalogue.unites[p.type] || ''}</span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </div>
  );
}

/** Ce que le jumeau publiera : une courbe par équipement suivi, avec les seuils. */
function Apercu({ apercu, debut, essai }) {
  if (!apercu) return <EnAttente hauteur={220} />;
  if (apercu.erreurs?.length) {
    return (
      <StatusBanner kind="technique" title="Scénario injouable">
        {apercu.erreurs.join(' ; ')}
      </StatusBanner>
    );
  }
  return (
    <div className="st8">
      {Object.entries(apercu.series).map(([id, s]) => {
        const publie = essai?.courbes?.[id];
        const fin = essai ? Math.max(essai.minute, 0) : 0;
        return (
          <div key={id} className="st8">
            <div className="h3">{id} — {s.nom}</div>
            <TemperatureChart height={220}
              series={[{ id, label: publie ? 'Publié par le jumeau' : 'Prévu',
                points: enPoints(publie?.length ? publie : s.points, debut) }]}
              expected={publie ? { points: enPoints(s.points, debut) } : undefined}
              normalRange={s.plage}
              periods={essai ? periodes(essai.niveaux?.[id], debut, fin) : []}
              thresholds={[{ level: 'inspection', value: s.seuils.inspection },
                { level: 'urgence', value: s.seuils.urgence }]}
              emptyMessage="Aucun point." />
            <p className="sous">
              Maximum {s.t_max} °C. Seuil d’inspection ({s.seuils.inspection} °C) :
              {' '}{s.franchissements.inspection === null ? 'jamais franchi'
                : `franchi à ${minutes(s.franchissements.inspection)}`}.
              {' '}Seuil d’urgence ({s.seuils.urgence} °C) :
              {' '}{s.franchissements.urgence === null ? 'jamais franchi'
                : `franchi à ${minutes(s.franchissements.urgence)}`}.
              {essai && ' La ligne pointillée est la courbe prévue ; les bandes colorées, les niveaux donnés par SASI.'}
            </p>
          </div>
        );
      })}
      {apercu.avertissements?.map((a) => <p key={a} className="note">⚠ {a}</p>)}
    </div>
  );
}

/** Référence du scénario face à l'analyse de SASI. */
function Bilan({ essai, fiche, aller }) {
  const bilan = essai.bilan;
  if (!bilan) return null;
  const solution = fiche?.solution || {};
  const lignes = bilan.pannes.map((p) => ({
    id: p.id_panne,
    critere: `${p.id_panne} — ${p.equipement}`,
    reference: `${LEVEL_LABEL[bilan.niveau_attendu] || bilan.niveau_attendu}, vue en `
      + `${bilan.detection_max_min === null ? 'cours de panne' : `${bilan.detection_max_min} min au plus`}`,
    sasi: p.detectee ? `${LEVEL_LABEL[p.niveau_atteint] || p.niveau_atteint}, vue en ${minutes(p.delai_min)}`
      : 'non détectée',
    accord: p.dans_les_temps ? 'oui' : 'non',
    cause: p.cause_ia || '—',
  }));
  return (
    <div className="st8">
      <div className="banc-verdict">
        <span className={`banc-verdict-${bilan.verdict}`}>
          {VERDICTS[bilan.verdict] || bilan.verdict}</span>
        <span className="sous">
          Niveau attendu : {LEVEL_LABEL[bilan.niveau_attendu] || bilan.niveau_attendu} ;
          {' '}atteint par SASI : {LEVEL_LABEL[bilan.niveau_atteint] || bilan.niveau_atteint}.
          {' '}{bilan.alertes_recues} alerte(s) reçue(s).
        </span>
      </div>
      {lignes.length > 0 && (
        <DataTable rowKey="id" rows={lignes} columns={[
          { key: 'critere', label: 'Panne' },
          { key: 'reference', label: 'Référence' },
          { key: 'sasi', label: 'SASI' },
          { key: 'accord', label: 'Dans les temps', width: 110 },
        ]} />
      )}
      <div className="banc-causes">
        <div><div className="h3">Cause de référence</div><p>{solution.cause || '—'}</p></div>
        <div><div className="h3">Cause proposée par SASI</div>
          <p>{lignes.map((l) => l.cause).filter((c) => c !== '—').join(' / ') || 'aucune'}</p></div>
      </div>
      {bilan.fausses_alertes.length > 0 && (
        <p className="note">
          Fausses alertes : {bilan.fausses_alertes.map((f) =>
            `${f.equipement} (${LEVEL_LABEL[f.niveau] || f.niveau}, ${minutes(f.minute)})`).join(', ')}.
        </p>
      )}
      {essai.alertes?.length > 0 && (
        <DataTable rowKey="id" rows={essai.alertes} onRowOpen={(a) => aller('alerte', a.id)} columns={[
          { key: 'minute', label: 'Minute', width: 90, render: (a) => minutes(a.minute) },
          { key: 'id', label: 'Alerte', width: 100 },
          { key: 'equipement', label: 'Équipement', width: 120 },
          { key: 'niveau', label: 'Niveau', width: 130,
            render: (a) => <LevelBadge level={a.niveau} size="sm" /> },
          { key: 'cause', label: 'Raison donnée par SASI', render: (a) => a.cause || '—' },
        ]} />
      )}
    </div>
  );
}

/**
 * Banc d'essai : jouer un scénario du jumeau depuis l'application, en ligne.
 *
 * Le serveur déroule lui-même le scénario (même physique que Blender) et le
 * publie sur son serveur de messages ; SASI l'analyse comme de vraies mesures.
 * Le bilan confronte ensuite l'analyse de SASI à la solution de référence.
 */
export default function BancEssai({ aller }) {
  const D = useDonnees();
  const [accueil, setAccueil] = useState(null);
  const [choisi, setChoisi] = useState(null);
  const [fiche, setFiche] = useState(null);
  const [brouillon, setBrouillon] = useState(null);
  const [apercu, setApercu] = useState(null);
  const [facteur, setFacteur] = useState(60);
  const [essai, setEssai] = useState(null);
  const [ficheEssai, setFicheEssai] = useState(null);
  const [erreur, setErreur] = useState(null);
  const [message, setMessage] = useState(null);
  const [redaction, setRedaction] = useState(null);       // {ouvert, consigne, demande}
  const [occupe, setOccupe] = useState(false);

  const recharger = useCallback(() => D.banc().then((a) => {
    setAccueil(a);
    if (a.essai) setEssai((ancien) => (ancien?.id === a.essai.id || !ancien ? a.essai : ancien));
    return a;
  }).catch((e) => setErreur(e.message)), [D]);

  useEffect(() => { recharger(); }, [recharger]);

  // scénario choisi : fiche complète et aperçu calculé par le serveur
  useEffect(() => {
    if (!choisi) return undefined;
    let vivant = true;
    setFiche(null); setBrouillon(null); setApercu(null);
    D.scenarioBanc(choisi).then((f) => {
      if (!vivant) return;
      setFiche(f); setBrouillon(f); setFacteur(f.facteur);
      return D.apercuBanc(f).then((a) => vivant && setApercu(a));
    }).catch((e) => vivant && setErreur(e.message));
    return () => { vivant = false; };
  }, [choisi, D]);

  // essai en cours : relu toutes les deux secondes
  const enCours = essai?.en_cours;
  useEffect(() => {
    if (!enCours) return undefined;
    const minuteur = setInterval(() => {
      D.resultatEssai(essai.id).then((r) => {
        setEssai(r); setFicheEssai(r.fiche);
        if (!r.en_cours) recharger();
      }).catch(() => {});
    }, 2000);
    return () => clearInterval(minuteur);
  }, [enCours, essai?.id, D, recharger]);

  // rédaction par l'IA : relue toutes les trois secondes
  const demande = redaction?.demande;
  useEffect(() => {
    if (!demande || !['en_attente', 'en_cours'].includes(demande.statut)) return undefined;
    const minuteur = setInterval(() => {
      D.generationBanc(demande.id).then((d) => {
        setRedaction((r) => ({ ...r, demande: d }));
        if (d.statut === 'pret') {
          recharger().then(() => setChoisi(d.fiche.id));
          setMessage({ titre: 'Scénario rédigé par l’IA', texte: [
            ...(d.ajustements || []).map((a) => `Ajusté : ${a}.`),
            'Niveau attendu et délai de détection calculés par le banc, d’après la physique.',
          ].join(' ') });
        }
      }).catch(() => {});
    }, 3000);
    return () => clearInterval(minuteur);
  }, [demande, D, recharger]);

  const modifie = useMemo(() => fiche && brouillon
    && JSON.stringify(fiche) !== JSON.stringify(brouillon), [fiche, brouillon]);

  if (D.mode !== 'serveur') {
    return (
      <EmptyState title="Banc d’essai indisponible en démonstration">
        Il joue les scénarios sur le serveur de messages du site : connectez l’application au serveur.
      </EmptyState>
    );
  }
  if (!accueil) return erreur ? <StatusBanner kind="technique" title="Lecture impossible">{erreur}</StatusBanner>
    : <EnAttente hauteur={300} />;
  if (!accueil.actif) {
    return (
      <EmptyState title="Banc d’essai désactivé sur ce serveur">
        SASI_BANC_ESSAI=0 : le site est en exploitation réelle, aucun scénario ne peut y être joué.
      </EmptyState>
    );
  }

  const recalculer = () => {
    setApercu(null);
    D.apercuBanc(brouillon).then(setApercu).catch((e) => setErreur(e.message));
  };
  const enregistrer = () => {
    setOccupe(true);
    D.enregistrerScenario(brouillon).then((r) => {
      setMessage({ titre: 'Variante enregistrée', texte: `${r.fiche.id} : elle peut être lancée.` });
      return recharger().then(() => setChoisi(r.fiche.id));
    }).catch((e) => setErreur(e.message)).finally(() => setOccupe(false));
  };
  const lancer = () => {
    setOccupe(true); setErreur(null);
    D.lancerEssai(fiche.id, facteur).then((e) => { setEssai(e); setFicheEssai(fiche); })
      .catch((e) => setErreur(e.message)).finally(() => setOccupe(false));
  };
  const arreter = () => D.arreterEssai().then(setEssai).catch((e) => setErreur(e.message));
  const ouvrirResultat = (id) => D.resultatEssai(id).then((r) => {
    setEssai(r); setFicheEssai(r.fiche);
  }).catch((e) => setErreur(e.message));

  const groupes = [['reference', 'Scénarios de référence'], ['personnalise', 'Variantes'],
    ['ia', 'Rédigés par l’IA']];
  const dureeReelle = fiche ? (fiche.duree_min * 60) / facteur : 0;
  const essaiDeCeScenario = essai && fiche && essai.scenario === fiche.id;

  return (
    <div className="banc">
      {erreur && (
        <StatusBanner kind="technique" title="Action impossible" actionLabel="Fermer"
          onAction={() => setErreur(null)}>{erreur}</StatusBanner>
      )}
      {message && (
        <StatusBanner kind="apprentissage" title={message.titre} actionLabel="Fermer"
          onAction={() => setMessage(null)}>{message.texte}</StatusBanner>
      )}
      {accueil.mode && accueil.mode !== 'banc' && !enCours && (
        <StatusBanner kind="maintenance" title="Le banc d’essai n’est pas le mode actif">
          {accueil.mode === 'blender' ? 'Une présentation avec le jumeau Blender est choisie. '
            : 'Les essais sont désactivés. '}
          Changez de mode dans Administration › Essais et présentation pour lancer un scénario.
        </StatusBanner>
      )}
      {enCours && (
        <StatusBanner kind="demonstration" title={`Essai en cours : ${essai.titre}`}
          actionLabel="Arrêter l’essai" onAction={arreter}>
          {PHASES[essai.statut]} — minute {Math.max(Math.round(essai.minute), 0)} sur
          {' '}{essai.duree_min}, environ {duree(essai.reste_s)} restantes. SMS et WhatsApp
          {' '}sont retenus pendant l’essai.
        </StatusBanner>
      )}

      <div className="banc-grille">
        <Panneau titre="Scénarios" className="banc-liste"
          actions={(
            <Button size="sm" variant="secondary" disabled={!accueil.ia_en_ligne}
              title={accueil.ia_en_ligne ? '' : 'Le poste de l’IA du site est hors ligne'}
              onClick={() => setRedaction({ ouvert: true, consigne: '', demande: null })}>
              Faire rédiger par l’IA
            </Button>
          )}>
          {groupes.map(([origine, titre]) => {
            const liste = accueil.catalogue.filter((s) => s.origine === origine);
            if (!liste.length) return null;
            return (
              <div key={origine} className="st8">
                <div className="h3">{titre}</div>
                {liste.map((s) => (
                  <button type="button" key={s.id}
                    className={`banc-scenario${choisi === s.id ? ' sel' : ''}`}
                    onClick={() => setChoisi(s.id)}>
                    <b>{s.titre}</b>
                    <span className="sous">
                      {s.id} · {s.duree_min} min simulées · {s.pannes.length
                        ? s.pannes.map((p) => `${p.equipement} (${p.libelle})`).join(', ')
                        : 'sans panne'}
                    </span>
                    <LevelBadge level={s.niveau_attendu === 'normal' ? 'information'
                      : s.niveau_attendu} size="sm" />
                  </button>
                ))}
              </div>
            );
          })}
          {accueil.historique.length > 0 && (
            <div className="st8">
              <div className="h3">Essais passés</div>
              {accueil.historique.map((h) => (
                <button type="button" key={h.id} className="banc-scenario"
                  onClick={() => ouvrirResultat(h.id)}>
                  <b>{h.titre}</b>
                  <span className="sous">
                    {new Date(h.debut_reel * 1000).toLocaleString('fr-FR', { dateStyle: 'short',
                      timeStyle: 'short' })} · ×{h.facteur} · {h.lance_par}
                    {' '}· {VERDICTS[h.verdict] || PHASES[h.statut] || h.statut}
                  </span>
                </button>
              ))}
            </div>
          )}
        </Panneau>

        <div className="banc-centre">
          {!choisi && !essai && (
            <EmptyState title="Choisissez un scénario">
              Chaque scénario décrit une panne, sa durée, son intensité et la solution attendue.
              L’aperçu montre la courbe exacte que le jumeau publiera ; après l’essai, le bilan
              confronte l’analyse de SASI à cette solution.
            </EmptyState>
          )}
          {choisi && !brouillon && <EnAttente hauteur={300} />}
          {brouillon && (
            <>
              <Panneau titre={brouillon.titre}
                complement={`${brouillon.id} · ${({ reference: 'référence', personnalise: 'variante',
                  ia: 'rédigé par l’IA' })[brouillon.origine] || ''}`}>
                <p>{brouillon.resume}</p>
                {brouillon.consigne && <p className="note">Consigne donnée à l’IA : « {brouillon.consigne} »</p>}
                <Parametres brouillon={brouillon} changer={setBrouillon} catalogue={accueil} />
                <div className="banc-actions">
                  <Button variant="secondary" onClick={recalculer}>Recalculer l’aperçu</Button>
                  <Button variant="secondary" disabled={!modifie || occupe} onClick={enregistrer}>
                    Enregistrer comme variante</Button>
                  {modifie && (
                    <Button variant="quiet" onClick={() => { setBrouillon(fiche); recalculer(); }}>
                      Annuler les modifications</Button>
                  )}
                </div>
              </Panneau>

              <Panneau titre="Aperçu : ce que le jumeau publiera"
                complement={apercu?.duree_reelle_s
                  ? `${brouillon.duree_min} min simulées` : undefined}>
                <Apercu apercu={apercu} debut={brouillon.debut}
                  essai={essaiDeCeScenario ? essai : null} />
              </Panneau>

              <Panneau titre="Solution de référence">
                <p><b>Niveau attendu :</b> {LEVEL_LABEL[brouillon.solution.niveau_attendu]
                  || brouillon.solution.niveau_attendu}
                  {brouillon.solution.detection_max_min !== null
                    && `, à détecter en ${brouillon.solution.detection_max_min} min au plus`}.</p>
                <p><b>Cause :</b> {brouillon.solution.cause}</p>
                <div className="h3">Actions attendues</div>
                <ol>{brouillon.solution.actions.map((a) => <li key={a}>{a}</li>)}</ol>
                {brouillon.solution.fausses_pistes.length > 0 && (
                  <>
                    <div className="h3">Fausses pistes</div>
                    <ul>{brouillon.solution.fausses_pistes.map((a) => <li key={a}>{a}</li>)}</ul>
                  </>
                )}
              </Panneau>

              <Panneau titre="Lancer l’essai">
                <div className="banc-champs">
                  <Field label="Accélération" hint={`≈ ${duree(dureeReelle)} de déroulement, plus une
                    minute environ de mise en route.`}>
                    <Select value={facteur} onChange={(e) => setFacteur(Number(e.target.value))}>
                      {[...new Set([...FACTEURS, fiche.facteur])].sort((a, b) => a - b).map((f) => (
                        <option key={f} value={f}>×{f}</option>))}
                    </Select>
                  </Field>
                </div>
                <p className="note">
                  Les mesures du scénario sont publiées sur le serveur de messages de ce site, et SASI
                  les analyse comme de vraies mesures : alertes, boîte noire et tableau de bord les
                  montrent. Pendant l’essai, SMS et WhatsApp sont écrits au journal au lieu d’être
                  envoyés. L’essai est refusé si d’autres mesures arrivent déjà sur le site.
                </p>
                <Button disabled={modifie || occupe || enCours || Boolean(apercu?.erreurs?.length)
                  || (accueil.mode && accueil.mode !== 'banc')}
                  title={modifie ? 'Enregistrez d’abord la variante' : ''} onClick={lancer}>
                  Lancer l’essai</Button>
                {modifie && <p className="sous">Enregistrez d’abord la variante pour la lancer.</p>}
              </Panneau>
            </>
          )}

          {essai && (
            <Panneau titre={`Bilan : ${essai.titre}`}
              complement={`${essai.id} · ${PHASES[essai.statut] || essai.statut}`}
              actions={enCours ? <Button size="sm" variant="secondary" onClick={arreter}>
                Arrêter</Button> : null}>
              {essai.erreur && (
                <StatusBanner kind="technique" title="Essai interrompu">{essai.erreur}</StatusBanner>
              )}
              {enCours && (
                <div className="banc-progression" role="progressbar" aria-valuemin={0}
                  aria-valuemax={100} aria-valuenow={Math.round(essai.progression * 100)}>
                  <span style={{ width: `${Math.round(essai.progression * 100)}%` }} />
                </div>
              )}
              {!essaiDeCeScenario && ficheEssai && essai.courbes && (
                <p className="note">Choisissez le scénario {essai.scenario} pour voir ses courbes.</p>
              )}
              <Bilan essai={essai} fiche={ficheEssai} aller={aller} />
            </Panneau>
          )}
        </div>
      </div>

      <Dialog open={Boolean(redaction?.ouvert)} title="Faire rédiger un scénario par l’IA"
        confirmLabel={demande ? 'Fermer' : 'Rédiger'}
        confirmDisabled={Boolean(demande && ['en_attente', 'en_cours'].includes(demande.statut))}
        onCancel={() => setRedaction(null)}
        onConfirm={() => {
          if (demande) { setRedaction(null); return; }
          D.genererScenario(redaction.consigne).then((d) => setRedaction((r) => ({ ...r, demande: d })))
            .catch((e) => setRedaction((r) => ({ ...r, demande: { statut: 'erreur', erreurs: [e.message] } })));
        }}>
        <Field label="Ce que vous voulez éprouver"
          hint="Par exemple : un échauffement lent de la chaudière vapeur pendant le brassage. Vide : l’IA choisit.">
          <Textarea value={redaction?.consigne || ''} disabled={Boolean(demande)} maxLength={600}
            onChange={(e) => setRedaction((r) => ({ ...r, consigne: e.target.value }))} />
        </Field>
        {demande?.statut === 'en_attente' && <p role="status">En attente du poste de l’IA…</p>}
        {demande?.statut === 'en_cours' && (
          <p role="status">Rédaction par l’IA du site : une à deux minutes. Le banc contrôlera
            ensuite le scénario et en calculera la physique.</p>
        )}
        {demande?.statut === 'pret' && <p role="status">Scénario prêt : {demande.fiche?.titre}.</p>}
        {demande?.statut === 'erreur' && (
          <StatusBanner kind="technique" title="Rédaction impossible">
            {(demande.erreurs || []).join(' ; ')}</StatusBanner>
        )}
        <p className="note">
          L’IA choisit l’équipement, la panne, sa gravité et la solution. Le banc calcule
          lui-même l’intensité, le niveau attendu et le délai de détection, d’après la physique
          du jumeau : l’IA n’écrit aucune température.
        </p>
      </Dialog>
    </div>
  );
}

export { enPoints, periodes };
