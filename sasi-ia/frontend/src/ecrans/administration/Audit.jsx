import React, { useEffect, useState } from 'react';

import Panneau from '../../composants/Panneau.jsx';
import { useDonnees } from '../../services/donnees.jsx';
import { libelleAction } from '../../services/libellesAudit.js';
import { Button, DataTable, EmptyState } from '../../systeme.js';


function Sceau({ sceau }) {
  const texte = `n=${sceau.entrees} · empreinte=${sceau.derniere_empreinte} · clé=${
    sceau.cle ? 'oui' : 'non'} · le=${sceau.le}`;
  return (
    <div className="sceau-copie">
      <input className="sasi-input" readOnly value={texte} aria-label="Sceau à recopier"
        onFocus={(e) => e.target.select()} />
      <Button variant="secondary" size="sm"
        onClick={() => navigator.clipboard?.writeText(texte)}>Copier</Button>
    </div>
  );
}

/**
 * Journal d'audit : qui a fait quoi, quand, depuis où.
 *
 * Chaque entrée scelle la précédente : la vérification recalcule toute la
 * chaîne et dit où elle se rompt. Le sceau affiché est à recopier hors du
 * serveur, pour qu'un journal raccourci soit lui aussi décelable.
 */
export default function Audit() {
  const D = useDonnees();
  const [entrees, setEntrees] = useState(null);
  const [bilan, setBilan] = useState(null);
  const [erreur, setErreur] = useState(null);

  useEffect(() => {
    D.audit(300).then(setEntrees).catch((souci) => setErreur(souci.message));
  }, []);

  const verifier = () => {
    setErreur(null);
    D.verifierAudit().then(setBilan).catch((souci) => setErreur(souci.message));
  };

  return (
    <div className="onglet-contenu">
      <section className="panneau grand st">
        <div className="lg">
          <div className="audit-tete">
            <h2 className="titre-fort">{!bilan ? 'Intégrité du journal' : bilan.intact ? 'Journal intact' : 'Journal altéré'}</h2>
            <p className="sous">
              {bilan?.intact ? `${bilan.entrees} entrées vérifiées : aucune ligne modifiée, supprimée ou déplacée.`
                : 'La vérification recalcule l’empreinte de chaque entrée : une ligne modifiée, supprimée ou déplacée est signalée avec son numéro.'}
            </p>
          </div>
          <Button variant="primary" onClick={verifier}>Vérifier le journal</Button>
        </div>
        {erreur && <p className="note" role="alert">{erreur}</p>}
        {bilan && (bilan.intact ? (
          <div className="action" role="status">
            <h3>Sceau à recopier hors du serveur</h3>
            <p className="petit">Carnet, courriel : il prouve plus tard que rien n’a été réécrit.</p>
            <Sceau sceau={bilan.sceau} />
          </div>
        ) : (
          <p role="alert">
            <strong>Journal altéré</strong> à l’entrée {bilan.rupture?.n} :
            {' '}{bilan.rupture?.motif}.
          </p>
        ))}
      </section>

      <Panneau titre="Dernières actions" complement={entrees ? `${entrees.length} entrées · chaque entrée scelle la précédente` : ''}>
        {!entrees || entrees.length === 0 ? (
          <EmptyState title="Aucune entrée" tone="neutral">
            Les actions des comptes apparaîtront ici.
          </EmptyState>
        ) : (
          <DataTable
            rowKey="n"
            rows={entrees}
            columns={[
              { key: 'n', label: 'N°', width: 70, numeric: true, align: 'right' },
              { key: 'horodatage', label: 'Quand (UTC)', width: 190 },
              { key: 'utilisateur', label: 'Compte', width: 130,
                render: (e) => e.utilisateur || '—' },
              { key: 'action', label: 'Action',
                render: (e) => libelleAction(e.action) },
              { key: 'cible', label: 'Cible', render: (e) => e.cible || '—' },
              { key: 'reussi', label: 'Résultat', width: 110,
                render: (e) => (e.reussi ? 'accepté' : 'refusé') },
              { key: 'adresse', label: 'Poste', width: 140, render: (e) => e.adresse || '—' },
            ]}
          />
        )}
      </Panneau>
    </div>
  );
}
