"""Extension Blender « SASI » : lancer un scénario et voir SASI y répondre.

    ~/Téléchargements/blender-5.3.0-linux-x64/blender jumeau_blender/usine_SIM01.blend \
        -P jumeau_blender/extension_sasi.py

Panneau : vue 3D → barre latérale (touche N) → onglet « SASI ».

Au lancement, trois heures de mise en route sont publiées d'une traite : SASI
dispose ainsi de l'historique qu'il aurait en production (démarrages et arrêts
déjà vus). Les alertes nées pendant cette mise en route sont exclues du bilan.

Ensuite, toutes les 10 s de temps simulé :
  1. fait avancer le scénario (jumeau_blender/scenarios.py) ;
  2. publie mesures, contexte et journal des pannes sur MQTT, comme le ferait le
     jumeau livré — l'horloge est annoncée au lancement ;
  3. lit en retour `sasi/<site>/alertes` et `sasi/<site>/niveaux` ;
  4. met la maquette à jour :
       - au-dessus de chaque équipement, la température simulée — la vérité du
         jumeau — en bleu foncé, orange au-delà du seuil d'inspection, rouge au-delà
         du seuil d'urgence ;
       - la couleur de l'équipement — l'avis de SASI — vert, bleu, jaune,
         orange ou rouge selon le niveau reçu ; teinte d'origine tant que SASI
         ne s'est pas prononcé ;
       - les sirènes clignotent dès qu'un équipement est en urgence.
  5. compare les alertes reçues à la solution de référence du scénario.

À l'arrêt, le bilan est écrit dans jumeau_blender/resultats/.

Le serveur de messages se règle dans le panneau ; compte, mot de passe et
chiffrement viennent de l'environnement (SASI_MQTT_UTILISATEUR, …), comme pour
les autres services de SASI (voir messagerie.py).
"""

bl_info = {
    "name": "SASI — scénarios du jumeau numérique",
    "author": "SASI",
    "version": (1, 0, 0),
    "blender": (4, 2, 0),
    "location": "Vue 3D > barre latérale > SASI",
    "category": "3D View",
}

import collections
import json
import os
import queue
import sys
import textwrap
import time
import traceback
from datetime import datetime
from pathlib import Path

import bpy


def _dossier_extension():
    """Dossier de ce fichier, qu'il soit lancé par -P ou depuis l'éditeur de texte."""
    candidat = Path(globals().get("__file__", ""))
    if candidat.is_file():
        return candidat.resolve().parent
    if bpy.data.filepath:
        return Path(bpy.data.filepath).resolve().parent
    return Path.cwd() / "jumeau_blender"


ICI = _dossier_extension()
RACINE = ICI.parent
RESULTATS = ICI / "resultats"
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from jumeau_blender import scenarios          # noqa: E402
from jumeau_blender import animations         # noqa: E402
from ia.site import Site                      # noqa: E402


def _importer_paho():
    """paho-mqtt n'est pas livré avec Blender : on l'emprunte à l'environnement
    virtuel de SASI (bibliothèque pur Python, indifférente à la version mineure).
    Ajouté en fin de chemin, il ne masque aucun module de Blender."""
    try:
        import paho.mqtt.client  # noqa: F401
        return None
    except ImportError:
        pass
    candidats = sorted((RACINE / "venv" / "lib").glob("python3*/site-packages"))   # Linux
    candidats.append(RACINE / "venv" / "Lib" / "site-packages")                   # Windows
    candidats.append(RACINE / "bibliotheques")                  # paquet autonome du jumeau
    for dossier in candidats:
        if (dossier / "paho").is_dir():
            sys.path.append(str(dossier))
            try:
                import paho.mqtt.client  # noqa: F401
                return None
            except ImportError:
                continue
    return (f"paho-mqtt introuvable. Installez-le pour Blender : "
            f"{sys.executable} -m pip install paho-mqtt")


SOUCI_PAHO = _importer_paho()

COULEURS_NIVEAU = {
    "normal": (0.15, 0.65, 0.25), "information": (0.20, 0.45, 0.90),
    "surveillance": (0.95, 0.85, 0.10), "inspection": (1.00, 0.50, 0.05),
    "urgence": (0.90, 0.05, 0.05),
}
COULEUR_TEXTE = {"normal": (0.05, 0.20, 0.55), "inspection": (1.00, 0.50, 0.05),
                 "urgence": (0.90, 0.05, 0.05)}
