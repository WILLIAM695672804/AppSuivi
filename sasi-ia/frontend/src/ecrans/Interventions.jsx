import React, { useEffect, useState } from 'react';

import DialogueFinBon from '../composants/DialogueFinBon.jsx';
import { STATUTS } from '../composants/PanneauIntervention.jsx';
import { useDonnees } from '../services/donnees.jsx';
import { date, heure } from '../services/format.js';
import { peut } from '../services/session.js';
import {
  Button, Chip, DataTable, Dialog, EmptyState, Field, StatCard, Textarea,
} from '../systeme.js';

const FILTRES = [
  ['ouverts', 'Ouverts et en cours'],
  ['termine', 'Terminés'],
  ['annule', 'Annulés'],
  ['tous', 'Tous'],
];
const OUVERTS = ['ouvert', 'en_cours'];
const JOURNAL = { creation: 'Bon créé', statut: 'Changement d’état', travaux: 'Travaux consignés', assigne_a: 'Bon confié' };

function retenir(bons, filtre) {
  if (filtre === 'tous') return bons;
  if (filtre === 'ouverts') return bons.filter((b) => OUVERTS.includes(b.statut));
  return bons.filter((b) => b.statut === filtre);
}

/**
 * Registre des bons d'intervention (A-05) : tous les bons du site, pas
 * seulement ceux d'une alerte. Le technicien y retrouve son travail du jour,
 * le responsable de maintenance ce qui reste ouvert et depuis quand.
 */
