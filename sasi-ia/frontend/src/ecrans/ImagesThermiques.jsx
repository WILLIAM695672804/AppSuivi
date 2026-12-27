import React, { useEffect, useMemo, useState } from 'react';

import Panneau from '../composants/Panneau.jsx';
import { useDonnees } from '../services/donnees.jsx';
import { depuis } from '../services/format.js';
import { Button, Chip, EmptyState, LevelBadge } from '../systeme.js';

// Repère des contours, le même que dans l'administration des caméras.
const LARGEUR = 640;
const HAUTEUR = 480;
const RAFRAICHISSEMENT_MS = 10000;

/** Dernière image reçue d'une caméra, relue toutes les dix secondes. */
function useImageCamera(camera, actif) {
  const [image, setImage] = useState(null);
  useEffect(() => {
    if (!camera || !actif) { setImage(null); return undefined; }
    let vivant = true;
    let adresse = null;
    const charger = () => fetch(`/api/cameras/${encodeURIComponent(camera)}/image`,
      { credentials: 'same-origin' })
      .then(async (reponse) => {
        if (!vivant) return;
        if (!reponse.ok) { setImage(null); return; }
        const nouvelle = URL.createObjectURL(await reponse.blob());
        if (!vivant) { URL.revokeObjectURL(nouvelle); return; }
        if (adresse) URL.revokeObjectURL(adresse);
        adresse = nouvelle;
        setImage({ adresse, simulee: reponse.headers.get('X-Sasi-Simulee') === '1',
          instant: Number(reponse.headers.get('X-Sasi-Instant')) * 1000 });
      })
      .catch(() => { if (vivant) setImage(null); });
    charger();
    const minuteur = setInterval(charger, RAFRAICHISSEMENT_MS);
    return () => { vivant = false; clearInterval(minuteur); if (adresse) URL.revokeObjectURL(adresse); };
  }, [camera, actif]);
  return image;
}

/** Images thermiques : la dernière vue de chaque caméra, avec les contours des équipements. */
export default function ImagesThermiques({ aller }) {
  const D = useDonnees();
  const cameras = D.cameras || [];
  const [camera, setCamera] = useState(cameras[0]?.id ?? null);
  const [avecContours, setAvecContours] = useState(true);
  const [contours, setContours] = useState([]);
  const image = useImageCamera(camera, D.mode === 'serveur');

  useEffect(() => {
    if (!camera || !D.contours) return undefined;
    let vivant = true;
    D.contours(camera).then((fiche) => vivant && setContours(fiche?.contours || []))
      .catch(() => vivant && setContours([]));
    return () => { vivant = false; };
  }, [camera]);

  const choisie = cameras.find((c) => c.id === camera);
  const visibles = useMemo(
    () => D.equipements.filter((e) => e.camera === camera), [D.equipements, camera]);
  const muettes = cameras.filter((c) => c.etat === 'muette').length;
  const alerte = D.alertes.find((a) => visibles.some((e) => e.id === a.equipement));

  if (!choisie) {
    return (
      <div className="ecran">
        <div className="titre"><h1>Images thermiques</h1></div>
        <EmptyState title="Aucune caméra déclarée" tone="neutral">
          Déclarez les caméras du site dans l’administration, onglet « Caméras et zones ».
        </EmptyState>
      </div>
    );
  }

  const nomZone = D.zones?.[choisie.zone] || (choisie.zone ? `Zone ${choisie.zone}` : '');
  const caracteristiques = [choisie.modele, choisie.distance ? `${choisie.distance} m` : null,
    choisie.emissivite ? `émissivité ${String(choisie.emissivite).replace('.', ',')}` : null]
    .filter(Boolean).join(', ');

  return (
    <div className="ecran">
      <div className="titre">
        <h1>Images thermiques</h1>
        <span className="sous">
          {cameras.length} caméra{cameras.length > 1 ? 's' : ''}
          {muettes ? `, ${muettes} muette${muettes > 1 ? 's' : ''}` : ''}
        </span>
      </div>
      <div className="deux-colonnes deux-colonnes-large">
        <Panneau titre={`${choisie.id}${nomZone ? ` · ${nomZone}` : ''}`}
          complement={caracteristiques || undefined}
          actions={<Chip label="Contours" selected={avecContours}
            onClick={() => setAvecContours(!avecContours)} />}>
          {image ? (
            <svg className="image-thermique" viewBox={`0 0 ${LARGEUR} ${HAUTEUR}`} role="img"
              aria-label={`Dernière image de ${choisie.id}`}>
              <image href={image.adresse} x="0" y="0" width={LARGEUR} height={HAUTEUR}
                preserveAspectRatio="none" />
              {avecContours && contours.map((c) => {
                const eq = D.parId[c.equipement];
                return (
                  <g key={c.equipement} className={`contour-vue niveau-${eq?.niveau || 'normal'}`}>
                    <polygon points={c.points.map((p) => p.join(',')).join(' ')} />
                    {c.points[0] && (
                      <text x={c.points[0][0] + 4} y={c.points[0][1] - 6}>{eq?.nom || c.equipement}</text>
                    )}
                  </g>
                );
              })}
            </svg>
          ) : (
            <EmptyState title="Aucune image reçue de cette caméra" tone="neutral">
              {choisie.etat === 'muette'
                ? 'La caméra est muette : vérifiez son alimentation et son raccordement réseau.'
                : 'Les images s’affichent dès que la caméra en transmet au serveur.'}
            </EmptyState>
          )}
          <div className="lg petit">
            <span>
              {image ? `Dernière image ${depuis(image.instant, D.maintenant)}` : 'Pas d’image'}
              {image?.simulee ? ' (image simulée par le jumeau)' : ''}
            </span>
            <span>{contours.length} contour{contours.length > 1 ? 's' : ''} tracé{contours.length > 1 ? 's' : ''}</span>
            {alerte && (
              <div className="fin">
                <Button variant="secondary" size="sm" onClick={() => aller?.('alerte', alerte.id)}>
                  Voir l’alerte {alerte.id}
                </Button>
              </div>
            )}
          </div>
        </Panneau>
        <div>
          <Panneau titre="Équipements visibles">
            {visibles.length === 0 ? <p className="note">Aucun équipement rattaché à cette caméra.</p>
              : visibles.map((e) => (
                <button key={e.id} type="button" className="ligne clic"
                  onClick={() => aller?.('equipement', e.id)}>
                  <LevelBadge level={e.niveau} size="sm" iconOnly />
                  <span className="corps">
                    <b>{e.nom}</b>
                    <span className="petit">
                      {e.plageBasse != null ? ` plage normale ${e.plageBasse} à ${e.plageHaute} °C` : e.id}
                    </span>
                  </span>
                </button>
              ))}
          </Panneau>
          <Panneau titre="Toutes les caméras">
            <div className="st8">
              {cameras.map((c) => (
                <button key={c.id} type="button" aria-pressed={c.id === camera}
                  className={`clic${c.id === camera ? ' actif' : ''}`} onClick={() => setCamera(c.id)}>
                  <span className="lg">
                    <span className="mono">{c.id}</span>
                    <span>{D.zones?.[c.zone] || ''}</span>
                    <span className={c.etat === 'muette' ? 'etat tech fin' : 'petit fin'}>
                      {c.etat === 'muette' ? 'Muette' : c.id === camera ? 'affichée' : 'en service'}
                    </span>
                  </span>
                </button>
              ))}
            </div>
          </Panneau>
        </div>
      </div>
    </div>
  );
}
