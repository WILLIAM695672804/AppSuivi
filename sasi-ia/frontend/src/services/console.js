// Accès aux services de la console du super-administrateur.
//
// Toutes les écritures sensibles passent par appelerServeur : en cas de
// réponse 428, l'identité est reconfirmée puis l'action rejouée.

import { appelerServeur } from './service.js';

const lire = (chemin) => appelerServeur('GET', chemin);
const code = encodeURIComponent;

export const Console = {
  securite: () => lire('/api/systeme/securite'),
  sante: () => lire('/api/systeme/sante'),
  sessions: () => lire('/api/systeme/sessions'),
  fermerSession: (id) => appelerServeur('DELETE', `/api/systeme/sessions/${code(id)}`),
  journaux: () => lire('/api/systeme/journaux'),
  journal: (service, lignes = 200, filtre = '') => lire(
    `/api/systeme/journaux/${code(service)}?lignes=${lignes}&filtre=${code(filtre)}`),
  reglages: () => lire('/api/systeme/reglages'),
  modifierReglages: (reglages) => appelerServeur('PUT', '/api/systeme/reglages', { reglages }),
  noterRevue: (remarque) => appelerServeur('POST', '/api/systeme/revue', { remarque }),

  utilisateurs: () => lire('/api/utilisateurs'),
  creerUtilisateur: (fiche) => appelerServeur('POST', '/api/utilisateurs', fiche),
  modifierUtilisateur: (identifiant, changements) => appelerServeur(
    'PATCH', `/api/utilisateurs/${code(identifiant)}`, changements),
  reinitialiserPhrase: (identifiant, phrase) => appelerServeur(
    'POST', `/api/utilisateurs/${code(identifiant)}/phrase`, { phrase }),
  reinitialiserDoubleAuth: (identifiant) => appelerServeur(
    'POST', `/api/utilisateurs/${code(identifiant)}/double-authentification`),

  audit: ({ nombre = 300, action = '', utilisateur = '' } = {}) => lire(
    `/api/audit?nombre=${nombre}${action ? `&action=${code(action)}` : ''}`
    + `${utilisateur ? `&utilisateur=${code(utilisateur)}` : ''}`),
  verifierAudit: () => lire('/api/audit/verification'),

  /** Télécharge le journal complet ; renvoie le sceau transmis par le serveur. */
  async exporterAudit() {
    const reponse = await appelerServeur('GET', '/api/audit/export', undefined, { brut: true });
    const nom = (reponse.headers.get('Content-Disposition') || '')
      .match(/filename="([^"]+)"/)?.[1] || 'audit.jsonl';
    const lien = document.createElement('a');
    lien.href = URL.createObjectURL(await reponse.blob());
    lien.download = nom;
    document.body.appendChild(lien);
    lien.click();
    lien.remove();
    setTimeout(() => URL.revokeObjectURL(lien.href), 1000);
    const sceau = reponse.headers.get('X-Sasi-Sceau');
    return sceau ? JSON.parse(sceau) : null;
  },
};
