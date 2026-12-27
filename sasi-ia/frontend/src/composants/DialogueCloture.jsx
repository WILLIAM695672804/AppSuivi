import React, { useEffect, useState } from 'react';

import { useDonnees } from '../services/donnees.jsx';
import { Checkbox, Dialog, Field, Select, Textarea } from '../systeme.js';

/**
 * Clôture d'une alerte : compte rendu et réponse à « alerte justifiée ? ».
 *
 * C'est la réponse de l'agent qui fait apprendre l'IA : « non » transforme la
 * période en fonctionnement normal au prochain entraînement. Partagé par la
 * fiche d'alerte et la liste des alertes, pour que la question soit posée
 * partout dans les mêmes termes.
 */
export default function DialogueCloture({
  alerte, ouvert, surFermeture, surCloture, bonOuvert = null,
}) {
  const D = useDonnees();
  const [constat, setConstat] = useState('');
  const [justifiee, setJustifiee] = useState('');
  const [cause, setCause] = useState('');
  const [malgreBon, setMalgreBon] = useState(false);
  const [bibliotheque, setBibliotheque] = useState(null);

  // La bibliothèque des causes ne se charge qu'à la première ouverture.
  useEffect(() => {
    if (ouvert && !bibliotheque && D.causes) {
      D.causes().then(setBibliotheque).catch(() => setBibliotheque({ signatures: {} }));
    }
  }, [ouvert]);

  const equipement = alerte ? D.parId?.[alerte.equipement] : null;
  const possibles = (() => {
    if (!bibliotheque) return [];
    // Le serveur décrit les familles par { cause: [probabilité, intensité] } :
    // seules les clés comptent ici (une liste reste acceptée).
    const cles = (x) => (Array.isArray(x) ? x : Object.keys(x || {}));
    const famille = equipement && bibliotheque.par_famille?.[equipement.famille];
    const types = famille ? cles(famille) : Object.keys(bibliotheque.signatures || {});
    return types.concat(cles(bibliotheque.froid))
      .filter((t, i, liste) => liste.indexOf(t) === i && bibliotheque.signatures[t])
      .map((t) => [t, bibliotheque.signatures[t].libelle.split(' :')[0]]);
  })();

  const fermer = () => {
    setConstat('');
    setJustifiee('');
    setCause('');
    setMalgreBon(false);
    surFermeture();
  };

  return (
    <Dialog
      open={ouvert}
      title={alerte ? `Clôturer l’alerte ${alerte.id}` : 'Clôturer l’alerte'}
      confirmLabel="Clôturer"
      cancelLabel="Annuler"
      confirmDisabled={!constat.trim() || !justifiee || (bonOuvert && !malgreBon)}
      onCancel={fermer}
      onConfirm={() => {
        surCloture({ constat: constat.trim(), justifiee: justifiee === 'oui',
          ...(justifiee === 'oui' && cause ? { cause_constatee: cause } : {}),
          ...(bonOuvert ? { bon_ouvert_assume: true } : {}) });
        fermer();
      }}
    >
      <Field label="Compte rendu de l’intervention" required>
        <Textarea rows={3} value={constat} onChange={(e) => setConstat(e.target.value)} />
      </Field>
      <Field label="L’alerte était-elle justifiée ?" required
        hint="« Non » apprend à l’IA que cette situation était normale.">
        <Select value={justifiee} onChange={(e) => setJustifiee(e.target.value)}>
          <option value="">Choisir</option>
          <option value="oui">Oui : il y avait un vrai problème</option>
          <option value="non">Non : fausse alerte</option>
        </Select>
      </Field>
      {justifiee === 'oui' && possibles.length > 0 && (
        <Field label="Cause constatée"
          hint="Facultatif : elle sert à vérifier et améliorer la cause probable proposée.">
          <Select value={cause} onChange={(e) => setCause(e.target.value)}>
            <option value="">Non déterminée</option>
            {possibles.map(([type, libelle]) => (
              <option key={type} value={type}>{libelle}</option>
            ))}
            <option value="autre">Autre cause</option>
          </Select>
        </Field>
      )}
      {bonOuvert && (
        <Checkbox
          label={`Clore malgré le bon ${bonOuvert.id}, encore ouvert`}
          checked={malgreBon}
          onChange={(e) => setMalgreBon(e.target.checked)}
        />
      )}
      <p className="note">
        La clôture est impossible sans compte rendu ni réponse à cette question.
      </p>
    </Dialog>
  );
}
