import React, { useState } from 'react';

import JournalSuspensions from '../composants/JournalSuspensions.jsx';
import Panneau from '../composants/Panneau.jsx';
import { useDonnees } from '../services/donnees.jsx';
import { heure } from '../services/format.js';
import { peut } from '../services/session.js';
import {
  Button, Checkbox, EmptyState, Field, Select, StatusBanner, TextInput, Textarea,
} from '../systeme.js';

const DUREES = [[60, '1 heure'], [120, '2 heures'], [240, '4 heures'], [480, '8 heures'],
  [720, '12 heures (maximum)']];

/**
 * Permis de feu (A-12) : soudure, découpage, meulage près d'un équipement surveillé.
 *
 * La chaleur est voulue : sans permis, ces travaux déclenchent de fausses
 * alertes, et l'IA apprendrait ensuite à ne plus voir une vraie chauffe à cet
 * endroit. Le permis suspend les équipements désignés jusqu'à son échéance ;
 * une urgence sur seuil fixe passe toujours.
 */
export default function PermisFeu() {
  const D = useDonnees();
  const [choisis, setChoisis] = useState([]);
  const [motif, setMotif] = useState('');
  const [responsable, setResponsable] = useState('');
  const [duree, setDuree] = useState('240');
  const [message, setMessage] = useState(null);
  const autorise = peut(D.session, 'permis_feu');
  const permis = (D.suspensions || []).filter((s) => s.type === 'permis_feu');

  const basculer = (identifiant) => setChoisis(choisis.includes(identifiant)
    ? choisis.filter((e) => e !== identifiant) : [...choisis, identifiant]);

  const ouvrir = async () => {
    setMessage(null);
    try {
      const reponse = await D.ouvrirPermis({ equipements: choisis, motif: motif.trim(),
        responsable: responsable.trim(), duree_min: Number(duree) });
      setMessage(`Permis ${reponse.reference} ouvert jusqu’à ${heure(reponse.fin_prevue * 1000)}.`);
      setChoisis([]);
      setMotif('');
      setResponsable('');
    } catch (souci) {
      setMessage(souci.message || String(souci));
    }
  };

  const restant = (fin) => {
    const minutes = Math.max(0, Math.round((fin * 1000 - D.maintenant) / 60000));
    return minutes >= 60 ? `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, '0')}` : `${minutes} min`;
  };
  const finPrevue = heure(D.maintenant + Number(duree) * 60000);

  return (
    <div className="ecran">
      <div className="titre">
        <h1>Permis de feu</h1>
        <span className="sous">{permis.length} en cours</span>
      </div>
      <StatusBanner kind="maintenance" title="Une urgence sur seuil fixe passe toujours">
        Même sous permis de feu, la protection de dernier recours reste active.
      </StatusBanner>

      <div className="large x">
        <div className="st">
          <Panneau titre="Permis en cours">
            {permis.length === 0 ? (
              <EmptyState title="Aucun permis de feu en cours" tone="neutral">
                Tous les équipements sont surveillés normalement.
              </EmptyState>
            ) : permis.map((s) => (
              <div className="ligne" key={s.id}>
                <div className="permis-reste">
                  <b className="mono">{restant(s.fin_prevue)}</b>
                  <div className="petit">restantes</div>
                </div>
                <div className="corps">
                  <b>{s.id} · {s.equipements.map((e) => D.parId[e]?.nom || e).join(', ')}</b>
                  <div className="petit">
                    {s.motif}{s.par ? ` · délivré par ${s.par}` : ''}
                    {s.debut ? ` à ${heure(s.debut * 1000)}` : ''} · jusqu’à {heure(s.fin_prevue * 1000)}
                  </div>
                </div>
                {autorise && (
                  <Button size="sm" variant="secondary" onClick={() => D.clorePermis(s.id)}>Clore</Button>
                )}
              </div>
            ))}
          </Panneau>
          <JournalSuspensions type="permis_feu" titre="Historique des permis" />
        </div>

        {autorise ? (
          <section className="panneau grand st">
            <div className="ph"><h2>Délivrer un permis</h2></div>
            <fieldset className="permis-zones">
              <legend className="h3">Équipements proches des travaux (obligatoire)</legend>
              <div className="g3">
                {Object.entries(D.zones).map(([numero]) => (
                  <div className="zone" key={numero}>
                    <h3>Zone {numero}</h3>
                    {D.equipements.filter((e) => String(e.zone) === String(numero)).map((e) => (
                      <Checkbox key={e.id} label={e.nom} aria-label={`${e.nom} (${e.id})`}
                        checked={choisis.includes(e.id)} onChange={() => basculer(e.id)} />
                    ))}
                  </div>
                ))}
              </div>
            </fieldset>
            <Field label="Nature des travaux" required>
              <Textarea rows={2} value={motif} onChange={(e) => setMotif(e.target.value)} />
            </Field>
            <div className="g2">
              <Field label="Responsable des travaux">
                <TextInput value={responsable} onChange={(e) => setResponsable(e.target.value)} />
              </Field>
              <Field label="Durée" required>
                <Select value={duree} onChange={(e) => setDuree(e.target.value)}>
                  {DUREES.map(([valeur, libelle]) => (
                    <option key={valeur} value={valeur}>{libelle}</option>
                  ))}
                </Select>
              </Field>
            </div>
            <div className="lg">
              <Button variant="primary" disabled={!choisis.length || motif.trim().length < 3}
                onClick={ouvrir}>
                Délivrer le permis
              </Button>
              {choisis.length > 0 && (
                <span className="petit">
                  {choisis.length} équipement{choisis.length > 1 ? 's' : ''} suspendu{choisis.length > 1 ? 's' : ''} jusqu’à {finPrevue}
                </span>
              )}
            </div>
            {message && <p className="note" role="status">{message}</p>}
          </section>
        ) : (
          <section className="panneau"><p className="note">Délivrance réservée au responsable sécurité.</p></section>
        )}
      </div>
    </div>
  );
}
