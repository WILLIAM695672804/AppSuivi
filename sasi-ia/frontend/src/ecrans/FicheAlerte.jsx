import React, { useState } from 'react';

import DialogueCloture from '../composants/DialogueCloture.jsx';
import EnAttente from '../composants/EnAttente.jsx';
import PanneauIntervention from '../composants/PanneauIntervention.jsx';
import PanneauPreuves from '../composants/PanneauPreuves.jsx';
import Panneau from '../composants/Panneau.jsx';
import { useDonnees, useSerie } from '../services/donnees.jsx';
import { depuis, duree, heure, signe } from '../services/format.js';
import { peut, rolesAutorises } from '../services/session.js';
import {
  Button, LEVEL_LABEL, LevelBadge, STATE_LABEL, StatCard, StatusBanner,
  TemperatureChart, formatTemperature,
} from '../systeme.js';

const CLASSES_NETA = {
  normal: 'moins de 1 °C : normal',
  information: '1 à 3 °C : déficience possible',
  inspection: '4 à 15 °C : déficience probable, réparer dès que possible',
  urgence: 'plus de 15 °C : anomalie majeure, réparer sans délai',
};

// Les types d'événements viennent du moteur d'alertes ; on les écrit en clair.
const LIBELLES_EVENEMENT = {
  creation: 'Alerte ouverte',
  montee_de_niveau: 'Montée de niveau',
  acquittement: 'Prise en charge',
  assignation: 'Assignation',
  cloture: 'Clôture',
  escalade: 'Relance',
  sommeil: 'Mise en sommeil',
  maintenance: 'Mise en maintenance',
  permis_feu: 'Permis de feu',
  passe_outre_suspension: 'Seuil fixe d’urgence : suspension outrepassée',
};

/** Couleur de la jauge : les paliers qui commandent les niveaux d'alerte. */
function niveauDuRisque(pourcentage) {
  if (pourcentage >= 90) return 'urgence';
  if (pourcentage >= 75) return 'inspection';
  if (pourcentage >= 50) return 'surveillance';
  if (pourcentage >= 25) return 'information';
  return 'normal';
}

