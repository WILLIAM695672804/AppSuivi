import React, { useEffect, useRef, useState } from 'react';

import EnAttente from '../../composants/EnAttente.jsx';
import Panneau from '../../composants/Panneau.jsx';
import { Console } from '../../services/console.js';
import {
  Button, Checkbox, EmptyState, Field, Select, StatusBanner, TextInput,
} from '../../systeme.js';
import { octets, quand, useChargement } from './commun.js';

const LIBELLES = {
  api: 'Serveur de l’application', connecteur: 'Connecteur (réception des mesures)',
  ia: 'Intelligence artificielle', alertes: 'Alertes et messages',
  jumeau: 'Jumeau numérique', mosquitto: 'Serveur de messages', messages: 'Messages envoyés',
};

/** Journaux techniques des services, en lecture seule ; secrets et numéros masqués. */
export default function JournauxServices() {
  const { valeur: liste, erreur } = useChargement(Console.journaux);
  const [service, setService] = useState('');
  const [lignes, setLignes] = useState(200);
  const [filtre, setFiltre] = useState('');
  const [suivre, setSuivre] = useState(false);
  const [journal, setJournal] = useState(null);
  const [souci, setSouci] = useState(null);
  const bas = useRef(null);

  useEffect(() => {
    if (!service && liste?.services?.length) {
      setService(liste.services.includes('api') ? 'api' : liste.services[0]);
    }
  }, [liste, service]);

  useEffect(() => {
    if (!service) return undefined;
    let vivant = true;
    const lire = () => Console.journal(service, lignes, filtre)
      .then((j) => { if (vivant) { setJournal(j); setSouci(null); } })
      .catch((e) => { if (vivant) setSouci(e.message); });
    const attente = setTimeout(lire, filtre ? 300 : 0);
    const minuteur = suivre ? setInterval(lire, 5000) : null;
    return () => { vivant = false; clearTimeout(attente); clearInterval(minuteur); };
  }, [service, lignes, filtre, suivre]);

  useEffect(() => {
    if (suivre) bas.current?.scrollIntoView({ block: 'nearest' });
  }, [journal, suivre]);

  if (erreur) return <StatusBanner kind="technique" title="Journaux indisponibles">{erreur}</StatusBanner>;
  if (!liste) return <EnAttente hauteur={200} libelle="Recherche des journaux…" />;

  return (
    <>
      <h1>Journaux des services</h1>
      {liste.services.length === 0 ? (
        <Panneau>
          <EmptyState title="Aucun journal sur ce serveur" tone="neutral">
            Les journaux sont lus dans le dossier journaux/ (lancement par sasi.bash). En
            conteneurs, ils se lisent sur le serveur avec « sasi logs ».
          </EmptyState>
        </Panneau>
      ) : (
        <Panneau titre={LIBELLES[service] || service}
          complement={journal ? `${octets(journal.taille_octets)}, modifié le `
            + `${quand(journal.modifie_le)}` : ''}>
          <div className="formulaire-ligne">
            <Field label="Service">
              <Select value={service} onChange={(e) => setService(e.target.value)}>
                {liste.services.map((s) => (
                  <option key={s} value={s}>{LIBELLES[s] ? `${LIBELLES[s]} (${s})` : s}</option>
                ))}
              </Select>
            </Field>
            <Field label="Lignes">
              <Select value={String(lignes)} onChange={(e) => setLignes(Number(e.target.value))}>
                {[100, 200, 500, 2000].map((n) => <option key={n} value={n}>{n}</option>)}
              </Select>
            </Field>
            <Field label="Contient">
              <TextInput value={filtre} maxLength={80} placeholder="erreur, Z2-CHE-01…"
                onChange={(e) => setFiltre(e.target.value)} />
            </Field>
          </div>
          <div className="boutons-ligne">
            <Checkbox label="Suivre en direct (toutes les 5 s)" checked={suivre}
              onChange={(e) => setSuivre(e.target.checked)} />
            <Button variant="quiet" size="sm"
              onClick={() => Console.journal(service, lignes, filtre).then(setJournal)}>
              Actualiser
            </Button>
          </div>
          <p className="note">
            Lecture seule. Mots de passe, jetons, adresses de base et numéros de téléphone
            sont masqués avant l’affichage. Chaque lecture est inscrite au journal d’audit.
          </p>
          {souci && <p className="note" role="alert">{souci}</p>}
          <pre className="journal-service" tabIndex={0} aria-label={`Journal ${service}`}>
            {journal ? (journal.lignes.join('\n') || '(aucune ligne)') : '…'}
            <span ref={bas} />
          </pre>
        </Panneau>
      )}
    </>
  );
}
