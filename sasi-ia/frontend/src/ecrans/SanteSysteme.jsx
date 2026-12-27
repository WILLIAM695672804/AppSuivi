import React, { useEffect, useState } from 'react';

import Panneau from '../composants/Panneau.jsx';
import { useDonnees } from '../services/donnees.jsx';
import { depuis } from '../services/format.js';
import { DataTable, EmptyState, StatusBanner } from '../systeme.js';

const RAFRAICHISSEMENT_MS = 15000;

const MESSAGERIE = {
  journal: 'Mode journal : les messages sont écrits, aucun ne part',
  orange: 'SMS par l’API d’Orange Cameroun',
  http: 'SMS par un agrégateur',
  gammu: 'SMS par modem local',
};

/** Les étapes de la chaîne, de la mesure au message, chacune bonne ou en défaut. */
export function etapesChaine(s) {
  const camerasEnService = s.cameras.filter((c) => c.etat !== 'muette').length;
  const muettes = s.cameras.filter((c) => c.etat === 'muette').map((c) => c.id);
  const version = s.modele_en_service?.version || s.modele_en_service;
  return [
    { nom: 'Caméras', detail: `${camerasEnService} sur ${s.cameras.length} mesurent`,
      valeur: muettes.length ? `${muettes.join(', ')} muette${muettes.length > 1 ? 's' : ''}` : 'toutes en service',
      ok: muettes.length === 0 },
    { nom: 'Mesures', detail: 'reçues depuis moins de 2 minutes',
      valeur: `${s.equipements_recents} / ${s.equipements_total} équipements`,
      ok: s.equipements_recents === s.equipements_total },
    { nom: 'Serveur de messages', detail: s.serveur_de_messages ? 'relié' : 'coupé',
      valeur: s.serveur_de_messages ? 'en service' : 'à rétablir', ok: s.serveur_de_messages },
    { nom: 'IA', detail: version ? `modèle ${version}` : 'aucun modèle en service',
      valeur: version ? 'en service' : 'seuils fixes seuls', ok: Boolean(version) },
    { nom: 'Moteur prédictif', detail: 'risque de départ de feu (SFPP)',
      valeur: s.sfpp_actif ? 'actif' : 'inactif sur ce site', ok: true, neutre: !s.sfpp_actif },
    { nom: 'Messages', detail: s.whatsapp ? 'SMS et WhatsApp' : 'SMS',
      valeur: s.messages === 'journal' ? 'mode journal' : 'envois réels', ok: s.messages !== 'journal' },
  ];
}

