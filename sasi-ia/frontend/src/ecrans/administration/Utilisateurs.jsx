import React, { useEffect, useState } from 'react';

import ActionAdmin from '../../composants/ActionAdmin.jsx';
import Panneau from '../../composants/Panneau.jsx';
import { useDonnees } from '../../services/donnees.jsx';
import { abonnements as abonnementsExemple, utilisateurs as utilisateursExemple }
  from '../../services/donneesUtilisateurs.js';
import { peut, ROLES, ROLES_PRIVILEGIES } from '../../services/session.js';
import {
  Button, Checkbox, DataTable, Dialog, EmptyState, Field, LEVEL_LABEL, LevelBadge,
  NIVEAUX, Select, TextInput,
} from '../../systeme.js';

const HEURES = Array.from({ length: 25 }, (_, i) => i);

const NOUVEAU = { identifiant: '', nom: '', role: 'technicien', telephone: '', phrase: '' };

// L'administrateur gère les comptes ordinaires ; les comptes privilégiés relèvent
// du super-administrateur (le serveur refuse de toute façon).
const ROLES_ORDINAIRES = Object.entries(ROLES).filter(([clef]) => !ROLES_PRIVILEGIES.includes(clef));

export default function Utilisateurs() {
  const D = useDonnees();
  const serveur = D.mode === 'serveur';
  const [utilisateurs, setUtilisateurs] = useState(serveur ? [] : utilisateursExemple);
  const [abonnements, setAbonnements] = useState(abonnementsExemple);
  const [modifie, setModifie] = useState(null);
  const [aDesactiver, setADesactiver] = useState(null);
  const [brouillon, setBrouillon] = useState({});
  const [nouveau, setNouveau] = useState(null);
  const [aReinitialiser, setAReinitialiser] = useState(null);
  const [phrase, setPhrase] = useState('');
  const [message, setMessage] = useState(null);

  const recharger = () => D.utilisateurs?.()
    .then(setUtilisateurs)
    .catch((souci) => setMessage(souci.message));
  useEffect(() => { if (serveur) recharger(); }, [serveur]);

  // Abonnements du serveur : les champs y sont nommés à la manière de Python.
  useEffect(() => {
    if (!serveur || !D.abonnements) return;
    D.abonnements().then((liste) => setAbonnements((liste || []).map((a) => ({
      id: a.id, utilisateur: a.utilisateur, zone: a.zone, niveauMin: a.niveau_min,
      heureDebut: a.heure_debut, heureFin: a.heure_fin, ordre: a.ordre,
      canaux: a.canaux || ['sms'] })))).catch((souci) => setMessage(souci.message));
  }, [serveur]);

  const enregistrerAbonnements = () => executer(() => D.enregistrerAbonnements(
    abonnements.map((a) => ({ utilisateur: a.utilisateur, zone: a.zone || null,
      niveau_min: a.niveauMin, heure_debut: a.heureDebut, heure_fin: a.heureFin,
      ordre: a.ordre, canaux: a.canaux || ['sms'] }))), () => {})
    .then((fait) => { if (fait) setMessage('Abonnements enregistrés : ils valent dès la prochaine alerte.'); });

  const ajouterAbonnement = () => setAbonnements([...abonnements, {
    id: Date.now(), utilisateur: utilisateurs[0]?.identifiant, zone: null,
    niveauMin: 'inspection', heureDebut: 0, heureFin: 24, ordre: 1, canaux: ['sms'] }]);

  // Toute écriture passe par le serveur, qui vérifie le droit « comptes » ; en
  // démonstration, la modification reste locale.
  const executer = async (operation, local) => {
    setMessage(null);
    if (!serveur) { local(); return true; }
    try {
      await operation();
      await recharger();
      return true;
    } catch (souci) {
      setMessage(souci.message || String(souci));
      return false;
    }
  };

  const ouvrir = (utilisateur) => {
    setModifie(utilisateur);
    setBrouillon({ ...utilisateur });
  };

  const enregistrer = async () => {
    const changements = { nom: brouillon.nom, role: brouillon.role,
      telephone: brouillon.telephone || '', actif: Boolean(brouillon.actif) };
    const fait = await executer(
      () => D.modifierUtilisateur(modifie.identifiant, changements),
      () => setUtilisateurs(utilisateurs.map(
        (u) => (u.identifiant === modifie.identifiant ? { ...u, ...brouillon } : u))));
    if (fait) setModifie(null);
  };

  const desactiver = async () => {
    const fait = await executer(
      () => D.modifierUtilisateur(aDesactiver.identifiant, { actif: false }),
      () => setUtilisateurs(utilisateurs.map(
        (u) => (u.identifiant === aDesactiver.identifiant ? { ...u, actif: false } : u))));
    if (fait) setADesactiver(null);
  };

  const creer = async () => {
    const fait = await executer(() => D.creerUtilisateur(nouveau),
      () => setUtilisateurs([...utilisateurs, { ...nouveau, actif: true, phrase: undefined }]));
    if (fait) setNouveau(null);
  };

  const reinitialiser = async () => {
    const fait = await executer(
      () => D.reinitialiserPhrase(aReinitialiser.identifiant, phrase), () => {});
    if (fait) {
      setAReinitialiser(null);
      setPhrase('');
      setMessage('Phrase de passe changée : les sessions de ce compte sont fermées.');
    }
  };

  const modifierAbonnement = (id, champ, valeur) => setAbonnements(abonnements.map(
    (a) => (a.id === id ? { ...a, [champ]: valeur } : a)));

  const nom = (identifiant) => utilisateurs.find((u) => u.identifiant === identifiant)?.nom
    ?? identifiant;

  return (
    <div className="onglet-contenu">
      <ActionAdmin>
        <Button variant="primary" size="sm" icon="plus" onClick={() => setNouveau({ ...NOUVEAU })}>
          Créer un compte
        </Button>
      </ActionAdmin>
      <Panneau titre="Comptes" complement={`${utilisateurs.length} compte${utilisateurs.length > 1 ? 's' : ''}${utilisateurs.some((u) => u.actif === false) ? `, dont ${utilisateurs.filter((u) => u.actif === false).length} désactivé${utilisateurs.filter((u) => u.actif === false).length > 1 ? 's' : ''}` : ''}`}>
        {message && <p className="note" role="status">{message}</p>}
        <DataTable
          rowKey="identifiant"
          rows={utilisateurs}
          columns={[
            { key: 'nom', label: 'Nom' },
            { key: 'identifiant', label: 'Identifiant', width: 150,
              render: (u) => <span className="cellule-forte">{u.identifiant}</span> },
            { key: 'role', label: 'Rôle', width: 200,
              render: (u) => ROLES[u.role]?.libelle ?? u.role },
            { key: 'telephone', label: 'Téléphone', width: 200,
              render: (u) => u.telephone || '—' },
            { key: 'actif', label: 'Compte', width: 120,
              render: (u) => (
                <span className={u.actif ? 'etat-pastille' : 'cellule-relance'}>
                  {u.actif ? 'actif' : 'désactivé'}
                </span>
              ) },
            { key: 'actions', label: '', width: 200, render: (u) => (
              ROLES_PRIVILEGIES.includes(u.role) && !peut(D.session, 'comptes_privilegies') ? (
                <span className="cellule-douce">géré par le super-administrateur</span>
              ) : (
              <div className="cellule-actions">
                <Button size="sm" variant="quiet"
                  onClick={(e) => { e.stopPropagation(); ouvrir(u); }}>Modifier</Button>
                {u.actif && (
                  <Button size="sm" variant="quiet"
                    onClick={(e) => { e.stopPropagation(); setADesactiver(u); }}>
                    Désactiver
                  </Button>
                )}
                {serveur && (
                  <Button size="sm" variant="quiet"
                    onClick={(e) => { e.stopPropagation(); setAReinitialiser(u); }}>
                    Phrase de passe
                  </Button>
                )}
              </div>
              )) },
          ]}
        />
      </Panneau>

      <Panneau
        titre="Qui est prévenu, et quand"
        complement="ordre de relance : 1 d’abord, puis 2, puis 3"
      >
        {abonnements.length === 0 ? (
          <EmptyState title="Personne n’est prévenu" tone="neutral">
            Ajoutez au moins un destinataire pour les alertes d’inspection et d’urgence.
          </EmptyState>
        ) : (
          <DataTable
            rowKey="id"
            rows={abonnements}
            columns={[
              { key: 'utilisateur', label: 'Personne', render: (a) => nom(a.utilisateur) },
              { key: 'zone', label: 'Zone', width: 160,
                render: (a) => (a.zone ? `Zone ${a.zone} — ${D.zones[a.zone]}` : 'Toutes les zones') },
              { key: 'niveauMin', label: 'À partir du niveau', width: 210, render: (a) => (
                <Select value={a.niveauMin}
                  onChange={(e) => modifierAbonnement(a.id, 'niveauMin', e.target.value)}>
                  {NIVEAUX.slice().reverse().map((n) => (
                    <option key={n} value={n}>{LEVEL_LABEL[n]}</option>
                  ))}
                </Select>
              ) },
              { key: 'horaires', label: 'Horaires d’astreinte', width: 220, render: (a) => (
                <div className="cellule-actions">
                  <Select value={String(a.heureDebut)}
                    onChange={(e) => modifierAbonnement(a.id, 'heureDebut', Number(e.target.value))}>
                    {HEURES.map((h) => <option key={h} value={h}>{h} h</option>)}
                  </Select>
                  <Select value={String(a.heureFin)}
                    onChange={(e) => modifierAbonnement(a.id, 'heureFin', Number(e.target.value))}>
                    {HEURES.map((h) => <option key={h} value={h}>{h} h</option>)}
                  </Select>
                </div>
              ) },
              { key: 'ordre', label: 'Ordre', width: 110, render: (a) => (
                <Select value={String(a.ordre)}
                  onChange={(e) => modifierAbonnement(a.id, 'ordre', Number(e.target.value))}>
                  {[1, 2, 3].map((n) => <option key={n} value={n}>{n}</option>)}
                </Select>
              ) },
              { key: 'canaux', label: 'Canaux', width: 200, render: (a) => (
                <div className="cellule-actions">
                  {['sms', 'whatsapp'].map((canal) => (
                    <Checkbox key={canal} label={canal === 'sms' ? 'SMS' : 'WhatsApp'}
                      checked={(a.canaux || ['sms']).includes(canal)}
                      onChange={(e) => modifierAbonnement(a.id, 'canaux', e.target.checked
                        ? [...new Set([...(a.canaux || []), canal])]
                        : (a.canaux || []).filter((c) => c !== canal))} />
                  ))}
                </div>
              ) },
              { key: 'niveau', label: 'Aperçu', width: 150,
                render: (a) => <LevelBadge level={a.niveauMin} size="sm" /> },
            ]}
          />
        )}
        <div className="cellule-actions">
          <Button size="sm" variant="quiet" onClick={ajouterAbonnement}>Ajouter</Button>
          {serveur && (
            <Button size="sm" variant="secondary" onClick={enregistrerAbonnements}>
              Enregistrer les abonnements
            </Button>
          )}
        </div>
        <p className="note">
          Une alerte d’inspection ou d’urgence non prise en charge en 10 minutes part
          à la personne d’ordre suivant, puis au responsable sécurité à 20 minutes.
          Chacun peut la prendre en charge en répondant « OK » suivi du numéro de l’alerte.
        </p>
      </Panneau>

      <Dialog
        open={Boolean(modifie)}
        title={modifie ? `Modifier ${modifie.nom}` : ''}
        confirmLabel="Enregistrer"
        cancelLabel="Annuler"
        onCancel={() => setModifie(null)}
        onConfirm={enregistrer}
      >
        <Field label="Nom" required>
          <TextInput value={brouillon.nom || ''}
            onChange={(e) => setBrouillon({ ...brouillon, nom: e.target.value })} />
        </Field>
        <Field label="Rôle" required>
          <Select value={brouillon.role || 'technicien'}
            onChange={(e) => setBrouillon({ ...brouillon, role: e.target.value })}>
            {ROLES_ORDINAIRES.map(([clef, valeur]) => (
              <option key={clef} value={clef}>{valeur.libelle}</option>
            ))}
          </Select>
        </Field>
        <Field label="Téléphone" hint="Pour les SMS d’inspection et d’urgence.">
          <TextInput value={brouillon.telephone || ''}
            onChange={(e) => setBrouillon({ ...brouillon, telephone: e.target.value })} />
        </Field>
        <Checkbox
          label="Compte actif"
          checked={Boolean(brouillon.actif)}
          onChange={(e) => setBrouillon({ ...brouillon, actif: e.target.checked })}
        />
      </Dialog>

      <Dialog
        open={Boolean(nouveau)}
        title="Créer un compte"
        confirmLabel="Créer"
        cancelLabel="Annuler"
        confirmDisabled={!nouveau?.identifiant || !nouveau?.nom || !nouveau?.phrase}
        onCancel={() => setNouveau(null)}
        onConfirm={creer}
      >
        <Field label="Identifiant" required hint="Minuscules, chiffres, « . _ - ».">
          <TextInput value={nouveau?.identifiant || ''}
            onChange={(e) => setNouveau({ ...nouveau, identifiant: e.target.value })} />
        </Field>
        <Field label="Nom affiché" required>
          <TextInput value={nouveau?.nom || ''}
            onChange={(e) => setNouveau({ ...nouveau, nom: e.target.value })} />
        </Field>
        <Field label="Rôle" required>
          <Select value={nouveau?.role || 'technicien'}
            onChange={(e) => setNouveau({ ...nouveau, role: e.target.value })}>
            {ROLES_ORDINAIRES.map(([clef, valeur]) => (
              <option key={clef} value={clef}>{valeur.libelle}</option>
            ))}
          </Select>
        </Field>
        <Field label="Téléphone" hint="Pour les SMS d’inspection et d’urgence.">
          <TextInput value={nouveau?.telephone || ''}
            onChange={(e) => setNouveau({ ...nouveau, telephone: e.target.value })} />
        </Field>
        <Field label="Phrase de passe provisoire" required
          hint="15 caractères au moins ; quatre mots faciles à retenir conviennent.">
          <TextInput type="password" autoComplete="new-password" value={nouveau?.phrase || ''}
            onChange={(e) => setNouveau({ ...nouveau, phrase: e.target.value })} />
        </Field>
      </Dialog>

      <Dialog
        open={Boolean(aReinitialiser)}
        title={aReinitialiser ? `Nouvelle phrase de passe pour ${aReinitialiser.nom}` : ''}
        confirmLabel="Changer"
        cancelLabel="Annuler"
        confirmDisabled={phrase.length < 15}
        onCancel={() => { setAReinitialiser(null); setPhrase(''); }}
        onConfirm={reinitialiser}
      >
        <Field label="Nouvelle phrase de passe" required hint="15 caractères au moins.">
          <TextInput type="password" autoComplete="new-password" value={phrase}
            onChange={(e) => setPhrase(e.target.value)} />
        </Field>
      </Dialog>

      <Dialog
        open={Boolean(aDesactiver)}
        title="Désactiver le compte"
        irreversible="Cette personne ne recevra plus aucune alerte."
        confirmLabel="Désactiver"
        cancelLabel="Annuler"
        onCancel={() => setADesactiver(null)}
        onConfirm={desactiver}
      >
        <p>{aDesactiver?.nom} ne pourra plus se connecter ni être prévenu.</p>
      </Dialog>
    </div>
  );
}
