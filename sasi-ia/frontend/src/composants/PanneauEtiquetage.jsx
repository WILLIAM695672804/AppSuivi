import React, { useEffect, useState } from 'react';

import { useDonnees } from '../services/donnees.jsx';
import { date, heure } from '../services/format.js';
import { peut } from '../services/session.js';
import { Button, Field, Select, TextInput, Textarea } from '../systeme.js';
import Panneau from './Panneau.jsx';

const ORIGINES = [['operateur', 'Constat d’un opérateur'], ['inspection', 'Inspection'],
  ['laboratoire', 'Essai en laboratoire']];

/** Valeur d'un champ « datetime-local » pour un instant donné (heure locale). */
function versChamp(instant) {
  const d = new Date(instant);
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().slice(0, 16);
}

/**
 * Étiquetage C0–C4 (cycle d'apprentissage du document SFPP) : l'équipe valide
 * ou infirme ce que le système a vu, sur une période. Seules ces étiquettes
 * servent à la mise à jour contrôlée du modèle.
 */
export default function PanneauEtiquetage({ equipement, classes }) {
  const D = useDonnees();
  const maintenant = Date.now();
  const [debut, setDebut] = useState(versChamp(maintenant - 30 * 60000));
  const [fin, setFin] = useState(versChamp(maintenant));
  const [classe, setClasse] = useState('C4');
  const [origine, setOrigine] = useState('operateur');
  const [commentaire, setCommentaire] = useState('');
  const [liste, setListe] = useState([]);
  const [message, setMessage] = useState(null);
  const autorise = peut(D.session, 'signaler');

  const recharger = () => D.sfppEtiquettes?.(equipement.id).then(setListe).catch(() => setListe([]));
  useEffect(() => { recharger(); }, [equipement.id]);

  const documenter = classe === 'C3' && !commentaire.trim();
  const enregistrer = async () => {
    setMessage(null);
    try {
      await D.etiqueter({
        equipement: equipement.id, classe, origine, commentaire: commentaire.trim(),
        debut: new Date(debut).getTime() / 1000, fin: new Date(fin).getTime() / 1000,
      });
      setCommentaire('');
      setMessage('Étiquette enregistrée : elle servira à la prochaine mise à jour du modèle.');
      recharger();
    } catch (souci) {
      setMessage(souci.message || String(souci));
    }
  };

  return (
    <>
    <Panneau titre="Étiqueter la période" complement="validé par l’équipe">
      {autorise ? (
        <>
          <div className="deux-colonnes">
            <Field label="Début">
              <TextInput type="datetime-local" value={debut} onChange={(e) => setDebut(e.target.value)} />
            </Field>
            <Field label="Fin">
              <TextInput type="datetime-local" value={fin} onChange={(e) => setFin(e.target.value)} />
            </Field>
          </div>
          <Field label="Classe" hint={classes?.[classe]?.definition}>
            <Select value={classe} onChange={(e) => setClasse(e.target.value)}>
              {Object.entries(classes || {}).map(([code, c]) => (
                <option key={code} value={code}>{code} · {c.libelle}</option>
              ))}
            </Select>
          </Field>
          <Field label="Origine">
            <Select value={origine} onChange={(e) => setOrigine(e.target.value)}>
              {ORIGINES.map(([valeur, libelle]) => <option key={valeur} value={valeur}>{libelle}</option>)}
            </Select>
          </Field>
          <Field label="Constat" required={classe === 'C3'}
            error={documenter ? 'Un événement confirmé doit être documenté.' : undefined}>
            <Textarea rows={2} value={commentaire} onChange={(e) => setCommentaire(e.target.value)} />
          </Field>
          <Button variant="secondary" disabled={documenter || !debut || !fin} onClick={enregistrer}>
            Enregistrer l’étiquette
          </Button>
          {message && <p className="note" role="status">{message}</p>}
        </>
      ) : <p className="note">Étiquetage réservé aux équipes de terrain et de sécurité.</p>}
    </Panneau>
    <Panneau titre="Dernières étiquettes">
      {liste.length === 0 ? <p className="note">Aucune étiquette pour cet équipement.</p> : (
        <ol className="hist">
          {liste.slice(0, 8).map((e) => (
            <li key={e.id}>
              <span className="h">{date(e.debut * 1000)}</span>
              <span><b>{e.classe}</b> · {heure(e.debut * 1000)} → {heure(e.fin * 1000)} · {e.par}
                {e.commentaire ? ` — ${e.commentaire}` : ''}{e.appris ? ' · apprise' : ''}</span>
            </li>
          ))}
        </ol>
      )}
    </Panneau>
    </>
  );
}
