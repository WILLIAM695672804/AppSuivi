import React, { useState } from 'react';

import { ROLES } from '../services/session.js';
import { Button, Field, Select, TextInput } from '../systeme.js';

/**
 * Écran de connexion.
 *
 * Avec le serveur : identifiant et phrase de passe, vérifiés par lui.
 * En démonstration : nom et rôle choisis dans une liste, sans vérification.
 */
export default function Connexion({
  surConnexion, surCode, mode = 'exemple', information = null,
}) {
  return mode === 'serveur'
    ? <ConnexionServeur surConnexion={surConnexion} surCode={surCode}
      information={information} />
    : <ConnexionDemonstration surConnexion={surConnexion} />;
}

const FLAMME = 'M12 3c1 3.5 5 5.5 5 10a5 5 0 01-10 0c0-2 1-3 2-4 .3 1.4 1 2 2 2-.5-3 0-5 1-8z';

function Cadre({ children, surValidation }) {
  return (
    <div className="connexion">
      <div className="connexion-gauche">
        <form className="panneau grand connexion-panneau" onSubmit={surValidation}>
          <div className="connexion-marque">
            <span className="connexion-logo" aria-hidden="true">
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d={FLAMME} /></svg>
            </span>
            <span>SASI</span>
          </div>
          <h1>Surveillance thermique</h1>
          {children}
          <p className="pied">
            Chaque action est enregistrée au nom du compte connecté, dans un journal inaltérable.
          </p>
        </form>
      </div>
      <aside className="connexion-accroche" aria-label="Présentation de SASI">
        <p className="connexion-slogan">Anticiper le feu plutôt que le constater.</p>
        <div className="st">
          <p>Chaque équipement est comparé à sa température attendue, selon sa charge et son environnement.</p>
          <p>Chaque alerte dit pourquoi elle existe et quoi vérifier.</p>
          <p>Le système observe et prévient. Il ne commande aucune machine et ne remplace aucun
            dispositif réglementaire.</p>
        </div>
      </aside>
    </div>
  );
}

function ConnexionServeur({ surConnexion, surCode, information }) {
  const [identifiant, setIdentifiant] = useState('');
  const [phrase, setPhrase] = useState('');
  const [erreur, setErreur] = useState(null);
  const [envoi, setEnvoi] = useState(false);
  // Compte privilégié : après la phrase, le code de l'application d'authentification.
  const [defi, setDefi] = useState(null);

  const valider = async (evenement) => {
    evenement.preventDefault();
    if (!identifiant.trim() || !phrase) {
      setErreur('Indiquez votre identifiant et votre phrase de passe.');
      return;
    }
    setEnvoi(true);
    try {
      const resultat = await surConnexion(identifiant.trim().toLowerCase(), phrase);
      if (resultat?.etape === 'code') setDefi(resultat);
    } catch (souci) {
      setErreur(souci.message || String(souci));
    } finally {
      setPhrase('');
      setEnvoi(false);
    }
  };

  if (defi) {
    return (
      <SecondFacteur defi={defi} surCode={surCode}
        surAbandon={() => { setDefi(null); setErreur(null); }} />
    );
  }

  return (
    <Cadre surValidation={valider}>
      {information?.premier_compte_a_creer && (
        <p className="note" role="status">{information.detail}</p>
      )}
      <Field label="Identifiant" required>
        <TextInput value={identifiant} autoFocus autoComplete="username"
          onChange={(e) => { setIdentifiant(e.target.value); setErreur(null); }} />
      </Field>
      <Field label="Phrase de passe" required error={erreur || undefined}>
        <TextInput type="password" value={phrase} autoComplete="current-password"
          onChange={(e) => { setPhrase(e.target.value); setErreur(null); }} />
      </Field>
      <Button type="submit" variant="primary" size="lg" disabled={envoi}>
        {envoi ? 'Vérification…' : 'Se connecter'}
      </Button>
    </Cadre>
  );
}

function SecondFacteur({ defi, surCode, surAbandon }) {
  const [code, setCode] = useState('');
  const [erreur, setErreur] = useState(null);
  const [envoi, setEnvoi] = useState(false);

  const valider = async (evenement) => {
    evenement.preventDefault();
    if (!code.trim()) {
      setErreur(defi.urgence ? 'Saisissez un code de secours.' : 'Saisissez le code à 6 chiffres.');
      return;
    }
    setEnvoi(true);
    try {
      await surCode(defi.defi, code.trim());
    } catch (souci) {
      setErreur(souci.message || String(souci));
      setCode('');
    } finally {
      setEnvoi(false);
    }
  };

  return (
    <Cadre surValidation={valider}>
      <p className="note">
        {defi.urgence
          ? 'Compte d’urgence : saisissez un code de secours de l’enveloppe scellée. '
            + 'Les super-administrateurs sont prévenus de cette connexion.'
          : 'Double authentification : saisissez le code à 6 chiffres affiché par votre '
            + 'application d’authentification. Téléphone perdu : un code de secours convient.'}
      </p>
      <Field label={defi.urgence ? 'Code de secours' : 'Code'} required
        error={erreur || undefined}>
        <TextInput value={code} autoFocus autoComplete="one-time-code"
          inputMode={defi.urgence ? 'text' : 'numeric'}
          onChange={(e) => { setCode(e.target.value); setErreur(null); }} />
      </Field>
      <Button type="submit" variant="primary" size="lg" disabled={envoi}>
        {envoi ? 'Vérification…' : 'Valider'}
      </Button>
      <Button variant="quiet" onClick={surAbandon}>Recommencer</Button>
    </Cadre>
  );
}

function ConnexionDemonstration({ surConnexion }) {
  const [nom, setNom] = useState('');
  const [role, setRole] = useState('securite');
  const [erreur, setErreur] = useState(null);

  const valider = (evenement) => {
    evenement.preventDefault();
    if (!nom.trim()) {
      setErreur('Indiquez votre nom pour que vos actions soient tracées.');
      return;
    }
    surConnexion(nom.trim(), role);
  };

  return (
    <Cadre surValidation={valider}>
      <p className="note">
        Démonstration sans serveur : le rôle se choisit ici, rien n’est vérifié.
      </p>
      <Field label="Votre nom" required error={erreur || undefined}>
        <TextInput value={nom} autoFocus onChange={(e) => { setNom(e.target.value);
          setErreur(null); }} />
      </Field>
      <Field label="Votre rôle" required
        hint="Il détermine les actions qui vous sont proposées.">
        <Select value={role} onChange={(e) => setRole(e.target.value)}>
          {Object.entries(ROLES).filter(([clef]) => clef !== 'superadmin').map(([clef, valeur]) => (
            <option key={clef} value={clef}>{valeur.libelle}</option>
          ))}
        </Select>
      </Field>
      <Button type="submit" variant="primary" size="lg">Entrer</Button>
    </Cadre>
  );
}
