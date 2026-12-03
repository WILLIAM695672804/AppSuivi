import React, { useEffect, useState } from 'react';

import Panneau from '../../composants/Panneau.jsx';
import { useDonnees } from '../../services/donnees.jsx';
import { pourcentage } from '../../services/format.js';
import { DataTable, EmptyState } from '../../systeme.js';

const FAMILLES = {
  MOT: 'Moteurs', CHD: 'Chaudières', ARM: 'Armoires électriques', POM: 'Pompes',
  RES: 'Résistances',
};

/**
 * Bibliothèque des signatures de défaillance (I-02) : les formes de montée
 * que l'IA rapproche pour proposer une cause probable, la part attendue de
 * chaque défaut par famille et l'écart type qui le caractérise.
 *
 * Consultation seule : elle est tirée du code et des essais, et se corrige
 * par les causes constatées saisies à la clôture des alertes.
 */
export default function Signatures() {
  const D = useDonnees();
  const [bibliotheque, setBibliotheque] = useState(null);
  const [erreur, setErreur] = useState(null);

  useEffect(() => {
    D.causes?.().then(setBibliotheque)
      .catch((souci) => setErreur(souci.message || String(souci)));
  }, []);

  if (erreur) return <p className="note" role="alert">{erreur}</p>;
  if (!bibliotheque) return <p className="note">Chargement…</p>;
  const signatures = bibliotheque.signatures || {};
  if (!Object.keys(signatures).length) {
    return (
      <EmptyState title="Bibliothèque indisponible" tone="neutral">
        Le serveur de l’application est nécessaire pour la consulter.
      </EmptyState>
    );
  }

  const lignes = Object.entries(signatures).map(([type, s]) => ({
    type, ...s,
    familles: Object.entries(bibliotheque.par_famille || {})
      .filter(([, defauts]) => defauts[type])
      .map(([famille, defauts]) => ({
        famille, part: defauts[type][0], plancher: defauts[type][1] })),
    froid: Boolean(bibliotheque.froid?.[type]),
  }));

  return (
    <>
      <Panneau titre="Signatures de défaillance"
        complement="formes de montée rapprochées par l’IA pour proposer une cause">
        <DataTable
          rowKey="type"
          rows={lignes}
          columns={[
            { key: 'libelle', label: 'Défaut' },
            { key: 'familles', label: 'Familles concernées (part attendue)', render: (l) => (
              l.froid ? 'Toutes (dérive vers le froid)'
                : l.familles.map((f) => (
                  `${FAMILLES[f.famille] || f.famille} ${pourcentage(f.part * 100)}`))
                  .join(' · ') || '—') },
            { key: 'action', label: 'Action conseillée' },
          ]}
        />
      </Panneau>
      <p className="note">
        Une cause n’est proposée que si son rapprochement dépasse 40 % ; en deçà,
        la fiche affiche « cause indéterminée ». Quand deux formes restent indiscernables
        (inertie de l’équipement), la fiche les cite ensemble. Les causes constatées sur le terrain,
        saisies à la clôture, servent à mesurer la justesse de ces propositions.
      </p>
    </>
  );
}
