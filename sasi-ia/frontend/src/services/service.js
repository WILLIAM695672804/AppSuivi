// Source des données de l'interface.
//
// Deux sources, choisies automatiquement :
//   - le serveur de l'application (api/serveur.py), quand il répond ;
//   - les données d'exemple, sinon — mode démonstration.
//
// Les écrans appellent toujours les mêmes fonctions et ignorent laquelle sert.

import { DonneesExemple as D_EXEMPLE } from './donneesExemple.js';
import { utilisateurs as UTILISATEURS_EXEMPLE } from './donneesUtilisateurs.js';

const DELAI_CONTROLE_MS = 2500;

/** Événement émis quand le serveur ne reconnaît plus la session (expirée, fermée). */
export const SESSION_EXPIREE = 'sasi:session-expiree';

/**
 * Événement émis quand le serveur exige de reconfirmer son identité (réponse 428)
 * avant une action sensible. Le composant ConfirmationIdentite le prend en charge
 * (preventDefault), demande phrase et code, puis résout ou rejette la promesse.
 */
export const CONFIRMATION_DEMANDEE = 'sasi:confirmation-demandee';

export function demanderConfirmation() {
  return new Promise((resoudre, rejeter) => {
    const evenement = new CustomEvent(CONFIRMATION_DEMANDEE,
      { cancelable: true, detail: { resoudre, rejeter } });
    const personne = window.dispatchEvent(evenement);
    if (personne) rejeter(new Error('Confirmez votre identité pour cette action.'));
  });
}

const SERVEUR_NECESSAIRE = 'Mode démonstration : le serveur de l’application est nécessaire.';

/**
 * Un facteur d'influence en phrase. L'IA de température en envoie déjà ; le moteur
 * de risque envoie { variable, part } : la part de l'anomalie due à une grandeur.
 */
export function texteFacteur(facteur) {
  if (typeof facteur === 'string') return facteur;
  if (!facteur || typeof facteur !== 'object') return String(facteur ?? '');
  const nom = String(facteur.variable ?? 'grandeur inconnue').replace(/_/g, ' ');
  const part = Number(facteur.part);
  return Number.isFinite(part)
    ? `${nom} : ${Math.round(part * 100)} % de l’anomalie` : nom;
}

/** Fiche d'alerte du serveur → forme attendue par les écrans (temps en millisecondes). */
export function convertirAlerte(a) {
  return {
    id: a.id, equipement: a.equipement, niveau: a.niveau, etat: a.etat,
    debut: a.debut ? a.debut * 1000 : null,
    fin: a.fin ? a.fin * 1000 : null,
    assignee: a.assignee_a ?? a.assignee ?? null,
    raison: a.raison, action: a.action,
    facteurs: (a.facteurs || []).map(texteFacteur), justifiee: a.justifiee,
    tMesuree: a.t_mesuree ?? a.tMesuree ?? null,
    tAttendue: a.t_attendue ?? a.tAttendue ?? null,
    score: a.score ?? null,
    risque: a.risque ?? null,
    risqueHorizon: a.risque_horizon_min ?? null,
    risqueMinutes: a.risque_minutes_avant_seuil ?? null,
    risqueSeuil: a.risque_seuil ?? null,
    risqueRaison: a.risque_raison ?? null,
    // cause probable (I-02), norme NETA (I-03), fiabilité de la mesure (I-06)
    cause: a.cause ?? null,
    causeProbabilite: a.cause_probabilite ?? null,
    causes: a.causes || [],
    actionCause: a.action_cause ?? null,
    causeConstatee: a.cause_constatee ?? null,
    neta: a.neta ?? null,
    mesureFiable: a.mesure_fiable ?? true,
    fiabilite: a.fiabilite ?? null,
    inondation: a.inondation ?? null,
    compteRendu: a.compte_rendu ?? a.constat ?? null,
    // le serveur date en secondes et nomme la clé « secondes » ; les écrans
    // travaillent en millisecondes, sous le nom « t ».
    evenements: (a.evenements || []).map((e) => {
      const instant = e.t ?? e.secondes;
      return { ...e, t: instant ? instant * 1000 : null, a: e.a ?? e.a_qui ?? null };
    }),
  };
}

// Classes d'étiquetage SFPP (document « Architecture technique de SFPP »).
export const CLASSES_SFPP = {
  C0: { libelle: 'Normal', definition: 'Aucun signe anormal' },
  C1: { libelle: 'Anomalie', definition: 'Dérive physique détectée' },
  C2: { libelle: 'Précurseur potentiel',
    definition: 'Combinaison de dérives susceptible de conduire à un départ de feu' },
  C3: { libelle: 'Événement confirmé', definition: 'Départ de feu ou inflammation documentée' },
  C4: { libelle: 'Non-incendie / perturbation',
    definition: 'Vapeur, poussière, charge variable, maintenance, etc.' },
};