/** Santé du système, vue des équipes : la surveillance est-elle elle-même surveillée ? */
export default function SanteSysteme({ aller }) {
  const D = useDonnees();
  const [sante, setSante] = useState(undefined);
  const [erreur, setErreur] = useState(null);

  useEffect(() => {
    let vivant = true;
    const charger = () => D.santeExploitation?.()
      .then((s) => { if (vivant) { setSante(s); setErreur(null); } })
      .catch((souci) => vivant && setErreur(souci.message || String(souci)));
    charger();
    const minuteur = setInterval(charger, RAFRAICHISSEMENT_MS);
    return () => { vivant = false; clearInterval(minuteur); };
  }, []);

  const titre = (
    <div className="titre">
      <h1>Santé du système</h1>
      <span className="sous">La surveillance est-elle elle-même surveillée ?</span>
      <div className="fin">
        <button type="button" className="lien" onClick={() => aller?.('perimetre')}>
          Périmètre de surveillance
        </button>
      </div>
    </div>
  );

  if (erreur) {
    return <div className="ecran">{titre}<StatusBanner kind="technique" title="État indisponible">{erreur}</StatusBanner></div>;
  }
  if (sante === undefined) return <div className="ecran">{titre}<p className="note">Chargement…</p></div>;
  if (!sante) {
    return (
      <div className="ecran">{titre}
        <EmptyState title="Serveur nécessaire" tone="neutral">
          L’état de la chaîne de surveillance n’est connu que du serveur de l’application.
        </EmptyState>
      </div>
    );
  }

  const etapes = etapesChaine(sante);
  const enDefaut = etapes.filter((e) => !e.ok);

  return (
    <div className="ecran">
      {titre}
      {enDefaut.length > 0 && (
        <StatusBanner kind="technique" title={`${enDefaut.length} point${enDefaut.length > 1 ? 's' : ''} à vérifier`}>
          {enDefaut.map((e) => `${e.nom} : ${e.valeur}`).join(' · ')}
        </StatusBanner>
      )}
      <Panneau titre="De la mesure au message"
        complement={sante.derniere_mesure
          ? `dernière mesure reçue ${depuis(sante.derniere_mesure * 1000, sante.maintenant * 1000)}`
          : 'aucune mesure reçue depuis le démarrage'}>
        <div className="chaine">
          {etapes.map((e) => (
            <div key={e.nom} className={`zone${e.ok ? '' : ' technique'}${e.neutre ? ' neutre' : ''}`}>
              <b>{e.nom}</b>
              <span className="petit">{e.detail}</span>
              <span className="mono">{e.valeur}</span>
            </div>
          ))}
        </div>
      </Panneau>
      <div className="grille-auto">
        <Panneau titre="Boîtier du site">
          <p>
            Il continue de détecter et d’alerter sans Internet : chaque mesure est écrite dans
            sa file avant d’être transmise, puis rattrapée dans l’ordre au retour de la liaison.
          </p>
          <dl className="proprietes texte">
            <dt>Capacité de la file</dt><dd className="mono">500 000 messages, environ 3 jours</dd>
            <dt>Jugement local</dt><dd>modèles de l’IA s’ils sont installés, sinon seuils fixes</dd>
            <dt>État</dt><dd>non transmis à ce serveur</dd>
          </dl>
        </Panneau>
        <Panneau titre="Alarme vocale sur place">
          <p>Annonce en français puis en anglais, déclenchée par le boîtier, sans Internet.</p>
          <dl className="proprietes texte">
            <dt>Urgence</dt><dd>immédiate, sirène, toutes les 2 min</dd>
            <dt>Inspection</dt><dd>toutes les 10 min</dd>
            <dt>Fin d’alerte</dt><dd>une annonce, sirène coupée</dd>
          </dl>
        </Panneau>
        <Panneau titre="Messages et protection">
          <dl className="proprietes texte">
            <dt>SMS</dt><dd>{MESSAGERIE[sante.messages] || sante.messages}</dd>
            <dt>WhatsApp</dt><dd>{sante.whatsapp ? 'configuré, image thermique jointe' : 'non configuré'}</dd>
            <dt>Base de données</dt><dd>{sante.base_de_donnees ? 'reliée' : 'absente : historique en mémoire seulement'}</dd>
          </dl>
          <p className="note">Une urgence sur seuil fixe passe toujours, même en sommeil ou sous permis de feu.</p>
        </Panneau>
      </div>
      <Panneau titre="Caméras">
        <DataTable rowKey="id" dense rows={sante.cameras}
          columns={[
            { key: 'id', label: 'Caméra', width: 130, render: (c) => <span className="mono">{c.id}</span> },
            { key: 'zone', label: 'Zone', render: (c) => D.zones?.[c.zone] || c.zone || '—' },
            { key: 'equipements', label: 'Équipements', width: 130, align: 'right' },
            { key: 'contours', label: 'Contours tracés', width: 150, align: 'right' },
            { key: 'etat', label: 'État', width: 160,
              render: (c) => (c.etat === 'muette' ? <span className="etat tech">Muette</span> : 'En service') },
          ]} />
      </Panneau>
      {sante.alertes_techniques?.length > 0 && (
        <p className="note">
          {sante.alertes_techniques.length} alerte{sante.alertes_techniques.length > 1 ? 's' : ''} technique
          {sante.alertes_techniques.length > 1 ? 's' : ''} récente{sante.alertes_techniques.length > 1 ? 's' : ''} :
          le détail est dans l’administration, onglet « Alertes techniques ».
        </p>
      )}
    </div>
  );
}
