"""Outils de l'IA du site : ce que le LLM peut lire, et rien d'autre.

Le LLM tourne sur un poste du site ; il demande au serveur d'exécuter ces
outils par le relais. Tous sont en lecture seule : l'IA informe, elle ne prend
en charge, ne clôture, ne suspend et ne commande rien.

Chaque résultat porte ses « sources » (titre, extrait, lien dans l'application) :
la réponse les cite par leur numéro. Les noms des personnes sont retirés
(loi n° 2024/017, minimisation) : seuls comptent les faits du site.
"""

import re
import time
import unicodedata

NOMBRE_MAX = 20

# Description au format des « tools » d'une API compatible OpenAI (llama.cpp).
OUTILS = [
    {"name": "etat_du_site",
     "description": "Niveau de chaque équipement et alertes en cours, maintenant.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "fiche_equipement",
     "description": "Fiche d'un équipement : nom, zone, famille, plage normale, seuils, "
                    "niveau, dernière température mesurée et attendue.",
     "parameters": {"type": "object", "properties": {
         "equipement": {"type": "string",
                        "description": "Code de l'équipement ou son nom, tel que dit par l'utilisateur"}},
         "required": ["equipement"]}},
    {"name": "mesures_recentes",
     "description": "Résumé des températures d'un équipement sur les dernières heures : "
                    "minimum, maximum, dernière mesure, écart moyen à l'attendu, pente.",
     "parameters": {"type": "object", "properties": {
         "equipement": {"type": "string"},
         "heures": {"type": "integer", "description": "1 à 24", "default": 6}},
         "required": ["equipement"]}},
    {"name": "fiche_alerte",
     "description": "Une alerte : raison, facteurs, cause probable, prévision, état, "
                    "compte rendu de clôture.",
     "parameters": {"type": "object", "properties": {
         "alerte": {"type": "string", "description": "Identifiant de l'alerte"}},
         "required": ["alerte"]}},
    {"name": "historique",
     "description": "Alertes passées et bons d'intervention d'un équipement (ou du site), "
                    "avec comptes rendus et travaux.",
     "parameters": {"type": "object", "properties": {
         "equipement": {"type": "string", "description": "Facultatif"}}}},
    {"name": "decisions_de_l_ia",
     "description": "Dernières décisions de l'IA (boîte noire) : changements de niveau et "
                    "leur récit chiffré.",
     "parameters": {"type": "object", "properties": {
         "equipement": {"type": "string", "description": "Facultatif"},
         "nombre": {"type": "integer", "default": 3}}}},
    {"name": "rechercher_documents",
     "description": "Recherche dans les documents du site : fiches, comptes rendus, bons, "
                    "retours du terrain, signatures de défaillance.",
     "parameters": {"type": "object", "properties": {
         "question": {"type": "string"},
         "equipement": {"type": "string", "description": "Facultatif"}},
         "required": ["question"]}},
]
NOMS = {o["name"] for o in OUTILS}


def _heure(secondes):
    return time.strftime("%d/%m/%Y %H:%M", time.localtime(secondes)) if secondes else None


ARTICLES = {"le", "la", "les", "l", "de", "du", "des", "d", "a", "au", "aux", "et", "un", "une"}


def _mots(texte):
    """Mots significatifs, sans accents ni articles : « L’élévateur » → [« elevateur »]."""
    texte = unicodedata.normalize("NFD", str(texte).lower().replace("’", "'"))
    texte = "".join(c for c in texte if unicodedata.category(c) != "Mn")
    return [m for m in re.findall(r"[a-z0-9]+", texte) if m not in ARTICLES]


def _sans_personne(evenements):
    """Les événements d'une alerte, sans qui a fait quoi."""
    return [{"type": e.get("type"), "quand": _heure(e.get("secondes") or e.get("t"))}
            for e in (evenements or [])]