// ------------------------------------------------------------------ exemple
// Bons d'intervention de la démonstration : en mémoire seulement.
const BONS_EXEMPLE = [];

// Suspensions de la démonstration : gardées en mémoire, perdues au rechargement.
const SUSPENSIONS_EXEMPLE = [];
const JOURNAL_EXEMPLE = [];         // le plus récent d'abord, comme /api/suspensions
let numeroExemple = 1;

function terminerExemple(fiche) {
  const trace = JOURNAL_EXEMPLE.find((j) => j.id === fiche.id);
  if (trace && !trace.fin) trace.fin = Date.now() / 1000;
}

function suspendreExemple(type, equipements, motif, dureeMin, par) {
  const maintenant = Date.now() / 1000;
  const prefixe = { sommeil: 'S', permis_feu: 'P', maintenance: 'M' }[type];
  const fiche = { id: `${prefixe}-${String(numeroExemple++).padStart(4, '0')}`, type,
    equipements, motif, par, debut: maintenant, fin_prevue: maintenant + dureeMin * 60 };
  for (let i = SUSPENSIONS_EXEMPLE.length - 1; i >= 0; i -= 1) {
    const autre = SUSPENSIONS_EXEMPLE[i];
    autre.equipements = autre.equipements.filter((e) => !equipements.includes(e));
    if (autre.equipements.length === 0) {
      terminerExemple(autre);
      SUSPENSIONS_EXEMPLE.splice(i, 1);
    }
  }
  SUSPENSIONS_EXEMPLE.push(fiche);
  JOURNAL_EXEMPLE.unshift({ ...fiche, equipements: [...equipements], fin: null, levee_par: null });
  return fiche;
}

function leverExemple(cible) {
  for (let i = SUSPENSIONS_EXEMPLE.length - 1; i >= 0; i -= 1) {
    const fiche = SUSPENSIONS_EXEMPLE[i];
    if (fiche.id === cible) {
      terminerExemple(fiche);
      SUSPENSIONS_EXEMPLE.splice(i, 1);
    } else {
      fiche.equipements = fiche.equipements.filter((e) => e !== cible);
      if (fiche.equipements.length === 0) {
        terminerExemple(fiche);
        SUSPENSIONS_EXEMPLE.splice(i, 1);
      }
    }
  }
}

