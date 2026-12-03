import React, { useEffect, useState } from 'react';

import EnAttente from '../../composants/EnAttente.jsx';
import Panneau from '../../composants/Panneau.jsx';
import { Console } from '../../services/console.js';
import { Button, Field, StatusBanner, TextInput } from '../../systeme.js';
import { useChargement } from './commun.js';

const UNITES = { min: 'minutes', h: 'heures', j: 'jours' };

/**
 * Réglages de sécurité, bornés : impossible de dépasser 1 h d'inactivité ni 24 h
 * de session (NIST SP 800-63B-4). Les règles fixes ne se désactivent pas d'ici.
 */
export default function Reglages() {
  const { valeur, erreur, setValeur } = useChargement(Console.reglages);
  const [brouillon, setBrouillon] = useState({});
  const [message, setMessage] = useState(null);

  useEffect(() => {
    if (valeur) setBrouillon(Object.fromEntries(valeur.reglages.map((r) => [r.cle, r.valeur])));
  }, [valeur]);

  if (erreur) return <StatusBanner kind="technique" title="Réglages indisponibles">{erreur}</StatusBanner>;
  if (!valeur) return <EnAttente hauteur={200} libelle="Chargement des réglages…" />;

  const horsBornes = valeur.reglages.filter((r) => {
    const v = Number(brouillon[r.cle]);
    return !Number.isInteger(v) || v < r.minimum || v > r.maximum;
  });
  const changes = valeur.reglages.filter((r) => Number(brouillon[r.cle]) !== r.valeur);

  const enregistrer = async () => {
    setMessage(null);
    try {
      const reponse = await Console.modifierReglages(Object.fromEntries(
        changes.map((r) => [r.cle, Number(brouillon[r.cle])])));
      setValeur({ ...valeur, reglages: reponse.reglages });
      setMessage(`${reponse.changes.length} réglage(s) modifié(s). ${reponse.note}`);
    } catch (souci) {
      setMessage(souci.message);
    }
  };

  return (
    <>
      <h1>Réglages de sécurité</h1>
      <Panneau titre="Sessions et comptes">
        <div className="formulaire-ligne">
          {valeur.reglages.map((r) => {
            const v = Number(brouillon[r.cle]);
            const faux = !Number.isInteger(v) || v < r.minimum || v > r.maximum;
            return (
              <Field key={r.cle} label={r.libelle}
                hint={`De ${r.minimum} à ${r.maximum} ${UNITES[r.unite]} ; défaut ${r.defaut}.`}
                error={faux ? `Entre ${r.minimum} et ${r.maximum}.` : undefined}>
                <TextInput type="number" inputMode="numeric" min={r.minimum} max={r.maximum}
                  value={brouillon[r.cle] ?? ''}
                  onChange={(e) => setBrouillon({ ...brouillon, [r.cle]: e.target.value })} />
              </Field>
            );
          })}
        </div>
        <div className="boutons-ligne">
          <Button variant="primary" size="sm" disabled={!changes.length || horsBornes.length > 0}
            onClick={enregistrer}>Enregistrer</Button>
          {changes.length > 0 && (
            <Button variant="quiet" size="sm" onClick={() => setBrouillon(Object.fromEntries(
              valeur.reglages.map((r) => [r.cle, r.valeur])))}>Annuler les changements</Button>
          )}
        </div>
        {message && <p className="note" role="status">{message}</p>}
        <p className="note">
          Les durées s’appliquent aux sessions ouvertes après l’enregistrement. Chaque
          changement est inscrit au journal d’audit, avec l’ancienne et la nouvelle valeur.
        </p>
      </Panneau>
      <Panneau titre="Règles fixes">
        <p className="note">Elles protègent le système même contre une erreur de réglage :
          elles ne se modifient pas depuis l’application.</p>
        <dl className="proprietes proprietes-texte">
          {valeur.fixes.map((f) => (
            <React.Fragment key={f.libelle}><dt>{f.libelle}</dt><dd>{f.valeur}</dd></React.Fragment>
          ))}
        </dl>
      </Panneau>
    </>
  );
}
