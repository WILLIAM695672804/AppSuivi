import React, { useState } from 'react';

import EnAttente from '../../composants/EnAttente.jsx';
import Panneau from '../../composants/Panneau.jsx';
import { Console } from '../../services/console.js';
import { ROLES } from '../../services/session.js';
import { Button, DataTable, Dialog, StatusBanner } from '../../systeme.js';
import { quand, useChargement } from './commun.js';

const FACTEUR = { totp: 'application', secours: 'code de secours' };

/** Qui est connecté, depuis où ; fermeture forcée d'une session. */
export default function Sessions() {
  const { valeur: sessions, erreur, recharger } = useChargement(Console.sessions);
  const [aFermer, setAFermer] = useState(null);
  const [message, setMessage] = useState(null);

  if (erreur) return <StatusBanner kind="technique" title="Sessions indisponibles">{erreur}</StatusBanner>;
  if (!sessions) return <EnAttente hauteur={200} libelle="Chargement des sessions…" />;

  return (
    <>
      <h1>Sessions ouvertes</h1>
      <Panneau titre="Sessions" complement={`${sessions.length} ouverte(s)`}
        actions={<Button variant="secondary" size="sm" onClick={recharger}>Actualiser</Button>}>
        <p className="note">
          Une session fermée ici l’est immédiatement : la personne doit se reconnecter. Les
          sessions vivent en mémoire du serveur ; un redémarrage les ferme toutes.
        </p>
        {message && <p className="note" role="status">{message}</p>}
        <DataTable rowKey="id" rows={sessions} columns={[
          { key: 'identifiant', label: 'Compte', width: 140,
            render: (s) => (s.courante ? <strong>{s.identifiant} (vous)</strong> : s.identifiant) },
          { key: 'role', label: 'Rôle', width: 170, render: (s) => ROLES[s.role]?.libelle || s.role },
          { key: 'adresse', label: 'Poste', width: 140, render: (s) => s.adresse || '—' },
          { key: 'second_facteur', label: 'Second facteur', width: 150,
            render: (s) => (s.etape === 'inscription' ? 'activation en cours'
              : FACTEUR[s.second_facteur] || '—') },
          { key: 'ouverte', label: 'Ouverte', width: 140, render: (s) => quand(s.ouverte) },
          { key: 'vue', label: 'Dernière activité', width: 140, render: (s) => quand(s.vue) },
          { key: 'expire', label: 'Expire au plus tard', width: 150, render: (s) => quand(s.expire) },
          { key: 'actions', label: '', width: 110, render: (s) => (s.courante ? null : (
            <Button variant="quiet" size="sm" onClick={() => setAFermer(s)}>Fermer</Button>
          )) },
        ]} />
      </Panneau>
      <Dialog open={Boolean(aFermer)} destructive confirmLabel="Fermer la session"
        title={`Fermer la session de « ${aFermer?.identifiant} » ?`}
        onCancel={() => setAFermer(null)}
        onConfirm={async () => {
          try {
            await Console.fermerSession(aFermer.id);
            setMessage(`Session de « ${aFermer.identifiant} » fermée.`);
          } catch (souci) {
            setMessage(souci.message);
          }
          setAFermer(null);
          recharger();
        }}>
        <p>Le travail en cours dans cette session non enregistré sera perdu.</p>
      </Dialog>
    </>
  );
}
