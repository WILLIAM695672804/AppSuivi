#!/usr/bin/env bash
# Relie ce PC à SASI en ligne : copie, depuis le .env du serveur, les jetons du
# relais de l'IA et de la passerelle Blender dans llm/relais.env et
# jumeau_blender/passerelle.env. Rien ne s'affiche ; ces fichiers restent hors
# de Git, en droits 600. Les anciens sont gardés en .local.
#
#     ./outils/relier_poste.bash                 serveur par défaut
#     SASI_VPS=root@1.2.3.4 ./outils/relier_poste.bash
#     ./outils/relier_poste.bash --local         revenir au SASI de ce PC
set -euo pipefail
cd "$(dirname "$0")/.."
VPS="${SASI_VPS:-root@152.53.116.238}"
DISTANT="${SASI_VPS_DOSSIER:-AppSuivi/sasi-ia}"
RELAIS=llm/relais.env
PASSERELLE=jumeau_blender/passerelle.env
umask 077

if [ "${1:-}" = "--local" ]; then
    for f in "$RELAIS" "$PASSERELLE"; do
        [ -f "$f.local" ] && mv -f "$f.local" "$f" && echo "  $f : réglages locaux rétablis"
    done
    exit 0
fi

echo "Lecture des jetons sur $VPS (le mot de passe SSH peut être demandé)…"
lignes=$(ssh "$VPS" "cd $DISTANT && grep -E '^(DOMAINE|SASI_RELAIS_JETON|SASI_PASSERELLE_JETON)=' .env")
valeur() { printf '%s\n' "$lignes" | sed -n "s/^$1=//p" | tail -n1; }
DOMAINE=$(valeur DOMAINE); RELAIS_JETON=$(valeur SASI_RELAIS_JETON)
PASSERELLE_JETON=$(valeur SASI_PASSERELLE_JETON)
unset lignes
for v in DOMAINE RELAIS_JETON PASSERELLE_JETON; do
    [ -n "${!v}" ] || { echo "  $v absent du serveur : lancez d'abord outils/passer_en_v2.sh"; exit 1; }
done

for f in "$RELAIS" "$PASSERELLE"; do
    [ -f "$f" ] && [ ! -f "$f.local" ] && cp -p "$f" "$f.local"
done
{
    echo "# Relais de l'IA du site, relié à SASI en ligne ($(date -I))."
    echo "# Réglages locaux d'origine : $RELAIS.local (./outils/relier_poste.bash --local)"
    echo "SASI_SERVEUR=https://$DOMAINE"
    echo "SASI_RELAIS_JETON=$RELAIS_JETON"
} > "$RELAIS"
{
    echo "# Passerelle du jumeau Blender, reliée à SASI en ligne ($(date -I))."
    echo "SASI_SERVEUR=https://$DOMAINE"
    echo "SASI_PASSERELLE_JETON=$PASSERELLE_JETON"
    echo "# Blender publie sur le serveur de messages de ce PC"
    echo "SASI_PASSERELLE_MQTT=localhost"
    echo "SASI_PASSERELLE_PORT=1883"
} > "$PASSERELLE"
chmod 600 "$RELAIS" "$PASSERELLE"
echo "  $RELAIS et $PASSERELLE pointent vers https://$DOMAINE"
echo
echo "  Arrêtez le SASI local (./sasi.bash arreter), puis :"
echo "    IA du site      : ./llm/lancer_llm.bash arreter && ./llm/lancer_llm.bash"
echo "    Présentation    : ./jumeau_blender/presenter.bash"