export const SourceExemple = {
  mode: 'exemple',
  async site() {
    return { site: { id: 'SIM01', nom: 'Site pilote — brasserie' },
      zones: D_EXEMPLE.zones, familles: D_EXEMPLE.familles };
  },
  async equipements() { return D_EXEMPLE.equipements; },
  async dernieres() {
    return Object.fromEntries(D_EXEMPLE.equipements.map((e) => {
      const s = D_EXEMPLE.serie(e, { heures: 1 });
      return [e.id, { t: e.tMesuree ?? s.mesure.at(-1)?.v ?? null,
        attendu: e.tAttendue ?? s.attendu.at(-1)?.v ?? null }];
    }));
  },
  async alertes() {
    return { enCours: D_EXEMPLE.alertes, historique: D_EXEMPLE.historique,
      technique: D_EXEMPLE.alerteTechnique };
  },
  async rapport() { return D_EXEMPLE.rapport; },
  async cameras() { return D_EXEMPLE.cameras; },
  async contours() { return { contours: [] }; },
  async boiteNoire() { return []; },
  async banc() { return { actif: false, catalogue: [], historique: [] }; },
  async modeEssai() { return { mode: 'aucun', en_direct: false }; },
  async changerModeEssai() { throw new Error(SERVEUR_NECESSAIRE); },
  async passerelleEssai() { return { active: false, configuree: false }; },
  async reinitialiserEssais() { throw new Error(SERVEUR_NECESSAIRE); },
  async scenarioBanc() { throw new Error(SERVEUR_NECESSAIRE); },
  async apercuBanc() { throw new Error(SERVEUR_NECESSAIRE); },
  async enregistrerScenario() { throw new Error(SERVEUR_NECESSAIRE); },
  async genererScenario() { throw new Error(SERVEUR_NECESSAIRE); },
  async generationBanc() { throw new Error(SERVEUR_NECESSAIRE); },
  async lancerEssai() { throw new Error(SERVEUR_NECESSAIRE); },
  async arreterEssai() { throw new Error(SERVEUR_NECESSAIRE); },
  async resultatEssai() { throw new Error(SERVEUR_NECESSAIRE); },
  async etatIA() { return { configuree: false, en_ligne: false }; },
  async discussions() { return []; },
  async discussion() { throw new Error(SERVEUR_NECESSAIRE); },
  async ouvrirDiscussion() { throw new Error(SERVEUR_NECESSAIRE); },
  async poserQuestion() { throw new Error(SERVEUR_NECESSAIRE); },
  async interrompreReponse() { throw new Error(SERVEUR_NECESSAIRE); },
  async avisReponse() { throw new Error(SERVEUR_NECESSAIRE); },
  async trace() { throw new Error(SERVEUR_NECESSAIRE); },
  async enregistrerContours() { throw new Error(SERVEUR_NECESSAIRE); },
  async serie(equipement, options) { return D_EXEMPLE.serie(equipement, options); },
  async action() { return { simule: true }; },
  async modele() { return D_EXEMPLE.modele; },
  async signalerManque() { throw new Error(SERVEUR_NECESSAIRE); },
  async utilisateurs() { return UTILISATEURS_EXEMPLE; },
  async creerUtilisateur() { throw new Error(SERVEUR_NECESSAIRE); },
  async modifierUtilisateur() { throw new Error(SERVEUR_NECESSAIRE); },
  async reinitialiserPhrase() { throw new Error(SERVEUR_NECESSAIRE); },
  async audit() { return []; },
  async verifierAudit() { throw new Error(SERVEUR_NECESSAIRE); },
  async suspensions() {
    return { actives: [...SUSPENSIONS_EXEMPLE], journal: [...JOURNAL_EXEMPLE], inondation: null };
  },
  async changerPhrase() { throw new Error(SERVEUR_NECESSAIRE); },
  async sfppRisque() { return { actif: false, equipements: {}, classes: CLASSES_SFPP, horizons: [5, 15, 30] }; },
  async sfppHistorique() { return []; },
  async santeExploitation() { return null; },
  async envois() { return { envois: [], fournisseur: 'journal', whatsapp: false }; },
  async retours() { return { total: 0, fausses_alertes: 0, manques: 0, confirmes: 0, derniers: [] }; },
  async sfppModele() { return { versions: [], en_service: null, rapport: null, gmao: 'journal' }; },
  async sfppEtiquettes() { return []; },
  async etiqueter() { throw new Error(SERVEUR_NECESSAIRE); },
  async alertesTechniques() {
    return D_EXEMPLE.alerteTechnique ? [D_EXEMPLE.alerteTechnique] : [];
  },
  async mettreEnSommeil(equipement, motif, dureeMin, par) {
    return suspendreExemple('sommeil', [equipement], motif, dureeMin, par);
  },
  async leverSommeil(equipement) { leverExemple(equipement); return {}; },
  async maintenance(equipement, actif, motif = 'Maintenance', dureeMin = 1440, par) {
    if (actif) return suspendreExemple('maintenance', [equipement], motif, dureeMin, par);
    leverExemple(equipement);
    return {};
  },
  async permisFeu({ equipements, motif, responsable, duree_min: dureeMin }, par) {
    const fiche = suspendreExemple('permis_feu', equipements,
      responsable ? `${motif} — responsable : ${responsable}` : motif, dureeMin, par);
    return { reference: fiche.id, equipements, fin_prevue: fiche.fin_prevue };
  },
  async clorePermis(reference) { leverExemple(reference); return {}; },
  async performance() { return D_EXEMPLE.performance || null; },
  async questions() { return { ouvertes: [], recentes: [], budget: 3, posees_cette_semaine: 0 }; },
  async repondreQuestion() { throw new Error(SERVEUR_NECESSAIRE); },
  async causes() { return { signatures: {}, par_famille: {}, froid: [] }; },
  async abonnements() { return null; },
  async assistant() { throw new Error(SERVEUR_NECESSAIRE); },
  async enregistrerAbonnements() { throw new Error(SERVEUR_NECESSAIRE); },
  async interventions(alerte) {
    return BONS_EXEMPLE.filter((b) => !alerte || b.alerte === alerte);
  },
  async creerIntervention(equipement, corps, alerte, par) {
    if (BONS_EXEMPLE.some((b) => b.alerte === alerte?.id
      && ['ouvert', 'en_cours'].includes(b.statut))) {
      throw new Error('Un bon est déjà ouvert pour cette alerte.');
    }
    const bon = { id: `BI-${String(BONS_EXEMPLE.length + 1).padStart(4, '0')}`,
      alerte: alerte?.id, equipement, statut: 'ouvert', cree_par: par,
      cree_le: Date.now() / 1000, assigne_a: corps.assigne_a || null, consigne: corps.consigne,
      travaux: '', pieces: '', journal: [] };
    BONS_EXEMPLE.push(bon);
    return bon;
  },
  async modifierIntervention(identifiant, corps) {
    const bon = BONS_EXEMPLE.find((b) => b.id === identifiant);
    if (corps.statut === 'termine' && !(corps.travaux || bon.travaux)) {
      throw new Error('Un bon terminé doit décrire les travaux réalisés.');
    }
    Object.assign(bon, corps);
    return bon;
  },
  async relecture() { return null; },
  urlImage() { return null; },
  urlRapport() { return null; },
  urlThermographie() { return null; },
  async thermographie() { return null; },
  async travail() { return null; },
  async inspection() { return D_EXEMPLE.inspection; },
  async situations() { return D_EXEMPLE.situations; },
  async inspecter() {
    throw new Error('Mode démonstration : le serveur de l’application est nécessaire.');
  },
  async essai() {
    throw new Error('Mode démonstration : le serveur de l’application est nécessaire.');
  },
  async entrainer() {
    throw new Error('Mode démonstration : le serveur de l’application est nécessaire.');
  },
  async mettreEnService() {
    throw new Error('Mode démonstration : le serveur de l’application est nécessaire.');
  },
  ecouter() { return () => {}; },
};

