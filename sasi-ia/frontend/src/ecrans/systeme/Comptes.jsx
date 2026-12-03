import React, { useState } from 'react';

import EnAttente from '../../composants/EnAttente.jsx';
import Panneau from '../../composants/Panneau.jsx';
import { Console } from '../../services/console.js';
import { ROLES } from '../../services/session.js';
import {
  Button, Checkbox, DataTable, Dialog, Field, Select, StatusBanner, TextInput,
} from '../../systeme.js';
import { quand, useChargement } from './commun.js';

const LONGUEUR_MINIMALE = 15;
const NOUVEAU = { identifiant: '', nom: '', role: 'technicien', telephone: '', phrase: '' };
// Le super-administrateur ne se crée qu'en ligne de commande, sur le serveur.
const ROLES_CREABLES = Object.entries(ROLES).filter(([clef]) => clef !== 'superadmin');

function SecondFacteur({ compte }) {
  if (compte.urgence) return `codes de secours : ${compte.codes_secours_restants}`;
  if (compte.double_authentification) {
    return `active (${compte.codes_secours_restants} codes de secours)`;
  }
  return compte.privilegie ? <strong>à activer</strong> : 'facultative';
}

/**
 * Comptes et rôles. Le super-administrateur crée les administrateurs et tous les
 * autres comptes ; il ne peut ni créer ni modifier un super-administrateur ici.
 */
