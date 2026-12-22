import React, { useState } from 'react';

import EnAttente from '../../composants/EnAttente.jsx';
import Panneau from '../../composants/Panneau.jsx';
import { Console } from '../../services/console.js';
import { ACTIONS_SENSIBLES, LIBELLES_AUDIT, libelleAction } from '../../services/libellesAudit.js';
import { Button, DataTable, Field, Select, StatusBanner } from '../../systeme.js';
import { quand, useChargement } from './commun.js';

function Sceau({ sceau }) {
  const texte = `n=${sceau.entrees} · empreinte=${sceau.derniere_empreinte} · clé=${
    sceau.cle ? 'oui' : 'non'} · le=${sceau.le}`;
  return (
    <div className="sceau-copie">
      <input className="sasi-input" readOnly value={texte} aria-label="Sceau à recopier"
        onFocus={(e) => e.target.select()} />
      <Button variant="secondary" size="sm"
        onClick={() => navigator.clipboard?.writeText(texte)}>Copier</Button>
    </div>
  );
}

/**
 * Journal d'audit, en lecture seule : personne, pas même le super-administrateur,
 * ne peut y écrire ni l'effacer depuis l'application (NIST 800-53 AU-9).
 */
export default function JournalAudit() {
  const [filtres, setFiltres] = useState({ utilisateur: '', action: '', nombre: 300 });
  const { valeur: entrees, erreur, recharger } = useChargement(
    () => Console.audit(filtres), [filtres.utilisateur, filtres.action, filtres.nombre]);
  const { valeur: comptes } = useChargement(Console.utilisateurs);
  const [bilan, setBilan] = useState(null);
  const [sceau, setSceau] = useState(null);
  const [message, setMessage] = useState(null);

  const verifier = () => Console.verifierAudit().then(setBilan)
    .catch((souci) => setMessage(souci.message));
  const exporter = () => Console.exporterAudit().then((s) => {
    setSceau(s);
    setMessage('Journal téléchargé. Conservez le fichier et son sceau hors du serveur.');
  }).catch((souci) => setMessage(souci.message));

  return (
    <>
      <h1>Journal d’audit</h1>
      <Panneau titre="Intégrité et copie">
        <p className="note">
          Chaque entrée scelle la précédente. La vérification recalcule toute la chaîne ;
          le sceau, recopié hors du serveur, rend aussi décelable un journal raccourci.
          Consulter ou exporter le journal est soi-même journalisé.
        </p>
        <div className="boutons-ligne">
          <Button variant="secondary" size="sm" onClick={verifier}>Vérifier la chaîne</Button>
          <Button variant="secondary" size="sm" onClick={exporter}>Exporter le journal</Button>
        </div>
        {message && <p className="note" role="status">{message}</p>}
        {bilan && (bilan.intact ? (
          <p role="status"><strong>Journal intact</strong> : {bilan.entrees} entrées vérifiées
            {bilan.sceau?.cle ? ', scellées par clé.' : ', sans clé de scellement.'}</p>
        ) : (
          <StatusBanner kind="technique" title="Journal altéré">
            Entrée {bilan.rupture?.n} : {bilan.rupture?.motif}.
          </StatusBanner>
        ))}
        {(sceau || bilan?.sceau) && (
          <Sceau sceau={sceau || bilan.sceau} />
        )}
      </Panneau>

      <Panneau titre="Entrées" complement={entrees ? `${entrees.length} affichée(s)` : ''}>
        <div className="formulaire-ligne">
          <Field label="Compte">
            <Select value={filtres.utilisateur}
              onChange={(e) => setFiltres({ ...filtres, utilisateur: e.target.value })}>
              <option value="">Tous</option>
              <option value="console">console (ligne de commande)</option>
              {(comptes || []).map((c) => (
                <option key={c.identifiant} value={c.identifiant}>{c.identifiant}</option>
              ))}
            </Select>
          </Field>
          <Field label="Action">
            <Select value={filtres.action}
              onChange={(e) => setFiltres({ ...filtres, action: e.target.value })}>
              <option value="">Toutes</option>
              {Object.entries(LIBELLES_AUDIT).map(([clef, libelle]) => (
                <option key={clef} value={clef}>{libelle}</option>
              ))}
            </Select>
          </Field>
          <Field label="Nombre">
            <Select value={String(filtres.nombre)}
              onChange={(e) => setFiltres({ ...filtres, nombre: Number(e.target.value) })}>
              {[100, 300, 1000, 2000].map((n) => <option key={n} value={n}>{n}</option>)}
            </Select>
          </Field>
        </div>
        <div className="boutons-ligne">
          <Button variant="quiet" size="sm" onClick={recharger}>Actualiser</Button>
        </div>
        {erreur && <p className="note" role="alert">{erreur}</p>}
        {!entrees ? <EnAttente hauteur={160} libelle="Lecture du journal…" /> : (
          <DataTable rowKey="n" rows={entrees} columns={[
            { key: 'n', label: 'N°', width: 70, numeric: true, align: 'right' },
            { key: 'horodatage', label: 'Quand', width: 150, render: (e) => quand(e.horodatage) },
            { key: 'utilisateur', label: 'Compte', width: 120, render: (e) => e.utilisateur || '—' },
            { key: 'action', label: 'Action', render: (e) => (
              <span className={ACTIONS_SENSIBLES.has(e.action) ? 'action-sensible' : undefined}>
                {libelleAction(e.action)}
              </span>) },
            { key: 'cible', label: 'Cible', render: (e) => (
              <span className="cellule-raison">{e.details?.message || e.cible || '—'}</span>) },
            { key: 'reussi', label: 'Résultat', width: 100,
              render: (e) => (e.reussi ? 'accepté' : 'refusé') },
            { key: 'adresse', label: 'Poste', width: 130, render: (e) => e.adresse || '—' },
          ]} />
        )}
      </Panneau>
    </>
  );
}
