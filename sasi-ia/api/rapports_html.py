"""Documents imprimables : rapport d'incident (A-11) et rapport de thermographie (A-07).

Chaque document est une page HTML autonome, sans script ni ressource externe :
elle s'imprime, s'archive et s'envoie telle quelle. Toute saisie (compte rendu,
motif, nom) est échappée : un compte rendu ne doit jamais pouvoir injecter de
code dans la page d'un auditeur.

Le rapport d'incident est figé à la clôture : son empreinte SHA-256 entre au
journal d'audit, ce qui rend toute retouche ultérieure décelable.
"""

import base64
import hashlib
from datetime import datetime, timezone
from html import escape

LIBELLES_EVENEMENT = {
    "creation": "Alerte ouverte", "montee_de_niveau": "Montée de niveau",
    "acquittement": "Prise en charge", "assignation": "Assignation",
    "cloture": "Clôture", "escalade": "Relance", "sommeil": "Mise en sommeil",
    "maintenance": "Mise en maintenance", "permis_feu": "Permis de feu",
    "passe_outre_suspension": "Seuil fixe d'urgence : suspension outrepassée",
}

STYLE = """
body{font-family:Georgia,'Times New Roman',serif;color:#1a1a1a;max-width:820px;margin:24px auto;
padding:0 16px;line-height:1.45}
h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;border-bottom:1px solid #999;padding-bottom:2px;
margin-top:22px}.meta{color:#555;font-size:13px}table{border-collapse:collapse;width:100%;font-size:13px}
td,th{border:1px solid #bbb;padding:4px 6px;text-align:left;vertical-align:top}
th{background:#eee}.provisoire{border:2px dashed #a60;padding:6px;color:#a60}
.empreinte{font-family:monospace;font-size:11px;word-break:break-all;color:#555}
img{max-width:100%;border:1px solid #999}
@media print{body{margin:0}.nepasimprimer{display:none}}
"""


def _date(secondes):
    if secondes is None:
        return "—"
    return datetime.fromtimestamp(secondes, tz=timezone.utc).strftime("%d/%m/%Y %H:%M UTC")


def _t(valeur, unite=" °C"):
    return "—" if valeur is None else f"{valeur:.1f}{unite}".replace(".", ",")


def courbe_svg(points, debut_alerte=None, largeur=760, hauteur=220, seuils=()):
    """Courbe mesurée / attendue en SVG. points : [(secondes, mesurée, attendue)]."""
    if len(points) < 2:
        return "<p>Aucune mesure disponible pour tracer la courbe.</p>"
    t0, t1 = points[0][0], points[-1][0]
    valeurs = [v for _, m, a in points for v in (m, a) if v is not None]
    valeurs += [s for s, _ in seuils if s is not None]
    bas, haut = min(valeurs) - 1, max(valeurs) + 1
    gauche, droite, haut_marge, bas_marge = 48, largeur - 12, 12, hauteur - 28

    def x(t):
        return gauche + (t - t0) / max(t1 - t0, 1) * (droite - gauche)

    def y(v):
        return bas_marge - (v - bas) / max(haut - bas, 1e-6) * (bas_marge - haut_marge)

    def trace(indice, couleur, pointille=""):
        morceaux = [f"{x(p[0]):.1f},{y(p[indice]):.1f}" for p in points if p[indice] is not None]
        if len(morceaux) < 2:
            return ""
        return (f'<polyline fill="none" stroke="{couleur}" stroke-width="1.6" '
                f'{pointille} points="{" ".join(morceaux)}"/>')

    elements = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {largeur} {hauteur}" '
                f'role="img" aria-label="Température mesurée et attendue">',
                f'<rect x="{gauche}" y="{haut_marge}" width="{droite - gauche}" '
                f'height="{bas_marge - haut_marge}" fill="none" stroke="#999"/>']
    for valeur, nom in seuils:
        if valeur is not None and bas <= valeur <= haut:
            elements.append(f'<line x1="{gauche}" x2="{droite}" y1="{y(valeur):.1f}" '
                            f'y2="{y(valeur):.1f}" stroke="#b00" stroke-dasharray="3 3"/>'
                            f'<text x="{droite - 4}" y="{y(valeur) - 3:.1f}" font-size="10" '
                            f'text-anchor="end" fill="#b00">{escape(nom)} {_t(valeur)}</text>')
    if debut_alerte is not None and t0 <= debut_alerte <= t1:
        elements.append(f'<line x1="{x(debut_alerte):.1f}" x2="{x(debut_alerte):.1f}" '
                        f'y1="{haut_marge}" y2="{bas_marge}" stroke="#333"/>'
                        f'<text x="{x(debut_alerte) + 3:.1f}" y="{haut_marge + 11}" '
                        f'font-size="10">alerte</text>')
    elements += [trace(2, "#777", 'stroke-dasharray="5 3"'), trace(1, "#c40")]
    for k in range(5):
        v = bas + (haut - bas) * k / 4
        elements.append(f'<text x="{gauche - 4}" y="{y(v) + 3:.1f}" font-size="10" '
                        f'text-anchor="end">{v:.0f}</text>')
    elements.append(f'<text x="{gauche}" y="{hauteur - 8}" font-size="10">{_date(t0)}</text>'
                    f'<text x="{droite}" y="{hauteur - 8}" font-size="10" '
                    f'text-anchor="end">{_date(t1)}</text></svg>')
    return "".join(elements)