// ------------------------------------------------------------------ serveur
/** Message lisible d'une réponse refusée : le « detail » du serveur, sinon le code. */
async function motifDuRefus(reponse) {
  const texte = await reponse.text();
  try {
    const corps = JSON.parse(texte);
    if (typeof corps.detail === 'string') return corps.detail;
    if (Array.isArray(corps.detail)) return corps.detail.map((d) => d.msg).join(' ; ');
  } catch (erreur) { /* texte brut */ }
  return texte || String(reponse.status);
}

/**
 * Appel au serveur, commun à tous les écrans. Une action sensible refusée en 428
 * déclenche la reconfirmation de l'identité, puis est rejouée une seule fois.
 */
export async function appelerServeur(methode, chemin, corps, { base = '', brut = false,
  dejaConfirme = false } = {}) {
  const options = { method: methode, credentials: 'same-origin' };
  if (corps !== undefined) {
    options.headers = { 'Content-Type': 'application/json' };
    options.body = JSON.stringify(corps);
  }
  const reponse = await fetch(base + chemin, options);
  if (reponse.status === 401) {
    window.dispatchEvent(new CustomEvent(SESSION_EXPIREE));
  }
  if (reponse.status === 428 && !dejaConfirme) {
    await demanderConfirmation();
    return appelerServeur(methode, chemin, corps, { base, brut, dejaConfirme: true });
  }
  if (!reponse.ok) throw new Error(await motifDuRefus(reponse));
  return brut ? reponse : reponse.json();
}

