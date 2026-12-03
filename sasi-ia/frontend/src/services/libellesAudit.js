// Libellés des actions du journal d'audit, communs à l'administration et à la console.

export const LIBELLES_AUDIT = {
  connexion: 'Connexion',
  connexion_premier_facteur: 'Phrase validée, code attendu',
  connexion_code: 'Code refusé',
  connexion_bloquee: 'Connexion bloquée',
  connexion_inscription_second_facteur: 'Connexion pour activer la double authentification',
  connexion_urgence: 'Compte d’urgence utilisé',
  code_de_secours_utilise: 'Code de secours utilisé',
  deconnexion: 'Déconnexion',
  activer_double_authentification: 'Double authentification activée',
  reinitialiser_double_authentification: 'Double authentification réinitialisée',
  double_authentification_reinitialisee: 'Double authentification réinitialisée (alerte)',
  nouveaux_codes_secours: 'Nouveaux codes de secours',
  confirmer_identite: 'Identité reconfirmée',
  acquitter: 'Prise en charge',
  assigner: 'Assignation',
  cloturer: 'Clôture',
  maintenance: 'Maintenance',
  mise_en_sommeil: 'Mise en sommeil',
  fin_de_sommeil: 'Fin de sommeil',
  signaler_manque: 'Échauffement non détecté',
  ouvrir_permis_feu: 'Permis de feu',
  clore_permis_feu: 'Fin de permis de feu',
  entrainer: 'Entraînement du modèle',
  mettre_en_service: 'Mise en service d’un modèle',
  creer_compte: 'Création de compte',
  modifier_compte: 'Modification de compte',
  desactiver_compte: 'Désactivation de compte',
  reinitialiser_phrase: 'Phrase de passe changée',
  changer_sa_phrase: 'Phrase de passe changée par son titulaire',
  compte_privilegie_cree: 'Compte privilégié créé',
  compte_privilegie_modifie: 'Compte privilégié modifié',
  revue_des_comptes: 'Revue des comptes',
  fermer_session_distante: 'Session fermée par la console',
  consulter_journal_service: 'Lecture d’un journal de service',
  exporter_audit: 'Export du journal d’audit',
  modifier_reglages_securite: 'Réglages de sécurité modifiés',
  detail_reglages_securite: 'Détail des réglages modifiés',
  journal_audit_altere: 'Journal d’audit altéré',
};

/** Actions que la console met en évidence. */
export const ACTIONS_SENSIBLES = new Set([
  'connexion_urgence', 'code_de_secours_utilise', 'compte_privilegie_cree',
  'compte_privilegie_modifie', 'double_authentification_reinitialisee',
  'reinitialiser_double_authentification', 'modifier_reglages_securite',
  'journal_audit_altere', 'connexion_bloquee', 'exporter_audit',
]);

export function libelleAction(action) {
  return LIBELLES_AUDIT[action] || action;
}
