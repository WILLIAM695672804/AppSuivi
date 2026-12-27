import React, { useState } from 'react';

import EnAttente from '../../composants/EnAttente.jsx';
import Panneau from '../../composants/Panneau.jsx';
import { Console } from '../../services/console.js';
import { libelleAction } from '../../services/libellesAudit.js';
import { ROLES } from '../../services/session.js';
import {
  Button, DataTable, EmptyState, Field, StatCard, StatusBanner, Textarea,
} from '../../systeme.js';
import { octets, quand, useChargement } from './commun.js';

/** Ce qui demande une action, du plus grave au moins grave. */
function points(vue) {
  const liste = [];
  if (vue.double_authentification_active === false) {
    liste.push({ titre: 'Double authentification suspendue', section: 'reglages',
      texte: 'SASI_DOUBLE_AUTH=0 sur ce serveur : les comptes privilégiés se connectent avec '
        + 'leur seule phrase de passe. Acceptable en essai, jamais en production.' });
  }
  if (!vue.journal.intact) {
    liste.push({ titre: 'Journal d’audit altéré', section: 'audit',
      texte: `Rupture à l’entrée ${vue.journal.rupture?.n} : ${vue.journal.rupture?.motif}. `
        + 'Conservez une copie et comparez au dernier sceau recopié.' });
  }
  if (vue.comptes.privilegies_sans_double_auth.length) {
    liste.push({ titre: 'Comptes privilégiés sans double authentification', section: 'comptes',
      texte: `${vue.comptes.privilegies_sans_double_auth.join(', ')} : l’activation sera `
        + 'exigée à leur prochaine connexion.' });
  }
  if (vue.stockage.alerte) {
    liste.push({ titre: 'Stockage presque plein', section: 'sante',
      texte: `${Math.round(vue.stockage.part_occupee * 100)} % du disque des journaux est `
        + `occupé ; il reste ${octets(vue.stockage.libre_octets)}. Au-delà, les journaux `
        + 'cesseraient d’être écrits (IEC 62443-3-3 SR 2.9).' });
  }
  if (!vue.journal.cle) {
    liste.push({ titre: 'Journal d’audit sans clé de scellement', section: 'sante',
      texte: 'Sans AUDIT_CLE, qui détient le fichier peut recalculer toute la chaîne. '
        + 'Définissez AUDIT_CLE dans .env sur le serveur, puis redémarrez.' });
  }
  if (vue.revue.en_retard) {
    liste.push({ titre: 'Revue des comptes à faire', section: 'securite',
      texte: vue.revue.derniere
        ? `Dernière revue le ${quand(vue.revue.derniere.le)} ; périodicité : `
          + `${vue.revue.periodicite_j} jours.`
        : 'Aucune revue enregistrée (ISO 27001 A.5.18).' });
  }
  if (vue.comptes.inactifs.length) {
    liste.push({ titre: `${vue.comptes.inactifs.length} compte(s) inactif(s)`,
      section: 'comptes',
      texte: `${vue.comptes.inactifs.map((c) => c.identifiant).join(', ')} : à désactiver si `
        + 'la personne n’en a plus l’usage.' });
  }
  if (!vue.comptes.urgence.length) {
    liste.push({ titre: 'Aucun compte d’urgence', section: 'urgence',
      texte: 'Si votre téléphone et vos codes de secours sont perdus, seul l’accès au '
        + 'serveur permettra de rétablir l’accès.' });
  }
  return liste;
}

