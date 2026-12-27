// Session : personne connectée et droits associés.
//
// Avec le serveur, la session est un compte réel : identifiant et phrase de
// passe, cookie HttpOnly posé par le serveur, droits renvoyés par lui. Le
// serveur vérifie chaque appel ; l'interface ne fait que masquer les actions
// interdites, sans les griser (voir « Interaction et accessibilité »).
//
// En démonstration (sans serveur), le rôle se choisit encore dans une liste.

// Copie des droits du serveur (api/comptes.py), pour le mode démonstration.
export const ROLES = {
  technicien: {
    libelle: 'Technicien',
    droits: ['voir', 'prendre_en_charge', 'cloturer', 'signaler', 'intervenir',
      'repondre_questions', 'boite_noire'],
  },
  securite: {
    libelle: 'Responsable sécurité',
    droits: ['voir', 'prendre_en_charge', 'cloturer', 'assigner', 'rapports',
      'maintenance', 'abonnements', 'sommeil', 'permis_feu', 'signaler', 'intervenir',
      'repondre_questions', 'boite_noire'],
  },
  direction: {
    libelle: 'Direction',
    droits: ['voir', 'rapports'],
  },
  administrateur: {
    libelle: 'Administrateur',
    droits: ['voir', 'administrer', 'abonnements', 'maintenance', 'rapports', 'comptes',
      'audit', 'boite_noire', 'banc_essai'],
  },
  // Maître du système : il administre, il n'exploite pas (aucun droit « voir »).
  superadmin: {
    libelle: 'Super-administrateur',
    droits: ['systeme', 'comptes', 'comptes_privilegies', 'audit', 'sessions',
      'journaux_services', 'reglages_securite'],
  },
};

/** Rôles soumis à la double authentification, gérés par le seul super-administrateur. */
export const ROLES_PRIVILEGIES = ['administrateur', 'superadmin'];

const CLEF = 'sasi.session';

// ------------------------------------------------------------------ démonstration
export function lireSession() {
  try {
    const brut = localStorage.getItem(CLEF);
    if (!brut) return null;
    const session = JSON.parse(brut);
    return ROLES[session.role] ? session : null;
  } catch (erreur) {
    return null;
  }
}

export function ouvrirSession(nom, role) {
  const session = { nom, role, depuis: Date.now() };
  try { localStorage.setItem(CLEF, JSON.stringify(session)); } catch (erreur) { /* mode privé */ }
  return session;
}

export function fermerSession() {
  try { localStorage.removeItem(CLEF); } catch (erreur) { /* mode privé */ }
}

// ------------------------------------------------------------------ serveur
async function detail(reponse) {
  try {
    const corps = await reponse.json();
    return corps.detail || corps;
  } catch (erreur) {
    return String(reponse.status);
  }
}

/** Session ouverte côté serveur, ou { absente: true, … } avec la raison. */
export async function sessionServeur() {
  const reponse = await fetch('/api/session', { credentials: 'same-origin' });
  if (reponse.ok) return { ...(await reponse.json()), serveur: true };
  const corps = await reponse.json().catch(() => ({}));
  return { absente: true, ...corps };
}

async function poster(chemin, corps) {
  const reponse = await fetch(chemin, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(corps),
  });
  if (!reponse.ok) throw new Error(await detail(reponse));
  return reponse.json();
}

/**
 * Première étape : identifiant et phrase de passe.
 * Renvoie la session, ou { etape: 'code', defi } quand un second facteur est exigé.
 */
export async function connecterServeur(identifiant, phrase) {
  const corps = await poster('/api/session', { identifiant, phrase });
  return corps.etape === 'code' ? corps : { ...corps, serveur: true };
}

/** Seconde étape : code de l'application d'authentification, ou code de secours. */
export async function validerCode(defi, code) {
  return { ...(await poster('/api/session/code', { defi, code })), serveur: true };
}

/** Secret à saisir dans l'application d'authentification (session « inscription »). */
export async function preparerDoubleAuth() {
  const reponse = await fetch('/api/session/totp', { credentials: 'same-origin' });
  if (!reponse.ok) throw new Error(await detail(reponse));
  return reponse.json();
}

/** Premier code juste : renvoie { codes_secours, session }. */
export async function activerDoubleAuth(code) {
  return poster('/api/session/totp', { code });
}

/** Reconfirmation avant une action sensible. */
export async function confirmerIdentite(phrase, code) {
  return poster('/api/session/confirmer', { phrase, code });
}

/** Le super-administrateur a sa propre console : il ne voit pas l'exploitation. */
export function estConsoleSysteme(session) {
  return Boolean(session) && peut(session, 'systeme') && !peut(session, 'voir');
}

export async function deconnecterServeur() {
  await fetch('/api/session', { method: 'DELETE', credentials: 'same-origin' })
    .catch(() => null);
}

// ------------------------------------------------------------------ droits
export function peut(session, droit) {
  if (!session) return false;
  if (Array.isArray(session.droits)) return session.droits.includes(droit);
  return (ROLES[session.role]?.droits || []).includes(droit);
}

export function libelleRole(session) {
  return session ? ROLES[session.role]?.libelle ?? session.role : '';
}

/** Rôles autorisés à exercer un droit, en clair : « Technicien ou Responsable sécurité ». */
export function rolesAutorises(droit) {
  const libelles = Object.values(ROLES)
    .filter((r) => r.droits.includes(droit)).map((r) => r.libelle);
  if (libelles.length <= 1) return libelles.join('');
  return `${libelles.slice(0, -1).join(', ')} ou ${libelles.at(-1)}`;
}