def rapport_incident(alerte, equipement, points=(), image=None, bons=(), provisoire=False,
                     nom_site=""):
    """Rapport d'incident d'une alerte : diagnostic, courbe, image, chronologie, réponse."""
    a = alerte
    lignes = [f"<!doctype html><html lang='fr'><head><meta charset='utf-8'>",
              f"<title>Rapport d'incident {escape(a['id'])}</title><style>{STYLE}</style></head><body>"]
    if provisoire:
        lignes.append("<p class='provisoire'>Document provisoire : l'alerte n'est pas clôturée. "
                      "Le rapport définitif est figé à la clôture.</p>")
    lignes += [
        f"<h1>Rapport d'incident {escape(a['id'])}</h1>",
        f"<p class='meta'>{escape(nom_site)} · {escape(equipement.get('nom', a['equipement']))} "
        f"({escape(a['equipement'])}) · zone {escape(str(equipement.get('zone', '—')))}</p>",
        "<h2>Synthèse</h2><table>",
        f"<tr><th>Niveau atteint</th><td>{escape(str(a.get('niveau', '—')))}</td></tr>",
        f"<tr><th>Ouverture</th><td>{_date(a.get('debut'))}</td></tr>",
        f"<tr><th>Clôture</th><td>{_date(a.get('fin'))}</td></tr>",
        f"<tr><th>Température mesurée</th><td>{_t(a.get('t_mesuree'))}</td></tr>",
        f"<tr><th>Température attendue</th><td>{_t(a.get('t_attendue'))}</td></tr>",
        f"<tr><th>Raison</th><td>{escape(a.get('raison') or '—')}</td></tr>",
        f"<tr><th>Cause probable (IA)</th><td>{escape(a.get('cause') or '—')}"
        + (f" ({round(100 * a['cause_probabilite'])} %)" if a.get("cause_probabilite") else "")
        + "</td></tr>",
        f"<tr><th>Action conseillée</th><td>{escape(a.get('action') or '—')}</td></tr>",
    ]
    if a.get("neta") and a["neta"].get("ecart") is not None:
        lignes.append(f"<tr><th>Critère NETA</th><td>écart de {_t(a['neta']['ecart'])} avec les "
                      f"phases semblables : {escape(str(a['neta'].get('classe')))}</td></tr>")
    if a.get("mesure_fiable") is False:
        lignes.append(f"<tr><th>Fiabilité</th><td>{escape(a.get('fiabilite') or 'peu fiable')}"
                      "</td></tr>")
    lignes.append("</table>")

    lignes.append("<h2>Réponse de l'équipe</h2><table>")
    justifiee = a.get("justifiee")
    lignes += [
        f"<tr><th>Alerte justifiée</th><td>{'—' if justifiee is None else ('oui' if justifiee else 'non : fausse alerte')}</td></tr>",
        f"<tr><th>Compte rendu</th><td>{escape(a.get('compte_rendu') or '—')}</td></tr>",
        f"<tr><th>Cause constatée</th><td>{escape(a.get('cause_constatee') or '—')}</td></tr>",
        "</table>"]

    lignes.append("<h2>Courbe autour de l'incident</h2>")
    lignes.append(courbe_svg(points, a.get("debut"), seuils=(
        (equipement.get("seuil_inspection"), "inspection"),
        (equipement.get("seuil_urgence"), "urgence"))))
    lignes.append("<p class='meta'>Trait plein : mesure. Pointillé : température attendue.</p>")

    lignes.append("<h2>Image thermique</h2>")
    if image:
        donnees = base64.b64encode(image["octets"]).decode("ascii")
        mention = " — IMAGE SIMULÉE (jumeau numérique)" if image.get("simulee") else ""
        lignes.append(f'<img alt="Image thermique de l’équipement" '
                      f'src="data:image/png;base64,{donnees}">'
                      f"<p class='meta'>Capturée le {_date(image.get('secondes'))}"
                      f"{escape(mention)}</p>")
    else:
        lignes.append("<p>Aucune image : la caméra n'en a pas transmis au déclenchement.</p>")

    lignes.append("<h2>Chronologie</h2><table><tr><th>Quand</th><th>Quoi</th><th>Qui</th></tr>")
    for e in a.get("evenements") or []:
        quoi = LIBELLES_EVENEMENT.get(e.get("type"), e.get("type"))
        if e.get("niveau"):
            quoi += f" — {e['niveau']}"
        if e.get("motif"):
            quoi += f" — {e['motif']}"
        qui = "système" if e.get("par") == "systeme" else (e.get("par") or "—")
        lignes.append(f"<tr><td>{_date(e.get('secondes'))}</td><td>{escape(str(quoi))}</td>"
                      f"<td>{escape(str(qui))}</td></tr>")
    lignes.append("</table>")

    if bons:
        lignes.append("<h2>Bons d'intervention</h2><table><tr><th>Bon</th><th>Statut</th>"
                      "<th>Travaux réalisés</th><th>Pièces</th></tr>")
        for b in bons:
            lignes.append(f"<tr><td>{escape(b['id'])}</td><td>{escape(b['statut'])}</td>"
                          f"<td>{escape(b.get('travaux') or '—')}</td>"
                          f"<td>{escape(b.get('pieces') or '—')}</td></tr>")
        lignes.append("</table>")
    lignes.append(f"<p class='meta'>Document produit par SASI le "
                  f"{_date(datetime.now(timezone.utc).timestamp())}.</p></body></html>")
    return "".join(lignes)


