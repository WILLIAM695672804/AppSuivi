// Ossature de l'application : session, navigation, chargement des données, direct.

import React, { useCallback, useEffect, useRef, useState } from 'react';

import BarreHaute from './composants/BarreHaute.jsx';
import ConfirmationIdentite from './composants/ConfirmationIdentite.jsx';
import EnAttente from './composants/EnAttente.jsx';
import LimiteErreur from './composants/LimiteErreur.jsx';
import MenuLateral from './composants/MenuLateral.jsx';
import ActivationDoubleAuth from './ecrans/ActivationDoubleAuth.jsx';
import Administration from './ecrans/administration/index.jsx';
import Connexion from './ecrans/Connexion.jsx';
import FicheAlerte from './ecrans/FicheAlerte.jsx';
import Assistant from './ecrans/Assistant.jsx';
import BoiteNoire from './ecrans/BoiteNoire.jsx';
import BancEssai from './ecrans/BancEssai.jsx';
import Discussion from './ecrans/Discussion.jsx';
import {
  ArriveeAlerte, ArriveeQuestion, ATraiter, useQuestions,
} from './composants/Signalements.jsx';
import FicheEquipement from './ecrans/FicheEquipement.jsx';
import ImagesThermiques from './ecrans/ImagesThermiques.jsx';
import MesuresPilote from './ecrans/MesuresPilote.jsx';
import Perimetre from './ecrans/Perimetre.jsx';
import SanteSysteme from './ecrans/SanteSysteme.jsx';
import Interventions from './ecrans/Interventions.jsx';
import ListeAlertes from './ecrans/ListeAlertes.jsx';
import ListeEquipements from './ecrans/ListeEquipements.jsx';
import NonTrouve from './ecrans/NonTrouve.jsx';
import PermisFeu from './ecrans/PermisFeu.jsx';
import Rapports from './ecrans/Rapports.jsx';
import RisqueIncendie from './ecrans/RisqueIncendie.jsx';
import SuiviTemperatures from './ecrans/SuiviTemperatures.jsx';
import ConsoleSysteme from './ecrans/systeme/ConsoleSysteme.jsx';
import TableauDeBord from './ecrans/TableauDeBord.jsx';
import { FournisseurDonnees } from './services/donnees.jsx';
import { droitDe, ecrireAdresse, entreeMenu, lireAdresse, titrePage } from './services/routeur.js';
import {
  chargerTout, choisirSource, convertirAlerte, SESSION_EXPIREE,
} from './services/service.js';
import {
  connecterServeur, deconnecterServeur, estConsoleSysteme, fermerSession, lireSession,
  ouvrirSession, peut, sessionServeur, validerCode,
} from './services/session.js';
import { Button, EmptyState, StatusBanner } from './systeme.js';

const DELAI_AFFICHAGE_MS = 250;

function AccesRefuse({ aller }) {
  return (
    <div className="ecran">
      <EmptyState title="Écran réservé" tone="neutral"
        action={<Button variant="secondary" onClick={() => aller('tableau')}>
          Revenir au tableau de bord</Button>}>
        Votre rôle ne donne pas accès à cet écran.
      </EmptyState>
    </div>
  );
}

const ECRANS = {
  tableau: TableauDeBord,
  suivi: SuiviTemperatures,
  alertes: ListeAlertes,
  alerte: FicheAlerte,
  equipements: ListeEquipements,
  equipement: FicheEquipement,
  risque: RisqueIncendie,
  images: ImagesThermiques,
  mesures: MesuresPilote,
  sante: SanteSysteme,
  perimetre: Perimetre,
  interventions: Interventions,
  assistant: Assistant,
  permis: PermisFeu,
  decisions: BoiteNoire,
  banc: BancEssai,
  discussion: Discussion,
  rapports: Rapports,
  administration: Administration,
  introuvable: NonTrouve,
};