SIRENE_ALLUMEE, SIRENE_ETEINTE = (1.0, 0.0, 0.0), (0.25, 0.08, 0.02)
COLLECTION_MESURES = "Mesures en direct"
INTERVALLE_TIC_S = 0.05
PAS_MISE_EN_ROUTE_PAR_TIC = 60     # 3 h d'historique en une vingtaine de tics

SESSION = None                     # session en cours, une seule à la fois
_SITE = None
_LISTE = []                        # éléments de la liste déroulante des scénarios


def site():
    global _SITE
    if _SITE is None:
        _SITE = Site.charger(scenarios.NOM_SITE)
    return _SITE


def recharger_liste():
    _LISTE.clear()
    for chemin in scenarios.chemins():
        try:
            titre = scenarios.charger(chemin)["titre"]
        except (ValueError, KeyError):
            titre = "(fichier illisible)"
        _LISTE.append((chemin.stem, chemin.stem, titre))
    if not _LISTE:
        _LISTE.append(("", "(aucun scénario)", ""))


def elements_scenarios(self, context):
    return _LISTE


# ---------------------------------------------------------------- maquette
def equipements_maquette():
    """{identifiant SASI: objet} des équipements surveillés présents dans la maquette."""
    collection = bpy.data.collections.get("Equipements surveilles")
    objets = collection.all_objects if collection else bpy.data.objects
    return {o["sasi_id"]: o for o in objets if "sasi_id" in o}


def couleur_neutre(objet):
    valeur = objet.get("sasi_couleur_neutre")
    return tuple(valeur)[:3] if valeur is not None else (0.6, 0.6, 0.6)


def collection_mesures():
    collection = bpy.data.collections.get(COLLECTION_MESURES)
    if collection is None:
        collection = bpy.data.collections.new(COLLECTION_MESURES)
        bpy.context.scene.collection.children.link(collection)
    return collection


def texte_mesure(identifiant, objet):
    """Étiquette de température au-dessus de l'équipement, créée au besoin."""
    nom = f"T-{identifiant}"
    texte = bpy.data.objects.get(nom)
    if texte is not None:
        return texte
    courbe = bpy.data.curves.new(nom, "FONT")
    courbe.size = 0.5 if identifiant.startswith("Z4-ARM") else 1.2
    courbe.align_x = "CENTER"
    materiau = bpy.data.materials.get("SASI-Couleur-Objet")
    if materiau is not None:
        courbe.materials.append(materiau)
    texte = bpy.data.objects.new(nom, courbe)
    texte.location = objet.matrix_world.translation.copy()
    # Au-dessus de l'étiquette « identifiant / nom », qu'elle ne doit pas masquer.
    etiquette = bpy.data.objects.get(f"ETIQ-{identifiant}") or \
        bpy.data.objects.get(f"ETIQ-{identifiant[:-2]}")
    if etiquette is not None:
        texte.location.z = etiquette.matrix_world.translation.z + etiquette.dimensions.y + 0.3
    else:
        texte.location.z += max(v[2] for v in objet.bound_box) * objet.scale.z + 0.6
    if identifiant.startswith("Z4-ARM"):               # trois phases côte à côte : en escalier
        texte.location.z += 0.6 * "ABC".index(identifiant[-1])
    texte.rotation_euler = (1.5708, 0.0, 0.0)          # debout, lisible depuis le sud
    collection_mesures().objects.link(texte)
    return texte


# Vitrine réaliste (finition_realiste.py) : la peinture garde sa teinte et l'avis
# de SASI s'y ajoute en lueur, dosée par cette propriété. Sans effet sur la maquette.
ECLAT_NIVEAU = {"information": 0.15, "surveillance": 0.3, "inspection": 0.6, "urgence": 1.0}