class Outils:
    """Exécute un outil contre les données du serveur. `contexte` fournit :
    site, registre, archive (boîte noire), interventions(), corpus()."""

    def __init__(self, site, registre, archive, interventions, corpus, rechercher):
        self.site = site
        self.registre = registre
        self.archive = archive
        self.interventions = interventions
        self.corpus = corpus
        self.rechercher = rechercher

    def executer(self, nom, arguments):
        if nom not in NOMS:
            return {"erreur": f"Outil inconnu : {nom}."}
        try:
            return getattr(self, nom)(**(arguments or {}))
        except TypeError as souci:
            return {"erreur": f"Arguments refusés : {souci}."}
        except KeyError as souci:
            return {"erreur": f"Introuvable : {souci}."}

    def _equipement(self, equipement):
        """Identifiant d'équipement, depuis son code ou son nom écrit librement.

        Le modèle écrit souvent sans accents ou avec une apostrophe typographique :
        « chaudiere d’ebullition » doit trouver Z2-CHE-01. Plusieurs candidats ou
        aucun : on refuse en les nommant, pour que le modèle demande précision
        au lieu de répondre sur un autre équipement.
        """
        brut = str(equipement or "").strip()
        if brut.upper() in self.site.equipements:
            return brut.upper()
        cherche = set(_mots(brut))
        if not cherche:
            raise KeyError(f"équipement non précisé. {self._catalogue()}")
        notes = []
        for e in self.site.liste():
            mots = set(_mots(self.site.nom_equipement(e))) | {e.lower()}
            commun = len(cherche & mots)
            if commun:
                notes.append((commun / len(cherche), commun, e))
        if not notes:
            raise KeyError(f"aucun équipement nommé « {brut} ». {self._catalogue()}")
        notes.sort(reverse=True)
        meilleurs = [e for score, commun, e in notes if (score, commun) == notes[0][:2]]
        if len(meilleurs) > 1:
            raise KeyError("plusieurs équipements correspondent à « " + brut + " » : "
                           + ", ".join(f"{e} ({self.site.nom_equipement(e)})" for e in meilleurs)
                           + ". Demande lequel à l'utilisateur.")
        return meilleurs[0]

    def _catalogue(self):
        return "Équipements du site : " + ", ".join(
            f"{e} ({self.site.nom_equipement(e)})" for e in self.site.liste()) + "."

    # ---------- outils ----------
    def etat_du_site(self):
        alertes = [a for a in self.registre.liste_alertes() if a.get("etat") != "cloturee"]
        return {
            "site": self.site.nom,
            # seulement les équipements hors du normal : la liste complète pesait
            # 500 tokens, soit huit secondes de lecture pour le LLM du poste
            "equipements_hors_normal": {e: {"nom": self.site.nom_equipement(e), "niveau": n}
                                        for e in self.site.liste()
                                        if (n := self.registre.niveaux.get(e, "normal")) != "normal"},
            "equipements_au_niveau_normal": sum(self.registre.niveaux.get(e, "normal") == "normal"
                                                for e in self.site.liste()),
            "alertes_en_cours": [{"id": a["id"], "equipement": a["equipement"],
                                  "nom": self.site.nom_equipement(a["equipement"])
                                  if a["equipement"] in self.site.equipements else a["equipement"],
                                  "niveau": a.get("niveau"), "etat": a.get("etat"),
                                  "depuis": _heure(a.get("debut")), "raison": a.get("raison")}
                                 for a in alertes[:NOMBRE_MAX]],
            "sources": [{"titre": "État du site", "extrait": f"{len(alertes)} alerte(s) en cours",
                         "lien": "#tableau"}]}

    def fiche_equipement(self, equipement):
        e = self._equipement(equipement)
        basse, haute = self.site.plage(e)
        inspection, urgence = self.site.seuils_fixes(e)
        points = self.registre.series.get(e) or []
        dernier = points[-1] if points else {}
        return {"equipement": e, "nom": self.site.nom_equipement(e), "zone": self.site.zone(e),
                "famille": self.site.famille(e), "plage_normale_c": [basse, haute],
                "seuil_inspection_c": inspection, "seuil_urgence_c": urgence,
                "criticite": self.site.criticite(e),
                "niveau": self.registre.niveaux.get(e, "normal"),
                "derniere_mesure_c": dernier.get("t_max"),
                "temperature_attendue_c": dernier.get("t_attendue"),
                "mesuree_le": _heure(dernier.get("secondes")),
                "sources": [{"titre": f"Fiche {e}", "extrait": f"{self.site.nom_equipement(e)}, "
                             f"plage {basse}–{haute} °C, seuils {inspection} / {urgence} °C",
                             "lien": f"#equipement/{e}"}]}

    def mesures_recentes(self, equipement, heures=6):
        e = self._equipement(equipement)
        heures = min(max(int(heures or 6), 1), 24)
        limite = time.time() - heures * 3600
        points = [p for p in (self.registre.series.get(e) or [])
                  if (p.get("secondes") or 0) >= limite and p.get("t_max") is not None]
        if not points:
            return {"equipement": e, "mesures": 0, "remarque": "Aucune mesure sur la période.",
                    "sources": []}
        valeurs = [p["t_max"] for p in points]
        ecarts = [p["t_max"] - p["t_attendue"] for p in points if p.get("t_attendue") is not None]
        duree_min = max((points[-1]["secondes"] - points[0]["secondes"]) / 60, 1)
        pente = (points[-1]["t_max"] - points[0]["t_max"]) / duree_min
        return {"equipement": e, "nom": self.site.nom_equipement(e), "heures": heures,
                "mesures": len(points), "minimum_c": round(min(valeurs), 1),
                "maximum_c": round(max(valeurs), 1), "derniere_c": round(valeurs[-1], 1),
                "ecart_moyen_c": round(sum(ecarts) / len(ecarts), 1) if ecarts else None,
                "dernier_ecart_c": round(ecarts[-1], 1) if ecarts else None,
                "pente_c_par_min": round(pente, 3),
                "sources": [{"titre": f"Mesures {e}, {heures} dernières heures",
                             "extrait": f"min {min(valeurs):.1f} °C, max {max(valeurs):.1f} °C, "
                                        f"dernière {valeurs[-1]:.1f} °C",
                             "lien": f"#equipement/{e}"}]}

    def fiche_alerte(self, alerte):
        fiche = self.registre.alerte(alerte)
        if fiche is None:
            raise KeyError(f"alerte {alerte}")
        champs = ("id", "equipement", "niveau", "etat", "raison", "action", "facteurs",
                  "cause", "cause_probabilite", "causes", "risque", "risque_raison",
                  "t_mesuree", "t_attendue", "justifiee", "compte_rendu", "cause_constatee")
        resultat = {c: fiche.get(c) for c in champs if fiche.get(c) is not None}
        resultat.update(debut=_heure(fiche.get("debut")), fin=_heure(fiche.get("fin")),
                        evenements=_sans_personne(fiche.get("evenements")))
        resultat["sources"] = [{"titre": f"Alerte {fiche['id']}",
                                "extrait": (fiche.get("raison") or "")[:200],
                                "lien": f"#alerte/{fiche['id']}"}]
        return resultat

    def historique(self, equipement=None):
        e = self._equipement(equipement) if equipement else None
        alertes = [a for a in self.registre.liste_alertes()
                   if a.get("etat") == "cloturee" and (e is None or a.get("equipement") == e)]
        bons = [b for b in self.interventions() if e is None or b.get("equipement") == e]
        sources = ([{"titre": f"Alerte {a['id']}", "extrait": (a.get("compte_rendu") or
                     a.get("raison") or "")[:200], "lien": f"#alerte/{a['id']}"}
                    for a in alertes[:8]]
                   + [{"titre": f"Bon {b['id']}", "extrait": (b.get("travaux") or
                       b.get("consigne") or "")[:200], "lien": "#interventions"}
                      for b in bons[:8]])
        return {"equipement": e,
                "alertes_cloturees": [{"id": a["id"], "equipement": a["equipement"],
                                       "debut": _heure(a.get("debut")), "niveau": a.get("niveau"),
                                       "justifiee": a.get("justifiee"),
                                       "cause_constatee": a.get("cause_constatee"),
                                       "compte_rendu": a.get("compte_rendu")}
                                      for a in alertes[:NOMBRE_MAX]],
                "bons": [{"id": b["id"], "equipement": b["equipement"], "statut": b.get("statut"),
                          "consigne": b.get("consigne"), "travaux": b.get("travaux"),
                          "pieces": b.get("pieces")} for b in bons[:NOMBRE_MAX]],
                "sources": sources}

    def decisions_de_l_ia(self, equipement=None, nombre=3):
        e = self._equipement(equipement) if equipement else None
        nombre = min(max(int(nombre or 3), 1), 5)
        traces = [self.archive.lire(r["id"]) for r in self.archive.liste(nombre, e)]
        return {"decisions": [{"id": t["id"], "equipement": t["equipement"], "nom": t.get("nom"),
                               "quand": _heure(t.get("secondes")),
                               "changement": f"{t.get('niveau_precedent')} → {t.get('niveau')}",
                               "recit": t.get("recit"), "intacte": t.get("integre")}
                              for t in traces if t],
                "sources": [{"titre": f"Décision de l'IA, {t.get('nom')}",
                             "extrait": t.get("resume"), "lien": f"#decisions/{t['id']}"}
                            for t in traces if t]}

    def rechercher_documents(self, question, equipement=None):
        e = self._equipement(equipement) if equipement else None
        trouves = self.rechercher(question, self.corpus(), e)
        return {"documents": [{"titre": d["titre"], "texte": d["texte"][:600]} for d in trouves],
                "sources": [{"titre": d["titre"], "extrait": d["texte"][:200],
                             "lien": f"#equipement/{d['equipement']}" if d.get("equipement")
                             else "#assistant"} for d in trouves]}
