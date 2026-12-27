import React, { useEffect, useState } from 'react';

import Panneau from '../../composants/Panneau.jsx';
import { useDonnees } from '../../services/donnees.jsx';
import { date, heure } from '../../services/format.js';
import { DataTable, EmptyState, StatCard } from '../../systeme.js';

const JOUR_S = 24 * 3600;
const CANAUX = { sms: 'SMS', whatsapp: 'WhatsApp' };
const DESTINATAIRES = {
  abonnes_zone: 'Abonnés de la zone',
  personne_suivante: 'Personne suivante',
  responsable_securite: 'Responsable sécurité',
  assigne: 'Personne assignée',
  securite: 'Sécurité du système',
};

/** Libellé lisible du résultat d'un envoi. */
export function libelleResultat(e) {
  if (e.resultat === 'envoye') return 'Envoyé';
  if (String(e.resultat || '').startsWith('echec')) return 'Échec';
  if (String(e.resultat || '').startsWith('retenu')) return e.resultat.replace('retenu', 'Retenu');
  if (e.resultat === 'aucun destinataire') return 'Aucun destinataire';
  return e.resultat || '—';
}

/** Statistiques des dernières 24 heures. */
export function bilanEnvois(envois, maintenant) {
  const recents = envois.filter((e) => maintenant - e.horodatage < JOUR_S);
  return {
    envoyes: recents.filter((e) => e.resultat === 'envoye').length,
    echecs: recents.filter((e) => String(e.resultat || '').startsWith('echec')
      || e.resultat === 'aucun destinataire').length,
    retenus: recents.filter((e) => String(e.resultat || '').startsWith('retenu')).length,
  };
}

/** Journal des SMS et WhatsApp envoyés pour les alertes (numéros masqués). */
export default function MessagesEnvoyes() {
  const D = useDonnees();
  const [donnees, setDonnees] = useState(null);
  const [erreur, setErreur] = useState(null);

  useEffect(() => {
    D.envois?.().then(setDonnees).catch((souci) => setErreur(souci.message || String(souci)));
  }, []);

  if (erreur) return <p className="note">Journal indisponible : {erreur}</p>;
  if (!donnees) return <p className="note">Chargement…</p>;

  const envois = donnees.envois || [];
  const bilan = bilanEnvois(envois, Date.now() / 1000);
  const enJournal = donnees.fournisseur === 'journal';

  return (
    <div className="st8 colonne-adm">
      <div className="compteurs">
        <StatCard size="md" label="Envoyés sur 24 h" value={String(bilan.envoyes)} />
        <StatCard size="md" label="Échecs sur 24 h" value={String(bilan.echecs)}
          caption={bilan.echecs ? 'l’escalade prend le relais' : undefined} />
        <StatCard size="md" label="Retenus pendant un essai" value={String(bilan.retenus)} />
        <StatCard size="md" label="Canal SMS" value={enJournal ? 'Journal' : 'Réel'}
          caption={enJournal ? 'aucun message ne part' : donnees.fournisseur} />
      </div>
      <Panneau titre="Journal des envois" complement="numéros masqués, du plus récent au plus ancien">
        {envois.length === 0 ? (
          <EmptyState title="Aucun envoi enregistré" tone="neutral">
            Chaque SMS ou WhatsApp d’alerte, réussi ou non, apparaîtra ici.
          </EmptyState>
        ) : (
          <div className="defile">
            <DataTable rowKey="rang" dense
              rows={envois.map((e, rang) => ({ ...e, rang }))}
              columns={[
                { key: 'horodatage', label: 'Quand', width: 170, render: (e) => (
                  <span className="sans-coupure">{date(e.horodatage * 1000)} {heure(e.horodatage * 1000)}</span>) },
                { key: 'alerte', label: 'Alerte', width: 100,
                  render: (e) => (e.alerte ? <span className="mono">{e.alerte}</span> : '—') },
                { key: 'motif', label: 'Motif', width: 120 },
                { key: 'nom', label: 'Destinataire',
                  render: (e) => e.nom || DESTINATAIRES[e.destinataire] || e.destinataire || '—' },
                { key: 'canal', label: 'Canal', width: 170,
                  render: (e) => (e.canal ? `${CANAUX[e.canal] || e.canal}${e.image ? ', image' : ''}` : '—') },
                { key: 'a', label: 'Numéro', width: 130,
                  render: (e) => (e.a ? <span className="mono sans-coupure">{e.a}</span> : '—') },
                { key: 'resultat', label: 'Résultat', width: 230, render: (e) => {
                  const texte = libelleResultat(e);
                  const souci = texte === 'Échec' || texte === 'Aucun destinataire';
                  return <span className={souci ? 'etat tech' : 'etat'}>{texte}</span>;
                } },
              ]} />
          </div>
        )}
      </Panneau>
      <Panneau titre="Canaux">
        <dl className="proprietes texte">
          <dt>SMS</dt>
          <dd>{enJournal ? 'Mode journal : les messages sont écrits dans journaux/messages.log'
            : `Fournisseur « ${donnees.fournisseur} », sans modem`}</dd>
          <dt>WhatsApp</dt>
          <dd>{donnees.whatsapp ? 'Message utilitaire avec image thermique' : 'Non configuré'}</dd>
          <dt>Alarme sur place</dt>
          <dd>Annonce vocale en français puis en anglais, par le boîtier, sans Internet</dd>
        </dl>
      </Panneau>
    </div>
  );
}