export default function Interventions({ aller }) {
  const D = useDonnees();
  const [bons, setBons] = useState(null);
  const [filtre, setFiltre] = useState('ouverts');
  const [moi, setMoi] = useState(false);
  const [selection, setSelection] = useState(null);
  const [fin, setFin] = useState(null);
  const [annulation, setAnnulation] = useState(null);
  const [motif, setMotif] = useState('');
  const [message, setMessage] = useState(null);
  const autorise = peut(D.session, 'intervenir');

  const recharger = () => D.interventions?.()
    .then((liste) => setBons([...liste].sort((a, b) => b.cree_le - a.cree_le)))
    .catch((souci) => { setBons([]); setMessage(souci.message || String(souci)); });
  useEffect(() => { recharger(); }, []);

  const executer = async (identifiant, corps) => {
    setMessage(null);
    try {
      await D.modifierIntervention(identifiant, corps);
      await recharger();
      return true;
    } catch (souci) {
      setMessage(souci.message || String(souci));
      return false;
    }
  };

  if (bons === null) return <div className="ecran"><p className="note">Chargement…</p></div>;

  const mesBons = moi ? bons.filter((x) => x.assigne_a === D.session?.nom || x.cree_par === D.session?.nom) : bons;
  const affiches = retenir(mesBons, filtre);
  const ouverts = bons.filter((x) => OUVERTS.includes(x.statut));
  const immediats = ouverts.filter((x) => x.priorite === 'immédiate');
  const debutMois = new Date(D.maintenant); debutMois.setDate(1); debutMois.setHours(0, 0, 0, 0);
  const terminesMois = bons.filter((x) => x.statut === 'termine' && (x.termine_le || 0) * 1000 >= debutMois.getTime());
  const durees = terminesMois.map((x) => x.duree_min).filter((v) => Number.isFinite(v)).sort((u, v) => u - v);
  const mediane = durees.length ? durees[Math.floor(durees.length / 2)] : null;
  const choisi = affiches.find((x) => x.id === selection) || affiches[0];
  const diag = choisi?.diagnostic || {};

  return (
    <div className="ecran">
      <div className="titre">
        <h1>Bons d’intervention</h1>
        <span className="sous">{ouverts.length} ouvert{ouverts.length > 1 ? 's' : ''} ou en cours</span>
        <div className="fin">
          <Chip selected={moi} label="Mes bons" onClick={() => setMoi(true)} />
          <Chip selected={!moi} label="Tous les bons" onClick={() => setMoi(false)} />
        </div>
      </div>

      <div className="g3">
        <StatCard size="md" label="Ouverts ou en cours" value={String(ouverts.length)} />
        <StatCard size="md" label="Priorité immédiate" value={String(immediats.length)}
          level={immediats.length ? 'urgence' : undefined}
          caption={immediats[0] ? `${immediats[0].id}, ${D.parId[immediats[0].equipement]?.nom ?? immediats[0].equipement}` : 'aucun bon'} />
        <StatCard size="md" label="Terminés ce mois" value={String(terminesMois.length)}
          caption={mediane !== null ? `durée médiane : ${mediane} min` : undefined} />
      </div>

      <div className="large lecture">
        <section className="panneau st">
          <div className="lg">
            {FILTRES.map(([valeur, libelle]) => (
              <Chip key={valeur} selected={filtre === valeur} label={libelle} onClick={() => setFiltre(valeur)} />
            ))}
          </div>
          {message && <p className="note" role="alert">{message}</p>}
          {affiches.length === 0 ? (
            <EmptyState title="Aucun bon dans cette sélection" tone="neutral">
              Un bon se crée depuis la fiche d’une alerte ouverte.
            </EmptyState>
          ) : (
            <div className="defile">
              <DataTable
                rowKey="id"
                rows={affiches}
                selectedKey={choisi?.id}
                onRowOpen={(x) => setSelection(x.id)}
                columns={[
                  { key: 'id', label: 'Bon', width: 100, render: (x) => <span className="mono sans-coupure">{x.id}</span> },
                  { key: 'equipement', label: 'Équipement', render: (x) => (
                    <div className="deux"><b>{D.parId[x.equipement]?.nom || x.equipement}</b><span>{x.equipement}</span></div>
                  ) },
                  { key: 'priorite', label: 'Priorité', width: 110, render: (x) => x.priorite || '—' },
                  { key: 'statut', label: 'État', width: 110, render: (x) => (
                    <span className={`etat${x.statut === 'en_cours' ? ' plein' : x.statut === 'annule' ? ' tiret' : ''}`}>{STATUTS[x.statut]}</span>
                  ) },
                  { key: 'assigne_a', label: 'Confié à', width: 120, render: (x) => x.assigne_a || '—' },
                  { key: 'cree_le', label: 'Créé le', width: 140,
                    render: (x) => <span className="sans-coupure">{date(x.cree_le * 1000)} {heure(x.cree_le * 1000)}</span> },
                  { key: 'diagnostic', label: 'Diagnostic figé', width: 190,
                    render: (x) => x.diagnostic?.cause || x.diagnostic?.raison || '—' },
                  { key: 'travaux', label: 'Travaux', render: (x) => x.travaux || '—' },
                  { key: 'actions', label: 'Actions', width: 220, render: (x) => (
                    autorise && OUVERTS.includes(x.statut) ? (
                      <div className="lg sans-coupure" onClick={(e) => e.stopPropagation()}>
                        {x.statut === 'ouvert' && (
                          <Button size="sm" variant="secondary"
                            onClick={() => executer(x.id, { statut: 'en_cours' })}>Commencer</Button>
                        )}
                        {x.statut === 'en_cours' && (
                          <Button size="sm" variant="secondary" onClick={() => setFin(x)}>Terminer</Button>
                        )}
                        <Button size="sm" variant="quiet" onClick={() => setAnnulation(x)}>Annuler</Button>
                      </div>
                    ) : null) },
                ]}
              />
            </div>
          )}
          <p className="pied">
            Une alerte ne se clôture pas tant qu’un de ses bons reste ouvert, sauf choix
            explicite consigné au journal.
          </p>
        </section>

        {choisi ? (
          <aside className="panneau st" aria-label={`Bon ${choisi.id}`}>
            <div className="lg">
              <b className="mono bon-numero">{choisi.id}</b>
              <span className={`etat${choisi.statut === 'en_cours' ? ' plein' : ''}`}>{STATUTS[choisi.statut]}</span>
            </div>
            <div>
              <div className="h3">Diagnostic figé à {heure(choisi.cree_le * 1000)}</div>
              <div className="action bon-diagnostic">
                <p className="action-texte">
                  {D.parId[choisi.equipement]?.nom || choisi.equipement}
                  {Number.isFinite(diag.t_mesuree) ? ` : ${String(diag.t_mesuree.toFixed(1)).replace('.', ',')} °C` : ''}
                  {Number.isFinite(diag.t_attendue) ? ` pour ${String(diag.t_attendue.toFixed(1)).replace('.', ',')} °C attendus` : ''}.
                  {diag.cause ? ` Cause probable : ${diag.cause}${diag.cause_probabilite != null ? ` (${Math.round(diag.cause_probabilite * 100)} %)` : ''}.` : ''}
                </p>
                {diag.action && <p className="petit">{diag.action}</p>}
              </div>
            </div>
            {choisi.consigne && (
              <div><div className="h3">Consigne{choisi.cree_par ? ` de ${choisi.cree_par}` : ''}</div><p>{choisi.consigne}</p></div>
            )}
            {choisi.travaux && (
              <div><div className="h3">Travaux réalisés</div><p>{choisi.travaux}</p></div>
            )}
            {(choisi.journal || []).length > 0 && (
              <div>
                <div className="h3">Depuis</div>
                <ol className="hist">
                  {choisi.journal.map((j, i) => (
                    <li key={i}><span className="h">{heure(j.le * 1000)}</span>
                      <span>{JOURNAL[j.quoi] || j.quoi}{j.par ? ` · ${j.par}` : ''}</span></li>
                  ))}
                </ol>
              </div>
            )}
            <div className="st8">
              {autorise && choisi.statut === 'en_cours' && (
                <Button variant="primary" onClick={() => setFin(choisi)}>Terminer l’intervention</Button>
              )}
              {autorise && choisi.statut === 'ouvert' && (
                <Button variant="primary" onClick={() => executer(choisi.id, { statut: 'en_cours' })}>Commencer l’intervention</Button>
              )}
              {choisi.alerte && (
                <Button variant="quiet" onClick={() => aller?.('alerte', choisi.alerte)}>Voir l’alerte {choisi.alerte}</Button>
              )}
            </div>
          </aside>
        ) : <aside className="panneau"><p className="note">Choisissez un bon.</p></aside>}
      </div>

      <DialogueFinBon bon={fin} surAnnuler={() => setFin(null)}
        surConfirmer={async (corps) => { if (await executer(fin.id, corps)) setFin(null); }} />

      <Dialog open={Boolean(annulation)} title={annulation ? `Annuler ${annulation.id}` : ''}
        confirmLabel="Annuler le bon" cancelLabel="Revenir"
        confirmDisabled={motif.trim().length < 3}
        onCancel={() => { setAnnulation(null); setMotif(''); }}
        onConfirm={async () => {
          const corps = { statut: 'annule', travaux: `Annulé : ${motif.trim()}` };
          if (await executer(annulation.id, corps)) {
            setAnnulation(null);
            setMotif('');
          }
        }}>
        <Field label="Motif de l’annulation" required>
          <Textarea rows={2} value={motif} onChange={(e) => setMotif(e.target.value)} />
        </Field>
      </Dialog>
    </div>
  );
}