export default function VueSecurite({ aller }) {
  const { valeur: vue, erreur, recharger } = useChargement(Console.securite);
  const [remarque, setRemarque] = useState('');
  const [message, setMessage] = useState(null);

  if (erreur) return <StatusBanner kind="technique" title="Vue indisponible">{erreur}</StatusBanner>;
  if (!vue) return <EnAttente hauteur={240} libelle="Contrôles de sécurité…" />;

  const aTraiter = points(vue);
  const attester = async () => {
    setMessage(null);
    try {
      await Console.noterRevue(remarque);
      setRemarque('');
      setMessage('Revue enregistrée au journal d’audit.');
      recharger();
    } catch (souci) {
      setMessage(souci.message);
    }
  };

  return (
    <>
      <h1>Vue de sécurité</h1>
      <div className="compteurs">
        <StatCard label="Comptes actifs" value={vue.comptes.actifs}
          caption={`${vue.comptes.total} au total`} />
        <StatCard label="Comptes privilégiés" value={vue.comptes.privilegies}
          caption={vue.comptes.privilegies_sans_double_auth.length
            ? `${vue.comptes.privilegies_sans_double_auth.length} sans double authentification`
            : 'tous protégés par un second facteur'} />
        <StatCard label="Sessions ouvertes" value={vue.sessions.ouvertes}
          caption="sur ce serveur" />
        <StatCard label="Connexions refusées (24 h)" value={vue.connexions_24h.echecs}
          caption={`${vue.connexions_24h.reussies} réussie${vue.connexions_24h.reussies > 1 ? 's' : ''}`} />
      </div>

      <Panneau titre="À traiter" complement={aTraiter.length ? `${aTraiter.length} point(s)` : ''}>
        {aTraiter.length === 0 ? (
          <EmptyState title="Rien à signaler">
            Journal intact, comptes privilégiés protégés, revue à jour.
          </EmptyState>
        ) : (
          <ul className="liste-points">
            {aTraiter.map((p) => (
              <li key={p.titre} className="point-securite">
                <div>
                  <strong>{p.titre}</strong>
                  <p className="note">{p.texte}</p>
                </div>
                {p.section !== 'securite' && (
                  <Button variant="secondary" size="sm" onClick={() => aller(p.section)}>
                    Ouvrir
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
      </Panneau>

      <div className="deux-colonnes">
        <div>
          <Panneau titre="Événements de sécurité récents">
            {vue.evenements_securite.length === 0 ? (
              <p className="note">Aucun événement de sécurité.</p>
            ) : (
              <DataTable rowKey="n" rows={vue.evenements_securite} columns={[
                { key: 'horodatage', label: 'Quand', width: 150, render: (e) => quand(e.horodatage) },
                { key: 'action', label: 'Événement', render: (e) => libelleAction(e.action) },
                { key: 'details', label: 'Détail',
                  render: (e) => <span className="cellule-raison">{e.details?.message}</span> },
              ]} />
            )}
          </Panneau>
          <Panneau titre="Comptes par rôle">
            <dl className="proprietes">
              {Object.entries(vue.comptes.par_role).map(([role, nombre]) => (
                <React.Fragment key={role}>
                  <dt>{ROLES[role]?.libelle || role}</dt><dd>{nombre}</dd>
                </React.Fragment>
              ))}
            </dl>
          </Panneau>
        </div>
        <div>
          <Panneau titre="Revue des comptes">
            <p className="note">
              Au moins tous les {vue.revue.periodicite_j} jours : vérifier que chaque compte
              correspond à une personne en poste, avec le rôle juste (ISO 27001 A.5.18, A.8.2).
            </p>
            <p>
              {vue.revue.derniere
                ? <>Dernière revue : <strong>{quand(vue.revue.derniere.le)}</strong> par
                  {' '}{vue.revue.derniere.par}
                  {vue.revue.derniere.remarque ? ` — « ${vue.revue.derniere.remarque} »` : ''}.</>
                : <strong>Aucune revue enregistrée.</strong>}
            </p>
            <Field label="Remarque (facultative)"
              hint="Par exemple : « deux comptes désactivés, rôles vérifiés »">
              <Textarea rows={2} value={remarque} maxLength={500}
                onChange={(e) => setRemarque(e.target.value)} />
            </Field>
            <div className="boutons-ligne">
              <Button variant="primary" size="sm" onClick={attester}>
                J’atteste avoir revu les comptes
              </Button>
            </div>
            {message && <p className="note" role="status">{message}</p>}
          </Panneau>
          <Panneau titre="Journal d’audit">
            <dl className="proprietes">
              <dt>Intégrité</dt><dd>{vue.journal.intact ? 'intact' : 'ALTÉRÉ'}</dd>
              <dt>Entrées</dt><dd>{vue.journal.entrees}</dd>
              <dt>Clé de scellement</dt><dd>{vue.journal.cle ? 'présente' : 'absente'}</dd>
              <dt>Taille</dt><dd>{octets(vue.stockage.fichiers.audit)}</dd>
            </dl>
          </Panneau>
        </div>
      </div>
    </>
  );
}