def appliquer(session):
    objets = equipements_maquette()
    instantane = session.dernier
    temperatures = instantane["temperatures"] if instantane else {}
    animations.appliquer(session.fiche, session.minute, temperatures, site())
    if animations.vue_thermique_active():
        reglages = bpy.context.scene
        animations.colorer_thermique(temperatures, instantane["ambiances"] if instantane else {},
                                     site(), reglages.sasi_thermique_min,
                                     reglages.sasi_thermique_max)
        return
    for identifiant, objet in objets.items():
        niveau = session.comparaison.niveaux.get(identifiant)
        objet["sasi_eclat"] = ECLAT_NIVEAU.get(niveau, 0.0)
        objet.color = (*(COULEURS_NIVEAU.get(niveau) or couleur_neutre(objet)), 1.0)
        if instantane and identifiant in instantane["temperatures"]:
            t = instantane["temperatures"][identifiant]
            texte = texte_mesure(identifiant, objet)
            texte.data.body = f"{t:.1f} °C"
            physique = scenarios.niveau_par_seuils(site(), identifiant, t)
            texte.color = (*COULEUR_TEXTE[physique], 1.0)
    alarme = "urgence" in session.comparaison.niveaux.values()
    allumee = alarme and int(time.monotonic() * 2) % 2 == 0
    for objet in bpy.data.objects:
        if objet.name.startswith("SASI-SIRENE-"):
            objet.color = (*(SIRENE_ALLUMEE if allumee else SIRENE_ETEINTE), 1.0)


def effacer_maquette():
    animations.effacer()
    if bpy.context.scene.get("sasi_vue_thermique"):
        bpy.context.scene["sasi_vue_thermique"] = False      # sans relancer le rappel
    for objet in equipements_maquette().values():
        objet["sasi_eclat"] = 0.0
        objet.color = (*couleur_neutre(objet), 1.0)
    for objet in bpy.data.objects:
        if objet.name.startswith("SASI-SIRENE-"):
            objet.color = (*SIRENE_ETEINTE, 1.0)
    collection = bpy.data.collections.get(COLLECTION_MESURES)
    if collection is not None:
        for objet in list(collection.objects):
            courbe = objet.data
            bpy.data.objects.remove(objet)
            bpy.data.curves.remove(courbe)
        bpy.data.collections.remove(collection)


def rafraichir():
    gestionnaire = bpy.context.window_manager
    if gestionnaire is None:
        return
    for fenetre in gestionnaire.windows:
        for zone in fenetre.screen.areas:
            if zone.type == "VIEW_3D":
                zone.tag_redraw()


