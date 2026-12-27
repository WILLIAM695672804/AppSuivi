import React, { useCallback, useEffect, useState } from 'react';

import Panneau from '../../composants/Panneau.jsx';
import { useDonnees } from '../../services/donnees.jsx';
import { Button, Dialog, StatusBanner } from '../../systeme.js';

const CHOIX = [
  ['banc', 'Banc d’essai',
    'Le serveur joue lui-même les scénarios (menu Piloter › Banc d’essai). Aucun poste n’est nécessaire.'],
  ['blender', 'Présentation avec Blender',
    'Le jumeau Blender d’un poste envoie ses mesures par la passerelle ; la maquette prend la couleur de l’avis de SASI. Pour les visioconférences.'],
  ['aucun', 'Désactivé', 'Aucune mesure d’essai n’est acceptée.'],
];
const EFFACE = ['alertes et leur historique', 'mesures et niveaux en cours', 'boîte noire',
  'bilans du banc d’essai', 'retours du terrain, étiquettes C0 à C4 et questions de l’IA',
  'bons d’intervention', 'captures thermiques et rapports d’incident'];
const GARDE = ['comptes et réglages', 'modèle de l’IA', 'scénarios et variantes enregistrés',
  'zones des caméras', 'suspensions en cours (permis de feu, maintenance)',
  'discussions avec l’IA', 'journal d’audit (il ne s’efface jamais)'];

function depuis(secondes) {
  if (!secondes) return 'jamais';
  const ecart = Math.max(0, Date.now() / 1000 - secondes);
  if (ecart < 60) return `il y a ${Math.round(ecart)} s`;
  return new Date(secondes * 1000).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' });
}

/**
 * Essais et présentation : d'où viennent les mesures d'essai (un seul mode à la
 * fois), état de la passerelle du jumeau Blender, remise à zéro des données d'essai.
 */
