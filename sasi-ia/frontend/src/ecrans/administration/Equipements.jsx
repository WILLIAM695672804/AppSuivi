import React, { useState } from 'react';

import ActionAdmin from '../../composants/ActionAdmin.jsx';
import ChampRecherche from '../../composants/ChampRecherche.jsx';
import Panneau from '../../composants/Panneau.jsx';
import { useDonnees } from '../../services/donnees.jsx';
import {
  Button, DataTable, EmptyState, Field, LevelBadge, Select, TextInput,
} from '../../systeme.js';

/** Administration des équipements : fiche, criticité, seuils, maintenance. */
export default function Equipements() {
  const D = useDonnees();
  const [recherche, setRecherche] = useState('');
  const [modifie, setModifie] = useState(null);      // équipement en cours de modification
  const [brouillon, setBrouillon] = useState({});

  const lignes = D.equipements.filter((e) => {
    const texte = `${e.id} ${e.nom} ${e.famille} zone ${e.zone}`.toLowerCase();
    return texte.includes(recherche.toLowerCase());
  });

  const ouvrir = (equipement) => {
    setModifie(equipement);
    setBrouillon({
      criticite: String(equipement.criticite),
      seuilInspection: String(equipement.seuilInspection),
      seuilUrgence: String(equipement.seuilUrgence),
    });
  };

  const enregistrer = () => {
    // Les modifications sont locales tant que le service correspondant n'existe
    // pas côté serveur ; elles montrent le parcours complet.
    Object.assign(modifie, {
      criticite: Number(brouillon.criticite),
      seuilInspection: Number(brouillon.seuilInspection),
      seuilUrgence: Number(brouillon.seuilUrgence),
    });
    setModifie(null);
  };

  const incoherent = Number(brouillon.seuilInspection) >= Number(brouillon.seuilUrgence);

  return (
    <div className="onglet-contenu">
      <ActionAdmin>
        <div className="recherche-admin"><ChampRecherche valeur={recherche} surChangement={setRecherche} /></div>
      </ActionAdmin>
      <div className="large adm-large">
        <Panneau titre="Équipements surveillés" complement={`${lignes.length} sur ${D.equipements.length}`}>
          <div className="defile">
            <DataTable
              rowKey="id"
              rows={lignes}
              selectedKey={modifie?.id}
              onRowOpen={ouvrir}
              columns={[
                { key: 'niveau', label: 'Niveau', width: 120,
                  render: (e) => <LevelBadge level={e.niveau} size="sm" /> },
                { key: 'nom', label: 'Équipement', render: (e) => (
                  <div className="deux"><b>{e.nom}</b><span>{e.id} · zone {e.zone} · {D.familles[e.famille]}</span></div>
                ) },
                { key: 'criticite', label: 'Criticité', width: 90, render: (e) => `${e.criticite} sur 3` },
                { key: 'plage', label: 'Plage normale', width: 120, align: 'right',
                  render: (e) => <span className="sans-coupure">{e.plageBasse} à {e.plageHaute} °C</span> },
                { key: 'seuils', label: 'Seuils', width: 120, align: 'right',
                  render: (e) => <span className="sans-coupure">{e.seuilInspection} / {e.seuilUrgence} °C</span> },
                { key: 'actions', label: '', width: 100, render: (e) => (
                  <Button size="sm" variant="quiet"
                    onClick={(evenement) => { evenement.stopPropagation(); ouvrir(e); }}>
                    Modifier
                  </Button>
                ) },
              ]}
              empty={<EmptyState title="Aucun équipement ne correspond" tone="neutral">
                Essayez un autre mot, ou effacez la recherche.
              </EmptyState>}
            />
          </div>
        </Panneau>

        {modifie ? (
          <aside className="panneau st" aria-label={`Modifier ${modifie.id}`}>
            <div className="ph"><h2>Modifier {modifie.nom.charAt(0).toLowerCase() + modifie.nom.slice(1)}</h2></div>
            <p className="petit mono">{modifie.id}</p>
            <Field label="Criticité" hint="1 : faible · 2 : moyenne · 3 : élevée" required>
              <Select value={brouillon.criticite}
                onChange={(e) => setBrouillon({ ...brouillon, criticite: e.target.value })}>
                <option value="1">1 sur 3</option>
                <option value="2">2 sur 3</option>
                <option value="3">3 sur 3</option>
              </Select>
            </Field>
            <Field label="Seuil d’inspection (°C)" required>
              <TextInput type="number" value={brouillon.seuilInspection}
                onChange={(e) => setBrouillon({ ...brouillon, seuilInspection: e.target.value })} />
            </Field>
            <Field
              label="Seuil d’urgence (°C)"
              required
              error={incoherent ? 'Le seuil d’urgence doit être supérieur au seuil d’inspection.'
                : undefined}
            >
              <TextInput type="number" value={brouillon.seuilUrgence}
                onChange={(e) => setBrouillon({ ...brouillon, seuilUrgence: e.target.value })} />
            </Field>
            <p className="pied">
              Ces seuils sont le filet de sécurité : ils s’appliquent même pendant la
              période d’apprentissage.
            </p>
            <div className="lg">
              <Button variant="primary" disabled={incoherent} onClick={enregistrer}>Enregistrer</Button>
              <Button variant="quiet" onClick={() => setModifie(null)}>Annuler</Button>
            </div>
          </aside>
        ) : (
          <aside className="panneau">
            <p className="note">Choisissez un équipement pour modifier sa criticité et ses seuils fixes.</p>
          </aside>
        )}
      </div>
    </div>
  );
}
