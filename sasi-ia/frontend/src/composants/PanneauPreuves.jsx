import React, { useEffect, useState } from 'react';

import { useDonnees } from '../services/donnees.jsx';
import { Button, TemperatureChart } from '../systeme.js';
import Panneau from './Panneau.jsx';

/**
 * Preuves d'une alerte (A-03, A-11) : image thermique figée au déclenchement,
 * relecture des minutes autour du déclenchement, rapport d'incident.
 */
export default function PanneauPreuves({ alerte, equipement }) {
  const D = useDonnees();
  const [relecture, setRelecture] = useState(null);
  const [imageAbsente, setImageAbsente] = useState(false);
  const urlImage = D.urlImage?.(alerte.id);
  const urlRapport = D.urlRapport?.(alerte.id);

  useEffect(() => {
    let vivant = true;
    D.relecture?.(alerte.id, 15)
      .then((resultat) => { if (vivant) setRelecture(resultat); })
      .catch(() => { if (vivant) setRelecture(null); });
    return () => { vivant = false; };
  }, [alerte.id]);

  const points = (relecture?.points || []).filter((p) => p.mesuree !== null);
  return (
    <Panneau titre="Preuves" complement="figées au déclenchement">
      {urlImage && !imageAbsente ? (
        <figure className="image-thermique">
          <img src={urlImage} alt={`Image thermique de ${equipement.nom} au déclenchement`}
            onError={() => setImageAbsente(true)} />
          <figcaption className="note">Figée au déclenchement, recadrée sur l’équipement.</figcaption>
        </figure>
      ) : (
        <p className="note">
          Aucune image : la caméra n’en a pas transmis au déclenchement de l’alerte.
        </p>
      )}

      {points.length > 1 ? (
        <TemperatureChart
          series={[{ id: equipement.id, label: 'Mesure',
            points: points.map((p) => ({ t: p.secondes * 1000, v: p.mesuree })) }]}
          expected={{ points: points.filter((p) => p.attendue !== null)
            .map((p) => ({ t: p.secondes * 1000, v: p.attendue })) }}
          height={200}
          caption="Relecture : 15 minutes avant et après le déclenchement."
        />
      ) : (
        <p className="note">Relecture indisponible : aucune mesure conservée pour cette période.</p>
      )}

      {urlRapport && (
        <Button variant="quiet" size="sm"
          onClick={() => window.open(urlRapport, '_blank', 'noopener')}>
          {alerte.etat === 'cloturee' ? 'Rapport d’incident' : 'Rapport d’incident (provisoire)'}
        </Button>
      )}
    </Panneau>
  );
}