export default function Comptes({ session }) {
  const { valeur: comptes, erreur, recharger } = useChargement(Console.utilisateurs);
  const [message, setMessage] = useState(null);
  const [nouveau, setNouveau] = useState(null);
  const [modifie, setModifie] = useState(null);
  const [phrase, setPhrase] = useState(null);
  const [aReinitialiser, setAReinitialiser] = useState(null);

  const executer = async (operation, succes) => {
    setMessage(null);
    try {
      await operation();
      await recharger();
      if (succes) setMessage(succes);
      return true;
    } catch (souci) {
      setMessage(souci.message || String(souci));
      return false;
    }
  };

  if (erreur) return <StatusBanner kind="technique" title="Comptes indisponibles">{erreur}</StatusBanner>;
  if (!comptes) return <EnAttente hauteur={240} libelle="Chargement des comptes…" />;

  const protege = (c) => c.role === 'superadmin' || c.identifiant === session.identifiant;

  return (
    <>
      <h1>Comptes et rôles</h1>
      <Panneau titre="Comptes" complement={`${comptes.length} comptes`}
        actions={<Button variant="primary" size="sm"
          onClick={() => setNouveau({ ...NOUVEAU })}>Créer un compte</Button>}>
        <p className="note">
          Les comptes privilégiés (administrateur, super-administrateur) doivent activer la
          double authentification à leur première connexion. Un super-administrateur se
          crée sur le serveur : <code>./venv/bin/python outils/comptes.py creer … --role
          superadmin</code>.
        </p>
        {message && <p className="note" role="status">{message}</p>}
        <DataTable rowKey="identifiant" rows={comptes} columns={[
          { key: 'identifiant', label: 'Identifiant', width: 150 },
          { key: 'nom', label: 'Nom' },
          { key: 'role', label: 'Rôle', width: 170,
            render: (c) => `${ROLES[c.role]?.libelle || c.role}${c.urgence ? ' · urgence' : ''}` },
          { key: 'actif', label: 'État', width: 100,
            render: (c) => (c.actif ? 'actif' : 'désactivé') },
          { key: 'double_authentification', label: 'Second facteur', width: 210,
            render: (c) => <SecondFacteur compte={c} /> },
          { key: 'derniere_connexion', label: 'Dernière connexion', width: 150,
            render: (c) => quand(c.derniere_connexion) },
          { key: 'actions', label: '', width: 330, render: (c) => (protege(c) ? (
            <span className="cellule-douce">
              {c.identifiant === session.identifiant ? 'votre compte' : 'en ligne de commande'}
            </span>
          ) : (
            <span className="cellule-actions">
              <Button variant="quiet" size="sm" onClick={() => setModifie({ ...c })}>Modifier</Button>
              <Button variant="quiet" size="sm" onClick={() => setPhrase({ compte: c, phrase: '' })}>
                Phrase
              </Button>
              {c.double_authentification && (
                <Button variant="quiet" size="sm" onClick={() => setAReinitialiser(c)}>
                  Second facteur
                </Button>
              )}
            </span>
          )) },
        ]} />
      </Panneau>

      <Dialog open={Boolean(nouveau)} title="Créer un compte" confirmLabel="Créer"
        confirmDisabled={!nouveau?.identifiant || !nouveau?.nom
          || (nouveau?.phrase || '').length < LONGUEUR_MINIMALE}
        onCancel={() => setNouveau(null)}
        onConfirm={async () => {
          if (await executer(() => Console.creerUtilisateur(nouveau),
            `Compte « ${nouveau.identifiant} » créé.`)) setNouveau(null);
        }}>
        {nouveau && (
          <>
            <Field label="Identifiant" required hint="minuscules, chiffres, « . _ - »">
              <TextInput value={nouveau.identifiant} autoComplete="off"
                onChange={(e) => setNouveau({ ...nouveau, identifiant: e.target.value })} />
            </Field>
            <Field label="Nom affiché" required>
              <TextInput value={nouveau.nom}
                onChange={(e) => setNouveau({ ...nouveau, nom: e.target.value })} />
            </Field>
            <Field label="Rôle" required>
              <Select value={nouveau.role}
                onChange={(e) => setNouveau({ ...nouveau, role: e.target.value })}>
                {ROLES_CREABLES.map(([clef, r]) => (
                  <option key={clef} value={clef}>{r.libelle}</option>
                ))}
              </Select>
            </Field>
            <Field label="Téléphone" hint="pour les alertes ; facultatif">
              <TextInput value={nouveau.telephone} inputMode="tel"
                onChange={(e) => setNouveau({ ...nouveau, telephone: e.target.value })} />
            </Field>
            <Field label="Phrase de passe provisoire" required
              hint={`${LONGUEUR_MINIMALE} caractères au moins ; à transmettre de vive voix.`}>
              <TextInput type="password" autoComplete="new-password" value={nouveau.phrase}
                onChange={(e) => setNouveau({ ...nouveau, phrase: e.target.value })} />
            </Field>
          </>
        )}
      </Dialog>

      <Dialog open={Boolean(modifie)} title={`Modifier « ${modifie?.identifiant} »`}
        confirmLabel="Enregistrer" onCancel={() => setModifie(null)}
        onConfirm={async () => {
          if (await executer(() => Console.modifierUtilisateur(modifie.identifiant, {
            nom: modifie.nom, role: modifie.role, telephone: modifie.telephone || '',
            actif: Boolean(modifie.actif) }), 'Compte modifié ; ses sessions sont fermées.')) {
            setModifie(null);
          }
        }}>
        {modifie && (
          <>
            <Field label="Nom affiché" required>
              <TextInput value={modifie.nom}
                onChange={(e) => setModifie({ ...modifie, nom: e.target.value })} />
            </Field>
            <Field label="Rôle" required>
              <Select value={modifie.role}
                onChange={(e) => setModifie({ ...modifie, role: e.target.value })}>
                {ROLES_CREABLES.map(([clef, r]) => (
                  <option key={clef} value={clef}>{r.libelle}</option>
                ))}
              </Select>
            </Field>
            <Field label="Téléphone">
              <TextInput value={modifie.telephone || ''} inputMode="tel"
                onChange={(e) => setModifie({ ...modifie, telephone: e.target.value })} />
            </Field>
            <Checkbox label="Compte actif" checked={Boolean(modifie.actif)}
              onChange={(e) => setModifie({ ...modifie, actif: e.target.checked })} />
          </>
        )}
      </Dialog>

      <Dialog open={Boolean(phrase)} title={`Nouvelle phrase pour « ${phrase?.compte.identifiant} »`}
        confirmLabel="Changer" onCancel={() => setPhrase(null)}
        confirmDisabled={(phrase?.phrase || '').length < LONGUEUR_MINIMALE}
        onConfirm={async () => {
          if (await executer(() => Console.reinitialiserPhrase(phrase.compte.identifiant,
            phrase.phrase), 'Phrase changée ; les sessions du compte sont fermées.')) {
            setPhrase(null);
          }
        }}>
        {phrase && (
          <Field label="Phrase de passe provisoire" required
            hint="À transmettre de vive voix ; la personne la changera ensuite.">
            <TextInput type="password" autoComplete="new-password" value={phrase.phrase}
              onChange={(e) => setPhrase({ ...phrase, phrase: e.target.value })} />
          </Field>
        )}
      </Dialog>

      <Dialog open={Boolean(aReinitialiser)} destructive
        title={`Réinitialiser le second facteur de « ${aReinitialiser?.identifiant} » ?`}
        confirmLabel="Réinitialiser" onCancel={() => setAReinitialiser(null)}
        irreversible="L’application actuelle et les codes de secours cesseront de fonctionner."
        onConfirm={async () => {
          if (await executer(() => Console.reinitialiserDoubleAuth(aReinitialiser.identifiant),
            'Second facteur réinitialisé : il sera réactivé à la prochaine connexion.')) {
            setAReinitialiser(null);
          }
        }}>
        <p>À faire seulement si la personne a perdu ou changé de téléphone, après avoir
          vérifié son identité de vive voix.</p>
      </Dialog>
    </>
  );
}