export function SourceServeur(base = '') {
  const appeler = (methode, chemin, corps) => appelerServeur(methode, chemin, corps, { base });

  const lire = (chemin) => appeler('GET', chemin);
  const envoyer = (chemin, corps) => appeler('POST', chemin, corps || {});

  return {
    mode: 'serveur',

    async site() {
      const s = await lire('/api/site');
      return { site: s.site, zones: s.zones, familles: s.familles };
    },

    async equipements() {
      const [liste, description] = await Promise.all([
        lire('/api/equipements'), lire('/api/site')]);
      const fiches = Object.fromEntries(description.equipements.map((e) => [e.id, e]));
      return liste.map((e) => {
        const f = fiches[e.id] || {};
        return {
          ...e,
          plageBasse: f.plage_basse, plageHaute: f.plage_haute,
          tempsMontee: f.temps_montee_min, camera: f.camera,
          seuilInspection: f.seuil_inspection ?? f.plage_haute + 15,
          seuilUrgence: f.seuil_urgence ?? f.plage_haute + 30,
          remarque: f.remarque,
        };
      });
    },

    async dernieres() {
      const liste = await lire('/api/equipements');
      return Object.fromEntries(liste.map((e) => [e.id,
        { t: e.t_mesuree ?? null, attendu: e.t_attendue ?? null, le: e.mesure_le ?? null }]));
    },

    async alertes() {
      const [toutes, techniques] = await Promise.all([
        lire('/api/alertes'), lire('/api/alertes/techniques').catch(() => [])]);
      return {
        enCours: toutes.filter((a) => a.etat !== 'cloturee').map(convertirAlerte),
        historique: toutes.filter((a) => a.etat === 'cloturee').map(convertirAlerte),
        technique: techniques[0] || null,
      };
    },

    async rapport() { return lire('/api/rapports/hebdomadaire'); },
    async cameras() { return lire('/api/cameras'); },
    async etatIA() { return lire('/api/discussions/etat'); },
    async discussions() { return lire('/api/discussions'); },
    async discussion(id) { return lire(`/api/discussions/${encodeURIComponent(id)}`); },
    async ouvrirDiscussion(contexte = {}) { return envoyer('/api/discussions', contexte); },
    async poserQuestion(id, corps) {
      return envoyer(`/api/discussions/${encodeURIComponent(id)}/messages`, corps);
    },
    async interrompreReponse(id) {
      return envoyer(`/api/discussions/${encodeURIComponent(id)}/interrompre`, {});
    },
    async avisReponse(id, message, avis, motif = '') {
      return envoyer(`/api/discussions/${encodeURIComponent(id)}/messages/${
        encodeURIComponent(message)}/avis`, { avis, motif });
    },
    async banc() { return lire('/api/banc'); },
    async modeEssai() { return lire('/api/essais/mode'); },
    async changerModeEssai(mode) { return appeler('PUT', '/api/essais/mode', { mode }); },
    async passerelleEssai() { return lire('/api/essais/passerelle'); },
    async reinitialiserEssais() { return envoyer('/api/essais/reinitialiser', {}); },
    async scenarioBanc(id) { return lire(`/api/banc/scenarios/${encodeURIComponent(id)}`); },
    async apercuBanc(fiche) { return envoyer('/api/banc/apercu', { fiche }); },
    async enregistrerScenario(fiche) { return envoyer('/api/banc/scenarios', { fiche }); },
    async genererScenario(consigne) { return envoyer('/api/banc/generer', { consigne }); },
    async generationBanc(id) { return lire(`/api/banc/generations/${encodeURIComponent(id)}`); },
    async lancerEssai(scenario, facteur) { return envoyer('/api/banc/essais', { scenario, facteur }); },
    async arreterEssai() { return envoyer('/api/banc/essai/arreter', {}); },
    async resultatEssai(id) { return lire(`/api/banc/essais/${encodeURIComponent(id)}`); },
    async boiteNoire({ equipement = '', nombre = 100, heures = 0 } = {}) {
      return lire(`/api/boite-noire?nombre=${nombre}&heures=${heures}`
        + (equipement ? `&equipement=${encodeURIComponent(equipement)}` : ''));
    },
    async trace(identifiant) {
      return lire(`/api/boite-noire/${encodeURIComponent(identifiant)}`);
    },
    async contours(camera) {
      return lire(`/api/cameras/${encodeURIComponent(camera)}/contours`);
    },
    async enregistrerContours(camera, contours) {
      return appeler('PUT', `/api/cameras/${encodeURIComponent(camera)}/contours`, { contours });
    },

    async serie(equipement, options = {}) {
      const heures = options.heures || 24;
      const reponse = await lire(`/api/equipements/${equipement.id}/mesures?heures=${heures}`);
      const mesure = [];
      const attendu = [];
      (reponse.mesures || []).forEach((m) => {
        const t = new Date(m.horodatage).getTime();
        mesure.push({ t, v: m.t_max });
        if (m.t_attendue !== null && m.t_attendue !== undefined) attendu.push({ t, v: m.t_attendue });
      });
      return { mesure, attendu };
    },

    async modele() { return lire('/api/modele'); },
    async signalerManque(equipement, corps) {
      return envoyer(`/api/equipements/${equipement}/manque`, corps);
    },
    async travail(identifiant) { return lire(`/api/modele/travaux/${identifiant}`); },
    async inspection() { return lire('/api/modele/inspection'); },
    async situations() { return lire('/api/modele/situations'); },
    async inspecter(par) { return envoyer('/api/modele/inspecter', { par }); },
    async essai(demande) { return envoyer('/api/modele/essai', demande); },

    async entrainer(par) {
      return envoyer('/api/modele/entrainer', { par });
    },

    async mettreEnService(version, par) {
      return envoyer(`/api/modele/versions/${version}/en-service`, { par });
    },

    async action(equipement, nom, corps) {
      return envoyer(`/api/alertes/${equipement}/${nom}`, corps);
    },

    async utilisateurs() { return lire('/api/utilisateurs'); },
    async creerUtilisateur(fiche) { return envoyer('/api/utilisateurs', fiche); },
    async modifierUtilisateur(identifiant, changements) {
      return appeler('PATCH', `/api/utilisateurs/${encodeURIComponent(identifiant)}`, changements);
    },
    async reinitialiserPhrase(identifiant, phrase) {
      return envoyer(`/api/utilisateurs/${encodeURIComponent(identifiant)}/phrase`, { phrase });
    },
    async audit(nombre = 200) { return lire(`/api/audit?nombre=${nombre}`); },
    async verifierAudit() { return lire('/api/audit/verification'); },
    async suspensions() { return lire('/api/suspensions'); },
    async changerPhrase(ancienne, phrase) {
      return envoyer('/api/session/phrase', { ancienne, phrase });
    },
    async alertesTechniques() { return lire('/api/alertes/techniques'); },
    async sfppRisque() { return lire('/api/sfpp/risque'); },
    async santeExploitation() { return lire('/api/exploitation/sante'); },
    async envois() { return lire('/api/messages/envois'); },
    async retours() { return lire('/api/retours'); },
    async sfppHistorique(equipement, heures = 6) {
      return lire(`/api/sfpp/equipements/${encodeURIComponent(equipement)}/risque?heures=${heures}`);
    },
    async sfppModele() { return lire('/api/sfpp/modele'); },
    async sfppEtiquettes(equipement) {
      return lire(`/api/sfpp/etiquettes${equipement ? `?equipement=${encodeURIComponent(equipement)}` : ''}`);
    },
    async etiqueter(corps) { return envoyer('/api/sfpp/etiquettes', corps); },
    async mettreEnSommeil(equipement, motif, dureeMin) {
      return envoyer(`/api/equipements/${equipement}/sommeil`, { motif, duree_min: dureeMin });
    },
    async leverSommeil(equipement) {
      return appeler('DELETE', `/api/equipements/${equipement}/sommeil`);
    },
    async maintenance(equipement, actif, motif = 'Maintenance', dureeMin = 1440) {
      const chemin = `/api/equipements/${equipement}/maintenance?en_maintenance=${actif}`;
      return actif ? envoyer(chemin, { motif, duree_min: dureeMin }) : appeler('POST', chemin);
    },
    async permisFeu(demande) { return envoyer('/api/permis-feu', demande); },
    async clorePermis(reference) {
      return appeler('DELETE', `/api/permis-feu/${encodeURIComponent(reference)}`);
    },
    async questions() { return lire('/api/questions'); },
    async repondreQuestion(identifiant, reponse) {
      return envoyer(`/api/questions/${encodeURIComponent(identifiant)}/reponse`, { reponse });
    },
    async causes() { return lire('/api/causes'); },
    async abonnements() { return lire('/api/abonnements'); },
    async assistant(question, equipement) {
      return envoyer('/api/assistant', { question, equipement });
    },
    async enregistrerAbonnements(liste) { return appeler('PUT', '/api/abonnements', liste); },
    async interventions(alerte) {
      return lire(`/api/interventions${alerte ? `?alerte=${encodeURIComponent(alerte)}` : ''}`);
    },
    async creerIntervention(equipement, corps) {
      return envoyer(`/api/alertes/${equipement}/intervention`, corps);
    },
    async modifierIntervention(identifiant, corps) {
      return appeler('PATCH', `/api/interventions/${encodeURIComponent(identifiant)}`, corps);
    },
    async relecture(alerte, minutes = 15) {
      return lire(`/api/alertes/${encodeURIComponent(alerte)}/relecture?minutes=${minutes}`);
    },
    urlImage(alerte) { return `${base}/api/alertes/${encodeURIComponent(alerte)}/image`; },
    urlRapport(alerte) { return `${base}/api/alertes/${encodeURIComponent(alerte)}/rapport`; },
    urlThermographie(jours) { return `${base}/api/rapports/thermographie?jours=${jours}&format=html`; },
    async thermographie(jours = 30) { return lire(`/api/rapports/thermographie?jours=${jours}`); },
    async performance(jours = 7, operateurs = 1) {
      return lire(`/api/rapports/performance?jours=${jours}&operateurs=${operateurs}`);
    },

    ecouter(surMessage, surLiaison) {
      let prise = null;
      let vivant = true;
      const ouvrir = () => {
        if (!vivant) return;
        const protocole = location.protocol === 'https:' ? 'wss' : 'ws';
        prise = new WebSocket(`${protocole}://${location.host}/ws/temps-reel`);
        prise.onopen = () => surLiaison?.(true);
        prise.onclose = () => { surLiaison?.(false); setTimeout(ouvrir, 3000); };
        prise.onmessage = (evenement) => {
          try { surMessage(JSON.parse(evenement.data)); }
          catch (erreur) { console.warn('Message en direct illisible', erreur); }
        };
      };
      ouvrir();
      return () => { vivant = false; prise?.close(); };
    },
  };
}