export default function EssaisPresentation() {
  const D = useDonnees();
  const [mode, setMode] = useState(null);
  const [passerelle, setPasserelle] = useState(null);
  const [erreur, setErreur] = useState(null);
  const [confirmer, setConfirmer] = useState(false);
  const [bilan, setBilan] = useState(null);
  const [occupe, setOccupe] = useState(false);

  const lire = useCallback(() => Promise.all([D.modeEssai(), D.passerelleEssai()])
    .then(([m, p]) => { setMode(m); setPasserelle(p); })
    .catch((e) => setErreur(e.message)), [D]);

  useEffect(() => {
    lire();
    const minuteur = setInterval(lire, 4000);
    return () => clearInterval(minuteur);
  }, [lire]);

  if (D.mode !== 'serveur') {
    return <p className="note">Disponible seulement avec le serveur.</p>;
  }
  if (!mode) return <p className="note">Lecture…</p>;

  const choisir = (nouveau) => {
    setOccupe(true); setErreur(null);
    D.changerModeEssai(nouveau).then(setMode).catch((e) => setErreur(e.message))
      .finally(() => setOccupe(false));
  };
  const remettre = () => {
    setConfirmer(false); setOccupe(true); setErreur(null);
    D.reinitialiserEssais().then((r) => { setBilan(r); lire(); })
      .catch((e) => setErreur(e.message)).finally(() => setOccupe(false));
  };
  const adresse = typeof window !== 'undefined' ? window.location.origin : '';
  const services = bilan ? Object.entries(bilan.services || {}) : [];

  return (
    <div className="st8">
      {erreur && (
        <StatusBanner kind="technique" title="Action impossible" actionLabel="Fermer"
          onAction={() => setErreur(null)}>{erreur}</StatusBanner>
      )}
      {mode.impose && (
        <StatusBanner kind="maintenance" title="Essais désactivés sur ce serveur">
          SASI_BANC_ESSAI=0 : le site est en exploitation réelle.
        </StatusBanner>
      )}

      <Panneau titre="Source des mesures d’essai"
        complement={mode.en_direct ? 'en cours' : undefined}>
        <p className="note">Un seul mode à la fois : le changer est refusé tant qu’un essai ou une
          présentation envoie des mesures.</p>
        <div className="essais-modes" role="radiogroup" aria-label="Mode d’essai">
          {CHOIX.map(([clef, titre, texte]) => (
            <button key={clef} type="button" role="radio" aria-checked={mode.mode === clef}
              className={`essais-mode${mode.mode === clef ? ' sel' : ''}`}
              disabled={occupe || mode.impose || mode.mode === clef}
              onClick={() => choisir(clef)}>
              <b>{titre}</b>
              <span className="sous">{texte}</span>
              {mode.mode === clef && <span className="essais-actif">Mode actif</span>}
            </button>
          ))}
        </div>
        {mode.par && (
          <p className="sous">Choisi par {mode.par}, {depuis(mode.le)}.</p>
        )}
      </Panneau>

      <Panneau titre="Présentation avec le jumeau Blender">
        {passerelle && !passerelle.configuree && (
          <StatusBanner kind="technique" title="Passerelle non configurée">
            SASI_PASSERELLE_JETON est vide sur ce serveur : relancez outils/regler.sh.
          </StatusBanner>
        )}
        {passerelle && (
          <p>
            <b>Passerelle : {passerelle.active ? 'reliée' : 'muette'}.</b>
            {' '}Dernier message {depuis(passerelle.vu_le)} ; {passerelle.recus} reçu(s)
            {passerelle.refuses ? `, ${passerelle.refuses} refusé(s)` : ''}.
            {passerelle.scenario && ` Scénario en cours : ${passerelle.scenario}.`}
          </p>
        )}
        <ol className="etapes">
          <li>Choisissez ci-dessus « Présentation avec Blender ».</li>
          <li>Sur le poste qui présente, renseignez <code>jumeau_blender/passerelle.env</code> :
            {' '}<code>SASI_SERVEUR={adresse}</code> et le jeton de la passerelle, donné par
            {' '}<code>outils/regler.sh</code> sur le serveur.</li>
          <li>Lancez <code>jumeau_blender/presenter.bash</code> : la passerelle démarre et Blender
            s’ouvre.</li>
          <li>Dans Blender : touche N, onglet SASI, un scénario, « Lancer le scénario ».</li>
          <li>Dans la visioconférence, partagez Blender et cette application : l’auditoire voit
            la maquette chauffer et SASI réagir en ligne.</li>
        </ol>
        <p className="note">SMS et WhatsApp sont retenus pendant le scénario. Fin de la
          présentation : <code>jumeau_blender/presenter.bash arreter</code>.</p>
      </Panneau>

      <Panneau titre="Remise à zéro des données d’essai">
        <div className="essais-listes">
          <div><div className="h3">Effacé</div><ul>{EFFACE.map((e) => <li key={e}>{e}</li>)}</ul></div>
          <div><div className="h3">Gardé</div><ul>{GARDE.map((e) => <li key={e}>{e}</li>)}</ul></div>
        </div>
        <p className="note">Une copie des fichiers effacés est rangée sur le serveur, dans
          journaux/remises_a_zero/. Les tables de la base de données, elles, sont vidées sans copie.
          Votre phrase de passe vous sera demandée.</p>
        <Button variant="secondary" disabled={occupe || mode.en_direct}
          title={mode.en_direct ? 'Un essai ou une présentation est en cours' : ''}
          onClick={() => setConfirmer(true)}>Remettre à zéro les données d’essai</Button>
        {bilan && (
          <StatusBanner kind="apprentissage" title="Données d’essai effacées"
            actionLabel="Fermer" onAction={() => setBilan(null)}>
            {bilan.effaces.length ? `Effacé : ${bilan.effaces.join(', ')}.` : 'Aucun fichier à effacer.'}
            {bilan.copie && ` Copie : ${bilan.copie}.`}
            {' '}Base de données : {bilan.base === 'videe' ? 'vidée' : bilan.base === 'absente'
              ? 'aucune' : `erreur (${bilan.base})`}.
            {services.length > 0 && ` Services remis à zéro : ${services.map(([s, ok]) =>
              `${s} ${ok ? '✓' : '✗ (sans réponse : redémarrez-le)'}`).join(', ')}.`}
          </StatusBanner>
        )}
      </Panneau>

      <Dialog open={confirmer} title="Remettre à zéro les données d’essai ?"
        confirmLabel="Tout effacer" destructive onCancel={() => setConfirmer(false)}
        onConfirm={remettre}>
        <p>Alertes, mesures, boîte noire, bilans, retours du terrain, étiquettes, questions de
          l’IA, bons d’intervention et captures seront effacés. Les fichiers sont copiés avant ;
          la base de données, s’il y en a une, est vidée sans copie.</p>
      </Dialog>
    </div>
  );
}
