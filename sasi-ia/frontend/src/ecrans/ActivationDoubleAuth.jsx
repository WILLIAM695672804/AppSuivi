import React, { useEffect, useState } from 'react';

import CodeQR from '../composants/CodeQR.jsx';
import { activerDoubleAuth, preparerDoubleAuth } from '../services/session.js';
import { Button, Field, TextInput } from '../systeme.js';

/**
 * Activation obligatoire de la double authentification d'un compte privilégié.
 *
 * Tant qu'elle n'est pas faite, la session n'a aucun droit (le serveur y veille).
 * Trois temps : enregistrer la clé dans l'application du téléphone, saisir un
 * premier code, noter les codes de secours, affichés cette fois seulement.
 */
export default function ActivationDoubleAuth({ session, surActivee, seDeconnecter }) {
  const [cle, setCle] = useState(null);
  const [code, setCode] = useState('');
  const [erreur, setErreur] = useState(null);
  const [codesSecours, setCodesSecours] = useState(null);
  const [nouvelleSession, setNouvelleSession] = useState(null);
  const [notes, setNotes] = useState(false);

  useEffect(() => {
    preparerDoubleAuth().then(setCle).catch((souci) => setErreur(souci.message));
  }, []);

  const activer = async (evenement) => {
    evenement.preventDefault();
    setErreur(null);
    try {
      const resultat = await activerDoubleAuth(code.trim());
      setCodesSecours(resultat.codes_secours);
      setNouvelleSession(resultat.session);
    } catch (souci) {
      setErreur(souci.message || String(souci));
      setCode('');
    }
  };

  return (
    <div className="connexion">
      <form className="panneau connexion-panneau activation" onSubmit={activer}>
        <div className="menu-titre">
          <span className="menu-marque" aria-hidden="true">◈</span>
          <span>SASI</span>
        </div>
        <h1>Double authentification</h1>
        {!codesSecours ? (
          <>
            <p className="note">
              Bonjour {session.nom}. Votre rôle donne des droits étendus : chaque connexion
              demandera, en plus de la phrase de passe, un code produit par une application
              de votre téléphone. Elle fonctionne sans réseau.
            </p>
            <ol className="etapes">
              <li>Installez une application d’authentification gratuite : Aegis, FreeOTP ou
                Google Authenticator.</li>
              <li>Choisissez « Ajouter un compte », puis « Scanner un code QR », et visez le code
                ci-dessous.</li>
              <li>À défaut de caméra, choisissez « Saisir une clé de configuration » et recopiez la
                clé, type « basé sur l’heure ».</li>
            </ol>
            {cle && (
              <div className="qr-totp">
                <CodeQR texte={cle.adresse}
                  libelle={`Code QR à scanner : compte ${cle.emetteur}:${cle.compte}`} />
                <p className="sous">Ne photographiez ni ne partagez ce code : il donne accès au
                  second facteur de votre compte.</p>
              </div>
            )}
            {cle && (
              <dl className="proprietes cle-totp">
                <dt>Compte</dt><dd>{cle.emetteur}:{cle.compte}</dd>
                <dt>Clé</dt><dd className="cle-totp-valeur">{cle.secret}</dd>
                <dt>Format</dt><dd>{cle.chiffres} chiffres, toutes les {cle.periode_s} s</dd>
              </dl>
            )}
            {cle && (
              <p className="note">
                Sur le téléphone même, ce lien ouvre l’application :{' '}
                <a href={cle.adresse}>ajouter SASI</a>.
              </p>
            )}
            <Field label="Code affiché par l’application" required error={erreur || undefined}>
              <TextInput value={code} autoComplete="one-time-code" inputMode="numeric"
                onChange={(e) => { setCode(e.target.value); setErreur(null); }} />
            </Field>
            <Button type="submit" variant="primary" size="lg" disabled={!cle || !code.trim()}>
              Activer
            </Button>
            <Button variant="quiet" onClick={seDeconnecter}>Se déconnecter</Button>
          </>
        ) : (
          <>
            <p role="status"><strong>Double authentification active.</strong></p>
            <p className="note">
              Voici vos dix codes de secours. Chacun remplace une seule fois le code du
              téléphone, si vous le perdez. <strong>Ils ne seront plus jamais affichés</strong> :
              notez-les sur papier et rangez-les loin du téléphone.
            </p>
            <ul className="codes-secours">
              {codesSecours.map((c) => <li key={c}>{c}</li>)}
            </ul>
            <label className="case-simple">
              <input type="checkbox" checked={notes} onChange={(e) => setNotes(e.target.checked)} />
              {' '}J’ai noté mes codes de secours en lieu sûr.
            </label>
            <Button variant="primary" size="lg" disabled={!notes}
              onClick={() => surActivee({ ...session, ...nouvelleSession, etape: 'complete' })}>
              Continuer
            </Button>
          </>
        )}
      </form>
    </div>
  );
}