// ------------------------------------------------------------------ choix
export async function choisirSource() {
  const demande = new URLSearchParams(location.search).get('source');
  if (demande === 'exemple' || location.protocol === 'file:') return SourceExemple;
  try {
    const controle = new AbortController();
    const minuteur = setTimeout(() => controle.abort(), DELAI_CONTROLE_MS);
    // /api/sante répond sans compte : la sonde ne dépend pas de la session.
    const reponse = await fetch('/api/sante', { signal: controle.signal });
    clearTimeout(minuteur);
    if (!reponse.ok) throw new Error(String(reponse.status));
    return SourceServeur();
  } catch (erreur) {
    console.info('Serveur injoignable : mode démonstration.', erreur.message);
    return SourceExemple;
  }
}

export async function chargerTout(source) {
  const [site, equipements, alertes, rapport, cameras, suspensions] = await Promise.all([
    source.site(), source.equipements(), source.alertes(),
    source.rapport().catch(() => null), source.cameras().catch(() => []),
    source.suspensions().catch(() => ({ actives: [] })),
  ]);
  const parId = Object.fromEntries(equipements.map((e) => [e.id, e]));
  alertes.enCours.forEach((a) => { if (parId[a.equipement]) parId[a.equipement].niveau = a.niveau; });

  const auditeurs = new Set();
  const signaler = () => auditeurs.forEach((f) => f());

  const D = {
    mode: source.mode,
    nomSite: site.site.nom, zones: site.zones, familles: site.familles,
    equipements, parId,
    alertes: alertes.enCours, historique: alertes.historique,
    alerteTechnique: alertes.technique,
    rapport, cameras,
    suspensions: suspensions.actives || [],
    inondation: suspensions.inondation || null,
    // Recalculé à chaque lecture : figé au chargement, il donnait « -1 h -2 »
    // ou « à l'instant » à des alertes vieilles de plusieurs heures.
    get maintenant() { return source.mode === 'exemple' ? D_EXEMPLE.MAINTENANT : Date.now(); },
    derniereErreur: null,
    serie: (equipement, options) => source.serie(equipement, options),
    ecouter: (...arguments_) => source.ecouter(...arguments_),
    modele: () => source.modele(),
    signalerManque: (equipement, corps) => source.signalerManque(equipement, corps),
    travail: (identifiant) => source.travail(identifiant),
    inspection: () => source.inspection(),
    situations: () => source.situations(),
    inspecter: (par) => source.inspecter(par),
    essai: (demande) => source.essai(demande),
    entrainer: (par) => source.entrainer(par),
    mettreEnService: (version, par) => source.mettreEnService(version, par),
    chargerRapport: () => source.rapport(),
    boiteNoire: (filtres) => source.boiteNoire(filtres),
    banc: () => source.banc(),
    modeEssai: () => source.modeEssai(),
    changerModeEssai: (mode) => source.changerModeEssai(mode),
    passerelleEssai: () => source.passerelleEssai(),
    reinitialiserEssais: () => source.reinitialiserEssais(),
    scenarioBanc: (id) => source.scenarioBanc(id),
    apercuBanc: (fiche) => source.apercuBanc(fiche),
    enregistrerScenario: (fiche) => source.enregistrerScenario(fiche),
    genererScenario: (consigne) => source.genererScenario(consigne),
    generationBanc: (id) => source.generationBanc(id),
    lancerEssai: (scenario, facteur) => source.lancerEssai(scenario, facteur),
    arreterEssai: () => source.arreterEssai(),
    resultatEssai: (id) => source.resultatEssai(id),
    etatIA: () => source.etatIA(),
    discussions: () => source.discussions(),
    discussion: (id) => source.discussion(id),
    ouvrirDiscussion: (contexte) => source.ouvrirDiscussion(contexte),
    poserQuestion: (id, corps) => source.poserQuestion(id, corps),
    interrompreReponse: (id) => source.interrompreReponse(id),
    avisReponse: (id, message, avis, motif) => source.avisReponse(id, message, avis, motif),
    trace: (identifiant) => source.trace(identifiant),
    contours: (camera) => source.contours(camera),
    enregistrerContours: (camera, contours) => source.enregistrerContours(camera, contours),
    utilisateurs: () => source.utilisateurs(),
    creerUtilisateur: (fiche) => source.creerUtilisateur(fiche),
    modifierUtilisateur: (identifiant, changements) => source.modifierUtilisateur(identifiant, changements),
    reinitialiserPhrase: (identifiant, phrase) => source.reinitialiserPhrase(identifiant, phrase),
    changerPhrase: (ancienne, phrase) => source.changerPhrase(ancienne, phrase),
    journalSuspensions: () => source.suspensions().then((r) => r?.journal || []),
    alertesTechniques: () => source.alertesTechniques(),
    sfppRisque: () => source.sfppRisque(),
    santeExploitation: () => source.santeExploitation(),
    dernieres: () => source.dernieres(),
    envois: () => source.envois(),
    retours: () => source.retours(),
    sfppHistorique: (equipement, heures) => source.sfppHistorique(equipement, heures),
    sfppModele: () => source.sfppModele(),
    sfppEtiquettes: (equipement) => source.sfppEtiquettes(equipement),
    etiqueter: (corps) => source.etiqueter(corps),
    audit: (nombre) => source.audit(nombre),
    verifierAudit: () => source.verifierAudit(),
    performance: (jours, operateurs) => source.performance(jours, operateurs),
    questions: () => source.questions(),
    repondreQuestion: (identifiant, reponse) => source.repondreQuestion(identifiant, reponse),
    causes: () => source.causes(),
    abonnements: () => source.abonnements(),
    assistant: (question, equipement) => source.assistant(question, equipement),
    enregistrerAbonnements: (liste) => source.enregistrerAbonnements(liste),
    interventions: (alerte) => source.interventions(alerte),
    creerIntervention: (equipement, corps, alerte) => source.creerIntervention(
      equipement, corps, alerte, D.session?.nom),
    modifierIntervention: (identifiant, corps) => source.modifierIntervention(identifiant, corps),
    relecture: (alerte, minutes) => source.relecture(alerte, minutes),
    urlImage: (alerte) => source.urlImage(alerte),
    urlRapport: (alerte) => source.urlRapport(alerte),
    urlThermographie: (jours) => source.urlThermographie(jours),
    thermographie: (jours) => source.thermographie(jours),

    /** Suspension en cours d'un équipement (maintenance, sommeil, permis de feu), ou null. */
    suspensionDe(equipement) {
      const maintenant = Date.now() / 1000;
      return D.suspensions.find((s) => s.equipements.includes(equipement)
        && (s.fin_prevue || 0) > maintenant) || null;
    },

    /** Relit les suspensions auprès de la source, puis réaffiche. */
    async rafraichirSuspensions() {
      const lu = await source.suspensions().catch(() => null);
      if (lu) {
        D.suspensions = lu.actives || [];
        D.inondation = lu.inondation || null;
        signaler();
      }
    },

    /** Applique une suspension reçue en direct. */
    appliquerSuspensions(actives, inondation) {
      D.suspensions = actives || [];
      D.inondation = inondation || null;
      signaler();
    },

    async suspendre(nature, equipement, { motif, dureeMin, actif = true } = {}) {
      const par = D.session?.nom;
      try {
        if (nature === 'sommeil') {
          if (actif) await source.mettreEnSommeil(equipement, motif, dureeMin, par);
          else await source.leverSommeil(equipement);
        } else if (nature === 'maintenance') {
          await source.maintenance(equipement, actif, motif, dureeMin, par);
        }
        D.derniereErreur = null;
      } catch (erreur) {
        D.derniereErreur = erreur.message || String(erreur);
      }
      await D.rafraichirSuspensions();
    },

    async ouvrirPermis(demande) {
      const reponse = await source.permisFeu(demande, D.session?.nom);
      await D.rafraichirSuspensions();
      return reponse;
    },

    async clorePermis(reference) {
      await source.clorePermis(reference);
      await D.rafraichirSuspensions();
    },

    /** Prévient l'interface qu'il faut réafficher. Renvoie de quoi se désabonner. */
    abonner(fonction) {
      auditeurs.add(fonction);
      return () => auditeurs.delete(fonction);
    },

    /** Range une alerte arrivée du serveur : en cours, ou déplacée dans l'historique. */
    appliquerAlerte(fiche) {
      if (!fiche || !fiche.id) return;
      D.alertes = D.alertes.filter((a) => a.id !== fiche.id);
      D.historique = D.historique.filter((a) => a.id !== fiche.id);
      if (fiche.etat === 'cloturee') D.historique = [fiche, ...D.historique];
      else D.alertes = [fiche, ...D.alertes];
      if (parId[fiche.equipement]) {
        parId[fiche.equipement].niveau = fiche.etat === 'cloturee' ? 'normal' : fiche.niveau;
      }
      signaler();
    },

    /** Range un changement de niveau arrivé du serveur. */
    appliquerNiveaux(niveaux) {
      Object.entries(niveaux || {}).forEach(([identifiant, niveau]) => {
        if (parId[identifiant]) parId[identifiant].niveau = niveau;
      });
      signaler();
    },

    /** Action d'une équipe : l'écran change tout de suite, le serveur confirme ensuite.
     *
     * Le serveur des alertes reste seul juge : s'il refuse, son message corrige
     * l'affichage. En mode démonstration, seule la mise à jour locale a lieu.
     */
    async action(equipement, nom, corps = {}) {
      const index = D.alertes.findIndex((a) => a.equipement === equipement);
      const avant = index >= 0 ? D.alertes[index] : null;
      if (avant) D.appliquerAlerte(appliquerAction(avant, nom, corps));
      try {
        return await source.action(equipement, nom, corps);
      } catch (erreur) {
        if (avant) D.appliquerAlerte(avant);          // le serveur a refusé : on revient
        D.derniereErreur = erreur.message || String(erreur);
        signaler();
        return null;
      }
    },
  };
  return D;
}

/** Effet immédiat d'une action sur une alerte, en attendant la réponse du serveur. */
function appliquerAction(alerte, nom, corps) {
  const maintenant = Date.now();
  const evenement = { t: maintenant, type: nom, par: corps.par, a: corps.a_qui };
  const evenements = [...(alerte.evenements || []), evenement];
  if (nom === 'acquitter') return { ...alerte, etat: 'acquittee', evenements };
  if (nom === 'assigner') {
    return { ...alerte, etat: alerte.etat === 'ouverte' ? 'acquittee' : alerte.etat,
      assignee: corps.a_qui, evenements };
  }
  if (nom === 'cloturer') {
    return { ...alerte, etat: 'cloturee', fin: maintenant,
      justifiee: corps.justifiee, constat: corps.constat, evenements };
  }
  return alerte;
}