export default function App() {
  const depart = lireAdresse();
  const [ecran, setEcran] = useState(depart.ecran);
  const [cible, setCible] = useState(depart.cible);
  // La source (serveur ou exemple) se choisit d'abord ; la session en dépend :
  // compte réel avec le serveur, rôle choisi dans une liste en démonstration.
  const [source, setSource] = useState(null);
  const [session, setSession] = useState(null);
  const [informationConnexion, setInformationConnexion] = useState(null);
  const [theme, setTheme] = useState(
    new URLSearchParams(window.location.search).get('theme') || 'light');
  const [donnees, setDonnees] = useState(null);
  const [erreur, setErreur] = useState(null);
  const [liaison, setLiaison] = useState(false);
  const [version, setVersion] = useState(0);
  const [aTraiter, setATraiter] = useState(false);

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
  }, [theme]);

  // La console système et l'activation du second facteur nomment elles-mêmes l'onglet.
  const ecranPropre = Boolean(session)
    && (session.etape === 'inscription' || estConsoleSysteme(session));
  useEffect(() => {
    if (!ecranPropre) document.title = titrePage(ecran, cible);
  }, [ecran, cible, ecranPropre]);

  // Le bouton « retour » du navigateur doit fonctionner.
  useEffect(() => {
    const surRetour = () => {
      const adresse = lireAdresse();
      setEcran(adresse.ecran);
      setCible(adresse.cible);
    };
    window.addEventListener('hashchange', surRetour);
    return () => window.removeEventListener('hashchange', surRetour);
  }, []);

  // Le direct peut envoyer plusieurs messages par seconde : on ne réaffiche
  // qu'au rythme de l'œil, sans quoi le navigateur passe son temps à dessiner.
  const attenteAffichage = useRef(null);
  const rafraichir = useCallback(() => {
    if (attenteAffichage.current) return;
    attenteAffichage.current = setTimeout(() => {
      attenteAffichage.current = null;
      setVersion((n) => n + 1);
    }, DELAI_AFFICHAGE_MS);
  }, []);

  useEffect(() => () => clearTimeout(attenteAffichage.current), []);

  // Les durées (« il y a 12 min ») avancent même quand aucune mesure n'arrive.
  useEffect(() => {
    const minuteur = setInterval(rafraichir, 30000);
    return () => clearInterval(minuteur);
  }, [rafraichir]);

  // Choix de la source, puis reprise de la session éventuelle.
  useEffect(() => {
    let vivant = true;
    choisirSource().then(async (choisie) => {
      if (!vivant) return;
      if (choisie.mode === 'serveur') {
        const reprise = await sessionServeur().catch(() => ({ absente: true }));
        if (!vivant) return;
        if (reprise.absente) setInformationConnexion(reprise);
        else setSession(reprise);
      } else {
        setSession(lireSession());
      }
      setSource(choisie);
    });
    return () => { vivant = false; };
  }, []);

  // Session expirée ou fermée côté serveur : retour à l'écran de connexion.
  useEffect(() => {
    const surExpiration = () => {
      setSession(null);
      setDonnees(null);
      setInformationConnexion({ detail: 'Session expirée : reconnectez-vous.' });
    };
    window.addEventListener(SESSION_EXPIREE, surExpiration);
    return () => window.removeEventListener(SESSION_EXPIREE, surExpiration);
  }, []);

  // Chargement des données de la source choisie, une fois connecté. La console du
  // super-administrateur et l'activation du second facteur n'en ont pas besoin.
  const exploitation = Boolean(session) && session.etape !== 'inscription'
    && !estConsoleSysteme(session);
  useEffect(() => {
    if (!exploitation || !source) return undefined;
    let vivant = true;
    let arreter = () => {};
    chargerTout(source)
      .then((chargees) => {
        if (!vivant) return;
        setDonnees(chargees);
        setLiaison(chargees.mode === 'serveur');
        const seDesabonner = chargees.abonner(rafraichir);
        const arreterDirect = chargees.ecouter(
          (message) => {
            if (message.type === 'niveaux') chargees.appliquerNiveaux(message.niveaux);
            if (message.type === 'alerte' && message.alerte) {
              chargees.appliquerAlerte(convertirAlerte(message.alerte));
            }
            if (message.type === 'technique' && message.alerte) {
              chargees.alerteTechnique = message.alerte;
            }
            if (message.type === 'erreur') chargees.derniereErreur = message.message;
            if (message.type === 'suspensions') {
              chargees.appliquerSuspensions(message.actives, message.inondation);
            }
            rafraichir();
          },
          (etat) => setLiaison(etat));
        arreter = () => { seDesabonner(); arreterDirect(); };
      })
      .catch((e) => { if (vivant) setErreur(e.message || String(e)); });
    return () => { vivant = false; arreter(); };
  }, [exploitation, session, source, rafraichir]);

  // Questions de l'IA : relues chaque minute, pour le volet « À traiter » et leur arrivée.
  const questions = useQuestions(donnees && { ...donnees, session });

  const aller = useCallback((nom, identifiant = null) => {
    setEcran(nom);
    setCible(identifiant);
    window.location.hash = ecrireAdresse(nom, identifiant);
    window.scrollTo(0, 0);
  }, []);

  if (!source) {
    return (
      <div className="application application-simple">
        <EnAttente hauteur={200} libelle="Recherche du serveur…" />
      </div>
    );
  }

  const seDeconnecter = () => {
    if (source.mode === 'serveur') deconnecterServeur();
    else fermerSession();
    setSession(null);
    setDonnees(null);
    setInformationConnexion(null);
  };

  if (!session) {
    const surConnexion = source.mode === 'serveur'
      ? async (identifiant, phrase) => {
        const resultat = await connecterServeur(identifiant, phrase);
        // compte privilégié : l'écran de connexion demande ensuite le code
        if (resultat.etape === 'code') return resultat;
        setSession(resultat);
        return null;
      }
      : (nom, role) => setSession(ouvrirSession(nom, role));
    return (
      <Connexion mode={source.mode} information={informationConnexion}
        surConnexion={surConnexion}
        surCode={async (defi, code) => setSession(await validerCode(defi, code))} />
    );
  }

  if (session.etape === 'inscription') {
    return (
      <ActivationDoubleAuth session={session} surActivee={setSession}
        seDeconnecter={seDeconnecter} />
    );
  }

  if (estConsoleSysteme(session)) {
    return (
      <ConsoleSysteme session={session} theme={theme}
        basculerTheme={() => setTheme(theme === 'light' ? 'dark' : 'light')}
        seDeconnecter={seDeconnecter} />
    );
  }

  if (erreur) {
    return (
      <div className="application application-simple">
        <StatusBanner kind="technique" title="Données indisponibles">{erreur}</StatusBanner>
      </div>
    );
  }
  if (!donnees) {
    return (
      <div className="application application-simple">
        <EnAttente hauteur={200} libelle="Chargement des données du site…" />
      </div>
    );
  }

  // Un écran réservé ne s'affiche pas sur simple adresse : le serveur refuse
  // déjà ses données, l'interface refuse l'écran lui-même.
  const droitManquant = droitDe(ecran) && !peut(session, droitDe(ecran));
  const Ecran = droitManquant ? AccesRefuse : (ECRANS[ecran] || NonTrouve);

  return (
    <FournisseurDonnees donnees={{ ...donnees, session, version }}>
      {/* Surtout pas de « key » variable ici : elle remonterait tout l'arbre à
          chaque mesure reçue, et les écrans rechargeraient leurs courbes sans fin. */}
      <div className="application">
        <MenuLateral ecran={entreeMenu(ecran)} aller={aller} session={session}
          nbAlertes={donnees.alertes.length} />
        <main>
          <ArriveeAlerte D={{ ...donnees, session }} aller={aller} />
          <BarreHaute
            nbATraiter={donnees.alertes.filter((a) => a.etat === 'ouverte').length
              + (donnees.alerteTechnique ? 1 : 0) + questions.ouvertes.length}
            ouvrirATraiter={donnees.mode === 'serveur' ? () => setATraiter(!aTraiter) : undefined}
            nomSite={donnees.nomSite}
            mode={donnees.mode}
            liaison={liaison}
            theme={theme}
            session={session}
            basculerTheme={() => setTheme(theme === 'light' ? 'dark' : 'light')}
            seDeconnecter={seDeconnecter}
          />
          {donnees.mode === 'exemple' && (
            <StatusBanner kind="demonstration" title="Mode démonstration">
              Le serveur n’est pas joignable : les écrans affichent des données d’exemple.
            </StatusBanner>
          )}
          {donnees.derniereErreur && (
            <StatusBanner kind="technique" title="Action refusée" actionLabel="Fermer"
              onAction={() => { donnees.derniereErreur = null; rafraichir(); }}>
              {donnees.derniereErreur}
            </StatusBanner>
          )}
          <LimiteErreur key={ecran + (cible || '')}>
            <Ecran id={cible} aller={aller} />
          </LimiteErreur>
        </main>
        <ATraiter D={{ ...donnees, session }} questions={questions} ouvert={aTraiter}
          fermer={() => setATraiter(false)} aller={aller} />
        <ArriveeQuestion D={{ ...donnees, session }} questions={questions}
          urgenceEnCours={donnees.alertes.some((a) => a.niveau === 'urgence' && a.etat === 'ouverte')} />
        <ConfirmationIdentite />
      </div>
    </FournisseurDonnees>
  );
}
