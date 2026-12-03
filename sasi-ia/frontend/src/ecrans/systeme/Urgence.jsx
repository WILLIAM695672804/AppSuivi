import React from 'react';

import EnAttente from '../../composants/EnAttente.jsx';
import Panneau from '../../composants/Panneau.jsx';
import { Console } from '../../services/console.js';
import { DataTable, EmptyState, StatusBanner } from '../../systeme.js';
import { quand, useChargement } from './commun.js';

/**
 * Accès d'urgence (« bris de glace ») : un super-administrateur de réserve, sans
 * application d'authentification, dont les codes de secours dorment sous scellés.
 * Chaque usage alerte les super-administrateurs (bonnes pratiques AWS, Microsoft).
 */
export default function Urgence() {
  const { valeur: vue, erreur } = useChargement(Console.securite);

  if (erreur) return <StatusBanner kind="technique" title="Vue indisponible">{erreur}</StatusBanner>;
  if (!vue) return <EnAttente hauteur={200} libelle="Chargement…" />;
  const comptes = vue.comptes.urgence;

  return (
    <>
      <h1>Accès d’urgence</h1>
      <Panneau titre="Comptes d’urgence">
        {comptes.length === 0 ? (
          <EmptyState title="Aucun compte d’urgence" tone="neutral">
            Créez-en un sur le serveur, puis imprimez ses codes et scellez-les.
          </EmptyState>
        ) : (
          <DataTable rowKey="identifiant" rows={comptes} columns={[
            { key: 'identifiant', label: 'Compte' },
            { key: 'actif', label: 'État', render: (c) => (c.actif ? 'actif' : 'désactivé') },
            { key: 'codes_secours_restants', label: 'Codes restants', numeric: true,
              render: (c) => (c.codes_secours_restants < 3
                ? <strong>{c.codes_secours_restants}</strong> : c.codes_secours_restants) },
            { key: 'derniere_connexion', label: 'Dernier usage',
              render: (c) => (c.derniere_connexion ? quand(c.derniere_connexion) : 'jamais') },
          ]} />
        )}
      </Panneau>
      <div className="deux-colonnes">
        <Panneau titre="Mise en place">
          <ol className="etapes">
            <li>Sur le serveur :<br />
              <code>{'./venv/bin/python outils/comptes.py creer urgence --nom "Bris de glace" '
                + '--role superadmin --urgence'}</code></li>
            <li>Choisir une longue phrase de passe ; l’écrire avec les dix codes affichés.</li>
            <li>Mettre le tout sous enveloppe scellée, signée sur le rabat, dans un coffre
              distinct de celui de vos propres codes.</li>
            <li>Noter dans le cahier : date, lieu de l’enveloppe, témoin.</li>
          </ol>
        </Panneau>
        <Panneau titre="Après chaque usage">
          <ol className="etapes">
            <li>Vérifier au journal d’audit ce qui a été fait avec ce compte.</li>
            <li>Régénérer les codes : <code>outils/comptes.py codes urgence</code>, puis
              changer la phrase : <code>outils/comptes.py phrase urgence</code>.</li>
            <li>Sceller une nouvelle enveloppe et détruire l’ancienne.</li>
          </ol>
          <p className="note">Chaque connexion de ce compte déclenche une alerte de sécurité
            et, si votre numéro est renseigné, un SMS.</p>
        </Panneau>
      </div>
    </>
  );
}