# ---------------------------------------------------------------- session
class Session:
    """Un scénario en cours : déroulement, liaison MQTT, réponses de SASI.

    Hors ligne (prévisualisation), rien n'est publié ni écouté : on regarde le
    scénario et ses animations sans faire tourner SASI.
    """

    def __init__(self, fiche, serveur, port, facteur, hors_ligne=False):
        self.fiche = fiche
        self.site = site()
        self.hors_ligne = hors_ligne
        self.deroulement = scenarios.Deroulement(fiche, self.site, prechauffer=hors_ligne)
        self.mise_en_route = self.deroulement.prechauffage()
        self.en_mise_en_route = not hors_ligne
        self.comparaison = scenarios.Comparaison(fiche)
        self.facteur = facteur or fiche["facteur"]
        self.periode = scenarios.PAS_S / self.facteur
        self.recus = queue.Queue()
        self.journal = collections.deque(maxlen=8)
        self.dernieres = collections.deque(maxlen=5)
        self.dernier = None
        self.pas = 0
        self.erreur = None
        self.actif = True
        self.connecte = False
        identifiant = self.site.identifiant
        self.client = None
        if hors_ligne:
            self.depart = time.monotonic()
            return

        import messagerie
        self.client = messagerie.client(f"sasi-blender-{os.getpid()}")

        def a_la_connexion(client, donnees, drapeaux, code, proprietes=None):
            self.connecte = not getattr(code, "is_failure", False)
            client.subscribe(f"sasi/{identifiant}/alertes", qos=1)
            client.subscribe(f"sasi/{identifiant}/niveaux", qos=1)

        def a_la_reception(client, donnees, message):
            self.recus.put((message.topic, message.payload))   # traité dans le fil de Blender

        self.client.on_connect = a_la_connexion
        self.client.on_message = a_la_reception
        messagerie.connecter(self.client, serveur or None, port or None)
        self.client.loop_start()
        self.publier(*self.deroulement.horloge("accelere", self.facteur))
        self.depart = time.monotonic()

    def publier(self, sujet, charge):
        if self.client is None:
            return
        self.client.publish(sujet, json.dumps(charge, ensure_ascii=False), qos=1)

    @property
    def minute(self):
        return self.dernier["minute"] if self.dernier else 0.0

    def tic(self):
        if self.en_mise_en_route:
            # Historique publié d'une traite, avant que l'horloge du scénario parte.
            for _ in range(PAS_MISE_EN_ROUTE_PAR_TIC):
                instantane = next(self.mise_en_route, None)
                if instantane is None:
                    self.en_mise_en_route = False
                    self.depart = time.monotonic()
                    self.journal.appendleft("    0 min  début du scénario")
                    break
                for sujet, charge in self.deroulement.messages(instantane):
                    self.publier(sujet, charge)
                self.dernier = instantane
        elif not self.deroulement.fini:
            du = int((time.monotonic() - self.depart) / self.periode) + 1
            rattrapage = 0
            while self.pas < du and not self.deroulement.fini and rattrapage < 200:
                instantane = self.deroulement.avancer()
                for sujet, charge in self.deroulement.messages(instantane):
                    self.publier(sujet, charge)
                for evenement, panne in instantane["evenements"]:
                    self.journal.appendleft(
                        f"{instantane['minute']:5.0f} min  {panne['id_panne']} "
                        f"{'commence' if evenement == 'debut' else 'se termine'} "
                        f"({panne['equipement']})")
                self.dernier = instantane
                self.pas += 1
                rattrapage += 1
            if self.deroulement.fini:
                self.journal.appendleft(f"{self.minute:5.0f} min  fin du scénario — "
                                        "SASI reste écouté jusqu'à l'arrêt")
        while True:
            try:
                sujet, charge = self.recus.get_nowait()
            except queue.Empty:
                break
            try:
                fiche = json.loads(charge)
            except ValueError:
                continue
            if sujet.endswith("/alertes"):
                self.comparaison.noter_alerte(fiche, self.minute)
                self.dernieres.appendleft(fiche)
            elif sujet.endswith("/niveaux"):
                self.comparaison.noter_niveaux(fiche.get("niveaux") or {}, self.minute)
        appliquer(self)

    def arreter(self):
        if not self.actif:
            return None
        self.actif = False
        if self.client is None:
            return None                        # prévisualisation : pas de bilan
        try:
            # fin du scénario : le service des alertes rétablit les SMS
            self.publier(f"sasi/{self.site.identifiant}/jumeau/horloge", {
                "site": self.site.identifiant, "mode": "reel", "facteur": 1,
                "scenario": None, "fin_essai": self.fiche["id"]})
            time.sleep(0.2)
            self.client.loop_stop()
            self.client.disconnect()
        except Exception:                      # liaison déjà rompue : rien à fermer
            pass
        RESULTATS.mkdir(parents=True, exist_ok=True)
        chemin = RESULTATS / f"{self.fiche['id']}_{datetime.now():%Y%m%d-%H%M%S}.json"
        chemin.write_text(json.dumps({
            "bilan": self.comparaison.bilan(), "facteur": self.facteur,
            "minutes_jouees": round(self.minute, 1),
            "alertes": list(self.comparaison.alertes.values()),
            "erreur": self.erreur,
        }, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        return chemin


def _tic():
    session = SESSION
    if session is None or not session.actif:
        return None
    try:
        session.tic()
    except Exception as souci:                 # un minuteur qui lève est désinscrit
        session.erreur = repr(souci)
        traceback.print_exc()
        session.arreter()
        return None
    rafraichir()
    return INTERVALLE_TIC_S


def arreter_session():
    chemin = SESSION.arreter() if SESSION else None
    if bpy.app.timers.is_registered(_tic):
        bpy.app.timers.unregister(_tic)
    return chemin


# ---------------------------------------------------------------- opérateurs
class _LancementCommun:
    """Tronc commun de « Lancer » et « Prévisualiser ». Il n'est PAS déclaré à
    Blender : faire hériter un opérateur d'un autre opérateur déjà déclaré fait
    perdre à Blender 5 le lien avec la classe parente (« unable to get Python
    class for RNA struct 'SASI_OT_lancer' »), et « Lancer » ne fait plus rien."""
    hors_ligne = False

    def execute(self, context):
        global SESSION
        if SOUCI_PAHO and not self.hors_ligne:
            self.report({"ERROR"}, SOUCI_PAHO)
            return {"CANCELLED"}
        reglages = context.scene
        if not reglages.sasi_scenario:
            self.report({"ERROR"}, "aucun scénario sélectionné")
            return {"CANCELLED"}
        fiche = scenarios.charger(reglages.sasi_scenario)
        erreurs, _ = scenarios.controler(fiche, site(), scenarios.objets_maquette())
        if erreurs:
            self.report({"ERROR"}, f"scénario invalide : {erreurs[0]}")
            return {"CANCELLED"}
        if SESSION and SESSION.actif:
            arreter_session()
        effacer_maquette()
        try:
            SESSION = Session(fiche, reglages.sasi_serveur, reglages.sasi_port,
                              reglages.sasi_facteur, hors_ligne=self.hors_ligne)
        except OSError as souci:
            self.report({"ERROR"}, f"serveur de messages injoignable : {souci}")
            return {"CANCELLED"}
        bpy.app.timers.register(_tic, first_interval=0.0)
        self.report({"INFO"}, f"{fiche['id']} lancé, ×{SESSION.facteur}"
                    + (" (prévisualisation, sans SASI)" if self.hors_ligne else ""))
        return {"FINISHED"}


class SASI_OT_lancer(_LancementCommun, bpy.types.Operator):
    bl_idname = "sasi.lancer"
    bl_label = "Lancer le scénario"
    bl_description = "Publie le scénario sur MQTT et écoute la réponse de SASI"
    hors_ligne = False


class SASI_OT_previsualiser(_LancementCommun, bpy.types.Operator):
    bl_idname = "sasi.previsualiser"
    bl_label = "Prévisualiser sans SASI"
    bl_description = "Déroule le scénario et ses animations sans rien publier"
    hors_ligne = True


def points_de_vue(self, context):
    _VUES.clear()
    noms = sorted(o.name for o in bpy.data.objects if o.type == "CAMERA")
    for nom in sorted(noms, key=lambda n: (not n.startswith("VUE-GEN"), not n.startswith("CAM"), n)):
        _VUES.append((nom, nom, "caméra thermique" if nom.startswith("CAM") else "point de vue"))
    return _VUES or [("", "(aucun)", "")]


_VUES = []


class SASI_OT_regarder(bpy.types.Operator):
    bl_idname = "sasi.regarder"
    bl_label = "Regarder"
    bl_description = "Voir la maquette depuis ce point de vue ou cette caméra thermique"

    def execute(self, context):
        camera = bpy.data.objects.get(context.scene.sasi_point_de_vue)
        if camera is None:
            return {"CANCELLED"}
        context.scene.camera = camera
        champs = bpy.data.collections.get("Champs de vision")
        if champs is not None:            # depuis une caméra, son propre cône gênerait
            champs.hide_viewport = camera.name.startswith("CAM-")
        for fenetre in context.window_manager.windows:
            for zone in fenetre.screen.areas:
                if zone.type == "VIEW_3D":
                    zone.spaces.active.region_3d.view_perspective = "CAMERA"
        return {"FINISHED"}


def basculer_thermique(self, context):
    if self.sasi_vue_thermique:
        animations.entrer_vue_thermique()
    else:
        animations.quitter_vue_thermique()
    if SESSION is not None:
        appliquer(SESSION)
    elif self.sasi_vue_thermique:
        animations.colorer_thermique({}, {}, site(), self.sasi_thermique_min,
                                     self.sasi_thermique_max)


class SASI_OT_arreter(bpy.types.Operator):
    bl_idname = "sasi.arreter"
    bl_label = "Arrêter"
    bl_description = "Coupe la liaison et enregistre le bilan dans jumeau_blender/resultats"

    def execute(self, context):
        chemin = arreter_session()
        if chemin:
            self.report({"INFO"}, f"bilan enregistré : {chemin.name}")
        return {"FINISHED"}


class SASI_OT_effacer(bpy.types.Operator):
    bl_idname = "sasi.effacer"
    bl_label = "Remettre la maquette à zéro"
    bl_description = "Couleurs d'origine, températures et sirènes effacées"

    def execute(self, context):
        if SESSION and SESSION.actif:
            self.report({"WARNING"}, "arrêtez d'abord le scénario")
            return {"CANCELLED"}
        effacer_maquette()
        return {"FINISHED"}


class SASI_OT_recharger(bpy.types.Operator):
    bl_idname = "sasi.recharger"
    bl_label = "Relire les scénarios"
    bl_description = "Relit le dossier jumeau_blender/scenarios"

    def execute(self, context):
        recharger_liste()
        return {"FINISHED"}


# ---------------------------------------------------------------- panneau
def paragraphe(colonne, texte, largeur=46):
    for ligne in textwrap.wrap(texte, largeur) or [""]:
        colonne.label(text=ligne)


class SASI_PT_scenarios(bpy.types.Panel):
    bl_idname = "SASI_PT_scenarios"
    bl_label = "Scénarios SASI"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "SASI"

    def draw(self, context):
        mise_en_page = self.layout
        reglages = context.scene
        if SOUCI_PAHO:
            paragraphe(mise_en_page.box(), SOUCI_PAHO)

        boite = mise_en_page.box()
        ligne = boite.row(align=True)
        ligne.prop(reglages, "sasi_scenario", text="")
        ligne.operator("sasi.recharger", text="", icon="FILE_REFRESH")
        ligne = boite.row(align=True)
        ligne.prop(reglages, "sasi_serveur", text="Serveur")
        ligne.prop(reglages, "sasi_port", text="")
        boite.prop(reglages, "sasi_facteur", text="Accélération (0 = celle du scénario)")
        en_cours = SESSION is not None and SESSION.actif
        ligne = boite.row(align=True)
        ligne.operator("sasi.lancer", icon="PLAY")
        ligne.operator("sasi.arreter", icon="PAUSE")
        ligne = boite.row(align=True)
        ligne.operator("sasi.previsualiser", icon="HIDE_OFF")
        ligne.operator("sasi.effacer", icon="LOOP_BACK", text="Remettre à zéro")

        boite = mise_en_page.box()
        ligne = boite.row(align=True)
        ligne.prop(reglages, "sasi_point_de_vue", text="")
        ligne.operator("sasi.regarder", icon="CAMERA_DATA")
        boite.prop(reglages, "sasi_vue_thermique", text="Vue thermique (palette fer chaud)",
                   icon="LIGHT_SUN")
        if reglages.sasi_vue_thermique:
            ligne = boite.row(align=True)
            ligne.prop(reglages, "sasi_thermique_min", text="Min °C")
            ligne.prop(reglages, "sasi_thermique_max", text="Max °C")

        if reglages.sasi_scenario and SESSION is None:
            try:
                fiche = scenarios.charger(reglages.sasi_scenario)
                paragraphe(mise_en_page.box(), fiche["resume"])
            except (FileNotFoundError, ValueError):
                pass
        if SESSION is None:
            return
        fiche = SESSION.fiche

        boite = mise_en_page.box()
        boite.label(text=fiche["titre"], icon="SEQUENCE")
        if SESSION.erreur:
            paragraphe(boite, f"Erreur : {SESSION.erreur}")
        instant = SESSION.deroulement.instant()
        etat = "mise en route" if en_cours and SESSION.en_mise_en_route else \
            "en cours" if en_cours and not SESSION.deroulement.fini else \
            "écoute de SASI" if en_cours else "arrêté"
        boite.label(text=f"{instant:%d/%m %H:%M} simulé — ×{SESSION.facteur} — {etat}")
        if SESSION.hors_ligne:
            boite.label(text="Prévisualisation : SASI n'est pas sollicité", icon="HIDE_OFF")
        else:
            boite.label(text="Serveur : " + ("connecté" if SESSION.connecte else "connexion…"),
                        icon="LINKED" if SESSION.connecte else "UNLINKED")
        boite.progress(factor=min(max(SESSION.minute, 0.0) / fiche["duree_min"], 1.0),
                       text=f"{SESSION.minute:.0f} / {fiche['duree_min']} min")
        for ligne in SESSION.journal:
            boite.label(text=ligne)
        if SESSION.hors_ligne:
            return

        boite = mise_en_page.box()
        boite.label(text="Avis de SASI", icon="INFO")
        anormaux = {e: n for e, n in SESSION.comparaison.niveaux.items() if n != "normal"}
        if not anormaux:
            boite.label(text="Tous les équipements au niveau normal"
                        if SESSION.comparaison.niveaux else "Aucun niveau reçu")
        for equipement, niveau in sorted(anormaux.items()):
            boite.label(text=f"{equipement} : {niveau}")
        for alerte in SESSION.dernieres:
            colonne = boite.column(align=True)
            colonne.label(text=f"{alerte.get('id')} {alerte.get('equipement')} — "
                               f"{alerte.get('niveau')} ({alerte.get('etat')})")
            for champ in ("raison", "cause", "action"):
                if alerte.get(champ):
                    paragraphe(colonne, f"{champ.capitalize()} : {alerte[champ]}")

        bilan = SESSION.comparaison.bilan()
        boite = mise_en_page.box()
        boite.label(text=f"Comparaison — {bilan['verdict']}", icon="CHECKMARK"
                    if bilan["verdict"] == "réussi" else "ERROR")
        boite.label(text=f"Niveau attendu {bilan['niveau_attendu']}, "
                         f"atteint {bilan['niveau_atteint']}")
        for panne in bilan["pannes"]:
            delai = "non détectée" if panne["delai_min"] is None else \
                f"détectée en {panne['delai_min']:.0f} min" + \
                ("" if panne["dans_les_temps"] else " (trop tard)")
            boite.label(text=f"{panne['id_panne']} {panne['equipement']} : {delai}")
        if bilan["detection_max_min"] is not None:
            boite.label(text=f"Délai visé : {bilan['detection_max_min']} min au plus")
        for fausse in bilan["fausses_alertes"]:
            boite.label(text=f"Fausse alerte : {fausse['equipement']} {fausse['niveau']} "
                             f"à {fausse['minute']:.0f} min", icon="CANCEL")

        boite = mise_en_page.box()
        boite.prop(reglages, "sasi_montrer_solution", text="Solution de référence",
                   icon="HIDE_OFF" if reglages.sasi_montrer_solution else "HIDE_ON")
        if reglages.sasi_montrer_solution:
            solution = fiche["solution"]
            paragraphe(boite, f"Cause : {solution['cause']}")
            for rang, action in enumerate(solution["actions"], 1):
                paragraphe(boite, f"{rang}. {action}")
            for piste in solution["fausses_pistes"]:
                paragraphe(boite, f"Fausse piste : {piste}")


# ---------------------------------------------------------------- enregistrement
CLASSES = (SASI_OT_lancer, SASI_OT_previsualiser, SASI_OT_regarder,
           SASI_OT_arreter, SASI_OT_effacer, SASI_OT_recharger,
           SASI_PT_scenarios)


def register():
    recharger_liste()
    for classe in CLASSES:
        bpy.utils.register_class(classe)
    scene = bpy.types.Scene
    scene.sasi_scenario = bpy.props.EnumProperty(name="Scénario", items=elements_scenarios)
    scene.sasi_serveur = bpy.props.StringProperty(
        name="Serveur", default=os.environ.get("SASI_MQTT", "localhost"))
    scene.sasi_port = bpy.props.IntProperty(name="Port", min=1, max=65535,
                                            default=int(os.environ.get("SASI_MQTT_PORT", "1883")))
    scene.sasi_facteur = bpy.props.IntProperty(name="Accélération", default=0, min=0, max=3600)
    scene.sasi_point_de_vue = bpy.props.EnumProperty(name="Point de vue", items=points_de_vue)
    scene.sasi_vue_thermique = bpy.props.BoolProperty(
        name="Vue thermique", default=False, update=basculer_thermique,
        description="Couleurs de température, comme sur l'écran d'une caméra FLIR")
    scene.sasi_thermique_min = bpy.props.FloatProperty(name="Min", default=20.0)
    scene.sasi_thermique_max = bpy.props.FloatProperty(name="Max", default=120.0)
    scene.sasi_montrer_solution = bpy.props.BoolProperty(
        name="Montrer la solution", default=False,
        description="Masquée par défaut : formulez d'abord votre propre diagnostic")


def unregister():
    arreter_session()
    animations.effacer()
    for nom in ("sasi_scenario", "sasi_serveur", "sasi_port", "sasi_facteur",
                "sasi_montrer_solution", "sasi_point_de_vue", "sasi_vue_thermique",
                "sasi_thermique_min", "sasi_thermique_max"):
        if hasattr(bpy.types.Scene, nom):
            delattr(bpy.types.Scene, nom)
    for classe in reversed(CLASSES):
        if getattr(classe, "is_registered", False):
            bpy.utils.unregister_class(classe)


if __name__ == "__main__":
    # Relancé depuis l'éditeur de texte : on retire d'abord l'ancienne version.
    if hasattr(bpy.types, "SASI_PT_scenarios"):
        try:
            unregister()
        except RuntimeError:
            pass
    register()