export default function FicheAlerte({ id, aller }) {
  const D = useDonnees();
  const [dialogue, setDialogue] = useState(false);
  const [bons, setBons] = useState([]);

  const alerte = [...D.alertes, ...D.historique].find((a) => a.id === id) || D.alertes[0];
  // Les crochets React s'appellent toujours, même quand l'alerte est introuvable.
  const eq = alerte
    ? D.parId[alerte.equipement] || { id: alerte.equipement, nom: alerte.equipement }
    : null;
  const donnees = useSerie(eq, { heures: 24, derive: alerte?.derive, depuis: 4 * 3600 * 1000 });

  if (!alerte) {
    return <div className="ecran"><h1>Alerte introuvable</h1></div>;
  }
  const ecart = (alerte.tMesuree ?? 0) - (alerte.tAttendue ?? 0);
  const close = alerte.etat === 'cloturee';
  const urgence = alerte.niveau === 'urgence' && !close;
  const causes = alerte.causes?.length ? alerte.causes
    : alerte.cause ? [{ type: 'cause', libelle: alerte.cause, probabilite: alerte.causeProbabilite }] : [];
  const cloture = (alerte.evenements || []).find((e) => e.type === 'cloture');
  const aPrevision = !close && alerte.risque !== null && alerte.risque !== undefined;

  return (
    <div className="ecran">
      <div><button type="button" className="lien" onClick={() => aller('alertes')}>‹ Alertes</button></div>

      <div className="large fiche">
        <section className={`panneau carte-fiche carte-alerte${urgence ? ' urgence' : ''}`}>
          <div>
            <div className="tete">
              <h1>{eq.nom}</h1>
              <LevelBadge level={alerte.niveau} tone="solid" />
            </div>
            <p>
              {alerte.id} · {eq.id} · Zone {eq.zone} · {STATE_LABEL[alerte.etat]?.toLowerCase()}
              {alerte.assignee ? ` à ${alerte.assignee}` : ''} · {depuis(alerte.debut, D.maintenant)}
              {alerte.relance ? ' · relance envoyée' : ''}
            </p>
          </div>
          {!close && (
            <div className="lg boutons">
              {alerte.etat === 'ouverte' && peut(D.session, 'prendre_en_charge') && (
                <Button variant="primary" size="sm"
                  onClick={() => D.action(alerte.equipement, 'acquitter', { par: D.session.nom })}>
                  Prendre en charge
                </Button>
              )}
              {peut(D.session, 'assigner') && (
                <Button variant="secondary" size="sm"
                  onClick={() => D.action(alerte.equipement, 'assigner',
                    { par: D.session.nom, a_qui: 'technicien' })}>
                  {alerte.assignee ? 'Réassigner' : 'Assigner à un technicien'}
                </Button>
              )}
              {peut(D.session, 'cloturer') && (
                <Button variant="secondary" size="sm" onClick={() => setDialogue(true)}>Clôturer</Button>
              )}
            </div>
          )}
        </section>

        <div className="st fiche-corps">
          <section className="panneau st">
            <p className="raison">{alerte.raison}</p>
            {alerte.action && (
              <div className="action">
                <h3>{close ? 'Action qui était conseillée' : urgence ? 'Action conseillée, maintenant' : 'Action conseillée'}</h3>
                <p>{alerte.action}</p>
              </div>
            )}
            <div className="g3">
              <StatCard label="Température mesurée" size="lg" unit="°C"
                value={formatTemperature(alerte.tMesuree)} />
              <StatCard label="Température attendue" size="lg" unit="°C"
                value={formatTemperature(alerte.tAttendue)} />
              <StatCard label="Écart" size="lg" unit="°C"
                value={formatTemperature(ecart)}
                delta={{ text: `${signe(ecart)} °C`, direction: ecart >= 0 ? 'up' : 'down' }} />
            </div>
            {!close && !peut(D.session, 'cloturer') && (
              <p className="pied">
                Clôture réservée au rôle {rolesAutorises('cloturer')} : c’est la personne
                intervenue qui dit si l’alerte était justifiée.
              </p>
            )}
          </section>

          <Panneau titre="24 dernières heures" complement="la période de l’alerte est marquée sur la courbe">
            {!donnees ? <EnAttente hauteur={280} /> : (
              <TemperatureChart
                series={[{ id: eq.id, label: eq.nom, points: donnees.mesure }]}
                expected={{ points: donnees.attendu }}
                normalRange={[eq.plageBasse, eq.plageHaute]}
                thresholds={[
                  { level: 'inspection', value: eq.seuilInspection },
                  { level: 'urgence', value: eq.seuilUrgence },
                ]}
                periods={[{ from: alerte.debut, to: alerte.fin || D.maintenant,
                  level: alerte.niveau }]}
                height={280}
                caption="Mesure en trait plein, température attendue en pointillé."
              />
            )}
          </Panneau>

          <div className="g2">
            <Panneau titre="Diagnostic" complement="à confirmer sur place">
              {alerte.mesureFiable === false && (
                <StatusBanner kind="technique" title="Mesure peu fiable">
                  {alerte.fiabilite || 'Surface trop réfléchissante pour une mesure sûre.'}
                  {' '}L’alerte est plafonnée à « surveillance », sauf seuil fixe d’urgence.
                </StatusBanner>
              )}
              {causes.length > 0 ? (
                <div className="st8">
                  {causes.map((c, i) => (
                    <div className="barre-l barre-cause" key={c.type || i}>
                      <span>{i === 0 ? (c.libelle || alerte.cause) : `Autre piste : ${String(c.libelle).split(' :')[0]}`}</span>
                      <span className="jauge"><i style={{ width: `${Math.round((c.probabilite || 0) * 100)}%` }} /></span>
                      <span className="v">{c.probabilite != null ? `${Math.round(c.probabilite * 100)} %` : '—'}</span>
                    </div>
                  ))}
                  {alerte.actionCause && <p>{alerte.actionCause}</p>}
                </div>
              ) : <p className="note">Aucune cause proposée : la forme de la montée ne ressemble à aucune signature connue.</p>}
              {alerte.facteurs?.length > 0 && (
                <div className="st8">
                  <div className="h3">Facteurs d’influence</div>
                  {alerte.facteurs.map((f, i) => <p key={i} className="facteur">{f}</p>)}
                </div>
              )}
              {alerte.neta && alerte.neta.ecart != null && (
                <div className="action">
                  <h3>Critère électrique NETA</h3>
                  <p className="action-texte">
                    Écart avec les phases semblables : {formatTemperature(alerte.neta.ecart)} °C,
                    {' '}{CLASSES_NETA[alerte.neta.classe] || alerte.neta.classe}.
                    {!alerte.neta.charge_suffisante && ' Charge inférieure à 40 % : la norme ne s’applique pas pleinement, le classement est plafonné à « information ».'}
                  </p>
                </div>
              )}
              <p className="pied">
                Cause tirée de la forme de la montée, rapprochée d’une bibliothèque de signatures.
                Indiquez la cause constatée à la clôture.
              </p>
            </Panneau>
            <PanneauPreuves alerte={alerte} equipement={eq} />
          </div>
        </div>

        <aside className="st">
          {aPrevision && (
            <Panneau titre="Prévision" className="carte-fiche">
              <div className="lg prevision-jauge">
                <span className="jauge"><i className={`jauge-${niveauDuRisque(alerte.risque)}`}
                  style={{ width: `${alerte.risque}%` }} /></span>
                <b className="mono prevision-chiffre">{alerte.risque} %</b>
              </div>
              <p>
                {alerte.risqueMinutes != null
                  ? `Au rythme actuel, le seuil de ${alerte.risqueSeuil} °C serait atteint dans ${Math.round(alerte.risqueMinutes)} minutes.`
                  : alerte.risqueRaison
                    || `Probabilité d’atteindre ${alerte.risqueSeuil} °C dans les ${Math.round(alerte.risqueHorizon)} prochaines minutes.`}
              </p>
            </Panneau>
          )}
          {close && (
            <Panneau titre="Compte rendu">
              {alerte.compteRendu && <p>{alerte.compteRendu}</p>}
              <dl className="dl">
                <dt>Alerte justifiée</dt>
                <dd>{alerte.justifiee === true ? 'Oui' : alerte.justifiee === false ? 'Non' : '—'}</dd>
                <dt>Cause constatée</dt><dd>{alerte.causeConstatee || '—'}</dd>
                <dt>Durée totale</dt><dd>{duree(alerte.debut, alerte.fin, D.maintenant)}</dd>
                <dt>Clôturée par</dt><dd>{cloture?.par || '—'}</dd>
              </dl>
              <p className="pied">Cette réponse sera exploitée au prochain entraînement.</p>
            </Panneau>
          )}
          <PanneauIntervention alerte={alerte} surBons={setBons} />
          <Panneau titre="Historique de l’alerte">
            <ol className="hist">
              {(alerte.evenements || []).map((e, i) => (
                <li key={i}>
                  <span className="h">{heure(e.t)}</span>
                  <span>
                    {LIBELLES_EVENEMENT[e.type] || e.type}
                    {e.niveau && ` — ${LEVEL_LABEL[e.niveau]}`}
                    {e.par && ` · ${e.par === 'systeme' ? 'système' : e.par}`}
                    {e.a && ` → ${e.a}`}
                  </span>
                </li>
              ))}
            </ol>
          </Panneau>
          <Panneau titre="Aller plus loin">
            <div className="st8">
              {D.mode === 'serveur' && (
                <Button variant="secondary" onClick={() => aller('discussion', `alerte:${alerte.id}`)}>
                  Discuter de cette alerte avec l’IA
                </Button>
              )}
              {peut(D.session, 'boite_noire') && D.mode === 'serveur' && (
                <Button variant="secondary"
                  onClick={() => aller('decisions', `eq:${alerte.equipement}@${Math.round(alerte.debut)}`)}>
                  Pourquoi cette alerte ?
                </Button>
              )}
              <Button variant="quiet" onClick={() => aller('equipement', eq.id)}>Voir l’équipement</Button>
            </div>
          </Panneau>
        </aside>
      </div>

      <DialogueCloture
        alerte={alerte}
        bonOuvert={bons.find((b) => ['ouvert', 'en_cours'].includes(b.statut))}
        ouvert={dialogue}
        surFermeture={() => setDialogue(false)}
        surCloture={(reponse) => D.action(alerte.equipement, 'cloturer',
          { par: D.session.nom, ...reponse })}
      />
    </div>
  );
}