def empreinte(document):
    return hashlib.sha256(document.encode("utf-8")).hexdigest()


def rapport_thermographie(rapport):
    """Mise en page du rapport de thermographie calculé par alertes/thermographie.py."""
    debut, fin = rapport["periode_couverte"]
    lignes = [f"<!doctype html><html lang='fr'><head><meta charset='utf-8'>"
              f"<title>Rapport de thermographie</title><style>{STYLE}</style></head><body>",
              "<h1>Rapport de thermographie</h1>",
              f"<p class='meta'>{escape(rapport['site']['nom'])} · mesures du {_date(debut)} "
              f"au {_date(fin)}</p>",
              f"<p class='meta'>{escape(rapport['reference'])}</p>",
              "<h2>Synthèse</h2><table><tr>"]
    for etat, nombre in rapport["synthese"].items():
        lignes.append(f"<th>{escape(etat)}</th>")
    lignes.append("</tr><tr>")
    for nombre in rapport["synthese"].values():
        lignes.append(f"<td>{nombre}</td>")
    lignes.append("</tr></table><h2>Équipements</h2><table><tr><th>Équipement</th><th>Zone</th>"
                  "<th>Plage normale</th><th>T max</th><th>T moyenne</th><th>Hors plage</th>"
                  "<th>Écart NETA max</th><th>Alertes</th><th>Bons</th><th>État</th></tr>")
    for l in rapport["equipements"]:
        neta = ("—" if l["ecart_neta_max"] is None
                else f"{_t(l['ecart_neta_max'])} ({escape(str(l['classe_neta']))})")
        hors = "—" if l["part_hors_plage"] is None else f"{l['part_hors_plage']:.1f} %"
        lignes.append(
            f"<tr><td>{escape(l['nom'])}<br><small>{escape(l['equipement'])}</small></td>"
            f"<td>{l['zone']}</td><td>{_t(l['plage'][0], '')}–{_t(l['plage'][1])}</td>"
            f"<td>{_t(l['t_max'])}</td><td>{_t(l['t_moyenne'])}</td><td>{hors}</td>"
            f"<td>{neta}</td><td>{l['alertes']}</td><td>{l['interventions']}</td>"
            f"<td><strong>{escape(l['etat'])}</strong></td></tr>")
    lignes.append("</table><p class='meta'>« À inspecter » : seuil d'inspection atteint ou "
                  "écart NETA d'au moins 4 °C. « Critique » : seuil d'urgence atteint ou écart "
                  "NETA de plus de 15 °C.</p></body></html>")
    return "".join(lignes)
