import React, { useState } from 'react';

import Panneau from '../composants/Panneau.jsx';
import PanneauAssistant from '../composants/PanneauAssistant.jsx';
import { useDonnees } from '../services/donnees.jsx';
import { heure } from '../services/format.js';
import { Field, Select } from '../systeme.js';

/**
 * Assistant de diagnostic à l'échelle du site (I-07).
 *
 * Même moteur que dans la fiche équipement, mais sans équipement imposé :
 * « quelles chaudières ont eu un défaut de brûleur ce mois-ci ? ». Choisir un
 * équipement fait seulement remonter ses documents en tête. Les questions de
 * la séance restent affichées ; rien n'est conservé côté navigateur.
 */
export default function Assistant() {
  const D = useDonnees();
  const [cible, setCible] = useState('');
  const [seance, setSeance] = useState([]);
  const equipement = cible ? D.parId[cible] : null;

  return (
    <div className="ecran">
      <h1>Assistant de diagnostic</h1>
      <Field label="Équipement concerné"
        hint="Facultatif : ses fiches, alertes et bons passent alors en tête des sources.">
        <Select value={cible} onChange={(e) => setCible(e.target.value)}>
          <option value="">Tout le site</option>
          {D.equipements.map((e) => (
            <option key={e.id} value={e.id}>{e.nom} ({e.id})</option>
          ))}
        </Select>
      </Field>

      <PanneauAssistant equipement={equipement}
        surReponse={(question, reponse) => setSeance((avant) => [
          { instant: Date.now(), question, cible: equipement?.nom || 'tout le site', reponse },
          ...avant].slice(0, 10))} />

      {seance.length > 1 && (
        <Panneau titre="Questions précédentes de la séance">
          <ul className="facteurs">
            {seance.slice(1).map((s) => (
              <li key={s.instant}>
                <strong>{heure(s.instant)} · {s.cible}</strong> — {s.question}
                <br />
                <span className="note">{s.reponse.reponse}</span>
              </li>
            ))}
          </ul>
        </Panneau>
      )}

      <p className="note">
        L’assistant ne répond qu’à partir des fiches, comptes rendus, bons
        d’intervention et signatures de défaillance du site ; il cite toujours ses
        sources. Les noms des personnes ne figurent jamais dans les documents consultés.
      </p>
    </div>
  );
}
