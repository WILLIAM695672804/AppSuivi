import React from 'react';

import EnAttente from '../../composants/EnAttente.jsx';
import Panneau from '../../composants/Panneau.jsx';
import { Console } from '../../services/console.js';
import { Button, StatusBanner } from '../../systeme.js';
import { octets, quand, useChargement } from './commun.js';

function oui(valeur) { return valeur ? 'oui' : 'non'; }

function dureeLisible(secondes) {
  const h = Math.floor(secondes / 3600);
  const j = Math.floor(h / 24);
  return j ? `${j} j ${h % 24} h` : `${h} h ${String(Math.floor((secondes % 3600) / 60)).padStart(2, '0')}`;
}

/** Liaisons, composants et configuration, vus depuis le serveur de l'application. */
export default function Sante() {
  const sante = useChargement(Console.sante);
  const securite = useChargement(Console.securite);
  const s = sante.valeur;
  const stockage = securite.valeur?.stockage;

  if (sante.erreur) return <StatusBanner kind="technique" title="État indisponible">{sante.erreur}</StatusBanner>;
  if (!s) return <EnAttente hauteur={200} libelle="Interrogation des services…" />;

  return (
    <>
      <h1>Santé du système</h1>
      {!s.serveur_de_messages && (
        <StatusBanner kind="liaison" title="Serveur de messages injoignable">
          Les mesures et les alertes ne circulent plus jusqu’à l’application.
        </StatusBanner>
      )}
      <div className="deux-colonnes">
        <Panneau titre="Liaisons"
          actions={<Button variant="quiet" size="sm"
            onClick={() => { sante.recharger(); securite.recharger(); }}>Actualiser</Button>}>
          <dl className="proprietes">
            <dt>Site surveillé</dt><dd>{s.site}</dd>
            <dt>Serveur de l’application</dt><dd>en marche depuis {dureeLisible(s.duree_fonctionnement_s)}</dd>
            <dt>Serveur de messages</dt><dd>{s.serveur_de_messages ? 'relié' : 'injoignable'}</dd>
            <dt>Base de données</dt><dd>{s.base_de_donnees ? 'reliée' : 'aucune (mémoire seule)'}</dd>
            <dt>Dernière mesure jugée</dt><dd>{quand(s.derniere_mesure)}</dd>
            <dt>Équipements suivis</dt><dd>{s.equipements_suivis}</dd>
            <dt>Modèle en service</dt><dd>{s.modele_en_service || '—'}</dd>
            <dt>Envoi des messages</dt><dd>{s.messages === 'journal' ? 'journal seulement (rien ne part)' : s.messages}</dd>
          </dl>
        </Panneau>
        <Panneau titre="Configuration de sécurité">
          <dl className="proprietes">
            <dt>Clé de scellement de l’audit</dt><dd>{s.cle_audit ? 'présente' : 'ABSENTE'}</dd>
            <dt>Cookie réservé au HTTPS</dt><dd>{oui(s.cookie_securise)}</dd>
            <dt>Consultation sans compte</dt><dd>{s.consultation_libre ? 'ACTIVÉE' : 'désactivée'}</dd>
            <dt>Journaux lisibles ici</dt><dd>{s.journaux_disponibles.length}</dd>
          </dl>
          {!s.cookie_securise && (
            <p className="note">Cookie sans « Secure » : acceptable sur le poste de
              développement, jamais en production.</p>
          )}
        </Panneau>
      </div>
      {stockage && (
        <Panneau titre="Stockage">
          <dl className="proprietes">
            <dt>Disque des journaux</dt>
            <dd>{Math.round(stockage.part_occupee * 100)} % occupé, {octets(stockage.libre_octets)} libres</dd>
            <dt>Journal d’audit</dt><dd>{octets(stockage.fichiers.audit)}</dd>
            <dt>Fichier des comptes</dt><dd>{octets(stockage.fichiers.comptes)}</dd>
          </dl>
          <p className="note">Alerte à partir de {Math.round(stockage.seuil * 100)} % : un disque
            plein arrêterait l’écriture des journaux (IEC 62443-3-3 SR 2.9).</p>
        </Panneau>
      )}
      {s.alertes_techniques.length > 0 && (
        <Panneau titre="Dernières alertes techniques">
          <ul className="liste-simple">
            {s.alertes_techniques.map((a, i) => (
              <li key={i}><span className="cellule-douce">{quand(a.horodatage)}</span>
                {' '}{a.message}</li>
            ))}
          </ul>
        </Panneau>
      )}
    </>
  );
}
