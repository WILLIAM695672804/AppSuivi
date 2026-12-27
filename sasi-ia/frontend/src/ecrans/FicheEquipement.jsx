import React, { useState } from 'react';

import EnAttente from '../composants/EnAttente.jsx';
import Panneau from '../composants/Panneau.jsx';
import PanneauAssistant from '../composants/PanneauAssistant.jsx';
import PanneauSuspension from '../composants/PanneauSuspension.jsx';
import ReglageSeuils from '../composants/ReglageSeuils.jsx';
import { useDonnees, useSerie } from '../services/donnees.jsx';
import { date, duree, signe } from '../services/format.js';
import {
  Button, Dialog, EmptyState, Field, LEVEL_LABEL, LevelBadge, Select, StatCard, StatusBanner,
  TemperatureChart, Textarea, formatTemperature,
} from '../systeme.js';

// Depuis combien de temps l'échauffement manqué durait-il ? Une durée suffit :
// personne ne relève l'heure exacte d'un défaut constaté à la ronde.
const DEPUIS = [[1, 'la dernière heure'], [4, 'les 4 dernières heures'],
  [12, 'les 12 dernières heures'], [24, 'les 24 dernières heures']];

export default function FicheEquipement({ id, aller }) {
  const D = useDonnees();
  const [signalement, setSignalement] = useState(false);
  const [constat, setConstat] = useState('');
  const [heures, setHeures] = useState('4');
  const [retour, setRetour] = useState(null);
  const eq = D.parId[id];
  // Les crochets React s'appellent toujours, même quand l'équipement est inconnu.
  const alerte = D.alertes.find((a) => a.equipement === id);
  const donnees = useSerie(eq, { heures: 24, derive: alerte?.derive ?? 0,
    depuis: 4 * 3600 * 1000 });

  if (!eq) {
    return (
      <div className="ecran">
        <h1>Équipement introuvable</h1>
        <EmptyState title="Cet équipement n’existe pas" tone="neutral">
          Vérifiez son identifiant dans la liste des équipements.
        </EmptyState>
      </div>
    );
  }

  const derniere = donnees?.mesure.length ? donnees.mesure[donnees.mesure.length - 1].v : null;
  const attendue = donnees?.attendu.length ? donnees.attendu[donnees.attendu.length - 1].v : null;
  const ecart = (derniere !== null && attendue !== null) ? derniere - attendue : null;
  const passees = D.historique.filter((a) => a.equipement === id);
  // « Va bien » exige aussi un écart modeste : un équipement à forte dispersion
  // habituelle peut rester sans alerte avec +24 °C, ce qui ne se dit pas « bien ».
  const amplitude = Math.max((eq.plageHaute ?? 0) - (eq.plageBasse ?? 0), 20);
  const ecartNotable = ecart !== null && Math.abs(ecart) >= Math.max(5, 0.1 * amplitude);
  const bonEtat = eq.niveau === 'normal' && !ecartNotable;
  const titreEtat = bonEtat ? 'Cet équipement va bien, et voici pourquoi'
    : eq.niveau === 'normal' ? `Aucune alerte, mais un écart de ${signe(ecart)} °C à suivre`
      : `${eq.nom}, en ${LEVEL_LABEL[eq.niveau]?.toLowerCase()}`;
  const nomDansTitre = !bonEtat && eq.niveau !== 'normal';

  return (
    <div className="ecran">
      <div><button type="button" className="lien" onClick={() => aller('equipements')}>‹ Équipements</button></div>

      <section className={`hero compact${eq.niveau === 'urgence' ? ' urgence' : ''}`}>
        <LevelBadge level={eq.niveau} size="lg" tone={eq.niveau === 'urgence' ? 'solid' : 'soft'} />
        <div className="hero-texte">
          <h1>{titreEtat}</h1>
          <p>{nomDansTitre ? '' : `${eq.nom} · `}{eq.id} · Zone {eq.zone} · {D.familles[eq.famille]} · criticité {eq.criticite} sur 3</p>
        </div>
        {alerte ? (
          <Button variant="secondary" size="lg" onClick={() => aller('alerte', alerte.id)}>
            Voir l’alerte {alerte.id}
          </Button>
        ) : (
          <Button variant="secondary" size="lg" onClick={() => aller('suivi')}>Ouvrir le suivi</Button>
        )}
      </section>

      {eq.enApprentissage ? (
        <StatusBanner kind="apprentissage" title="Période d’apprentissage en cours">
          Le système observe cet équipement depuis {eq.joursApprentissage ?? 0} jours sur 28.
          Seuls les seuils fixes le protègent d’ici là.
        </StatusBanner>
      ) : (
        <StatusBanner kind="apprentissage" title="Période d’apprentissage terminée">
          La plage normale est apprise sur quatre semaines d’observation.
          {eq.finApprentissage && ` Terminée le ${date(eq.finApprentissage)}.`}
        </StatusBanner>
      )}

      <div className="large">
        <div className="st">
          <section className="panneau st">
            <div className="g3">
              <StatCard label="Mesurée" size="lg" unit="°C" level={eq.niveau}
                value={derniere === null ? '—' : formatTemperature(derniere)} />
              <StatCard label="Attendue" size="lg" unit="°C"
                value={attendue === null ? '—' : formatTemperature(attendue)} />
              <StatCard label="Écart" size="lg" unit="°C"
                value={ecart === null ? '—' : formatTemperature(ecart)}
                delta={ecart === null ? undefined
                  : { text: `${signe(ecart)} °C`, direction: ecart >= 0 ? 'up' : 'down' }} />
            </div>
            {eq.niveau === 'normal' && ecartNotable && (
              <p className="note">
                L’IA n’alerte qu’au-delà de l’écart habituel de cet équipement, confirmé dans
                la durée. Cet écart reste en deçà, mais mérite un coup d’œil.
              </p>
            )}
            <div className="st8">
              <div className="h3">Position entre la plage normale et les seuils fixes</div>
              <ReglageSeuils equipement={eq} mesuree={derniere} attendue={attendue} />
            </div>
          </section>

          <Panneau titre="24 dernières heures">
            {!donnees ? <EnAttente hauteur={260} /> : (
              <TemperatureChart
                series={[{ id: eq.id, label: eq.nom, points: donnees.mesure }]}
                expected={{ points: donnees.attendu }}
                normalRange={[eq.plageBasse, eq.plageHaute]}
                thresholds={[
                  { level: 'inspection', value: eq.seuilInspection },
                  { level: 'urgence', value: eq.seuilUrgence },
                ]}
                height={260}
              />
            )}
          </Panneau>

          <Panneau titre="Historique des alertes et des interventions">
            {passees.length === 0 ? (
              <p className="note">Aucune alerte enregistrée : cet équipement n’a jamais déclenché d’alerte.</p>
            ) : (
              <ol className="hist hist-actions">
                {passees.map((a) => (
                  <li key={a.id}>
                    <span className="h">{date(a.debut)}</span>
                    <span>
                      <b>{a.id}</b> · {LEVEL_LABEL[a.niveau]} · {duree(a.debut, a.fin, D.maintenant)}
                      {' · '}justifiée : {a.justifiee === true ? 'oui' : a.justifiee === false ? 'non' : '—'}
                      {a.compteRendu ? ` · ${a.compteRendu}` : ''}
                    </span>
                    <Button size="sm" variant="quiet" onClick={() => aller('alerte', a.id)}>Revoir l’alerte</Button>
                  </li>
                ))}
              </ol>
            )}
          </Panneau>
        </div>

        <aside className="st">
          <Panneau titre="Agir">
            <div className="st8">
              <PanneauSuspension equipement={eq} />
              <Button variant="quiet" onClick={() => setSignalement(true)}>
                Signaler un échauffement non détecté
              </Button>
            </div>
            {retour && <p className="note">{retour}</p>}
            <p className="pied">Une urgence sur seuil fixe passe toujours, même en maintenance ou en sommeil.</p>
          </Panneau>

          <Panneau titre="Identité">
            <dl className="dl">
              <dt>Caméra</dt><dd>{eq.camera || '—'}</dd>
              <dt>Criticité</dt><dd>{eq.criticite} sur 3</dd>
              <dt>Mise en température</dt><dd>{eq.tempsMontee ?? '—'} min</dd>
              <dt>Plage normale</dt><dd>{eq.plageBasse} à {eq.plageHaute} °C</dd>
              <dt>Seuil d’inspection</dt><dd>{eq.seuilInspection} °C</dd>
              <dt>Seuil d’urgence</dt><dd>{eq.seuilUrgence} °C</dd>
              <dt>Apprentissage</dt>
              <dd>{eq.enApprentissage ? `en cours, ${eq.joursApprentissage ?? 0} jours sur 28`
                : eq.finApprentissage ? `terminé le ${date(eq.finApprentissage)}` : 'terminé'}</dd>
            </dl>
            {eq.remarque && <p className="pied">{eq.remarque}</p>}
          </Panneau>

          <PanneauAssistant equipement={eq} />
        </aside>
      </div>

      <Dialog
        open={signalement}
        title="Signaler un échauffement non détecté"
        confirmLabel="Signaler"
        cancelLabel="Annuler"
        confirmDisabled={!constat}
        onCancel={() => setSignalement(false)}
        onConfirm={() => {
          const fin = Date.now() / 1000;
          D.signalerManque(eq.id, {
            par: D.session.nom, motif: constat,
            debut: fin - Number(heures) * 3600, fin,
          })
            .then(() => setRetour('Signalement enregistré : il sera pris en compte au '
              + 'prochain entraînement du modèle.'))
            .catch((souci) => setRetour(`Signalement impossible : ${souci.message}`));
          setSignalement(false);
          setConstat('');
        }}
      >
        <p>
          Vous avez constaté une chauffe anormale que le système n’a pas signalée.
          Le modèle apprendra à ne plus considérer cette période comme normale.
        </p>
        <Field label="Ce qui a été constaté" required>
          <Textarea rows={3} value={constat}
            onChange={(e) => setConstat(e.target.value)} />
        </Field>
        <Field label="Sur quelle période ?" required>
          <Select value={heures} onChange={(e) => setHeures(e.target.value)}>
            {DEPUIS.map(([valeur, libelle]) => (
              <option key={valeur} value={valeur}>{libelle}</option>
            ))}
          </Select>
        </Field>
      </Dialog>
    </div>
  );
}
