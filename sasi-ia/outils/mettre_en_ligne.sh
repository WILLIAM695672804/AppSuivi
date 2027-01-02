#!/usr/bin/env bash
# Mise à jour du serveur en ligne : code, modèles, moteur prédictif.
#
#     bash outils/mettre_en_ligne.sh                 double authentification suspendue
#     DOUBLE_AUTH=1 bash outils/mettre_en_ligne.sh   double authentification rétablie
#     SANS_SFPP=1 bash outils/mettre_en_ligne.sh     sans le moteur prédictif
#
# À exécuter sur le serveur, depuis le dossier sasi-ia du dépôt, dans tmux.
# Idempotent : les données (base, comptes, preuves) ne sont jamais touchées.
# Les modèles viennent du poste (outils/envoyer_modeles.bash) : s'il existe
# ~/sasi-modeles.tgz, le volume des modèles est sauvegardé puis mis à jour.
set -euo pipefail
# Corps entre accolades : bash le lit en entier avant de l'exécuter, si bien que
# le « git pull » ci-dessous peut modifier ce fichier sans dérégler la suite.
{
cd "$(dirname "$0")/.."

COMPOSITION="docker-compose.production.yml"
composer() { docker compose -f "$COMPOSITION" "$@"; }
vert()  { printf '\033[32m%s\033[0m\n' "$*"; }
rouge() { printf '\033[31m%s\033[0m\n' "$*"; }
titre() { printf '\n\033[1m› %s\033[0m\n' "$*"; }

[ -f .env ] || { rouge ".env absent : ce script met à jour un serveur déjà installé (outils/deployer.sh)."; exit 1; }
modeles_installes=0

titre "Code"
git -C .. pull --ff-only
vert "  $(git -C .. log -1 --format='%h %s')"

titre "Double authentification"
valeur="${DOUBLE_AUTH:-0}"
if grep -q '^SASI_DOUBLE_AUTH=' .env; then
    sed -i "s/^SASI_DOUBLE_AUTH=.*/SASI_DOUBLE_AUTH=$valeur/" .env
else
    printf '\n# Double authentification (1) ou suspendue (0)\nSASI_DOUBLE_AUTH=%s\n' "$valeur" >> .env
fi
[ "$valeur" = "0" ] && rouge "  SUSPENDUE (phase d'essai) — à rétablir : DOUBLE_AUTH=1 bash outils/mettre_en_ligne.sh" \
                    || vert "  active"

titre "Modèles"
ARCHIVE="$HOME/sasi-modeles.tgz"
if [ -f "$ARCHIVE" ]; then
    docker volume inspect sasi_modeles >/dev/null 2>&1 || docker volume create sasi_modeles >/dev/null
    sauvegarde="sasi-modeles-avant-$(date +%Y%m%d-%H%M%S).tgz"
    # Conteneur jetable monté sur le volume : sauvegarde, remplacement, propriétaire
    # des services (uid 10001). Les fichiers absents de l'archive sont conservés.
    docker run --rm -v sasi_modeles:/m -v "$HOME":/h --entrypoint sh eclipse-mosquitto:2 -c "
        tar czf /h/$sauvegarde -C /m . &&
        tar xzf /h/sasi-modeles.tgz -C /m &&
        chown -R 10001:10001 /m"
    mv "$ARCHIVE" "$ARCHIVE.installe"
    modeles_installes=1
    vert "  installés ; ancien contenu sauvegardé dans ~/$sauvegarde"
else
    echo "  aucune archive ~/sasi-modeles.tgz : modèles en place conservés"
fi

titre "Construction et redémarrage"
set -a; . ./.env; set +a
composer up -d --build
essais=0
until composer exec -T base pg_isready -U sasi -d sasi >/dev/null 2>&1; do
    essais=$((essais + 1)); [ "$essais" -gt 60 ] && { rouge "  la base ne répond pas"; exit 1; }; sleep 2
done
# Le modèle ne se charge qu'au démarrage : l'IA relit celui qui vient d'arriver.
[ "$modeles_installes" = 1 ] && composer restart ia >/dev/null && vert "  IA redémarrée sur les nouveaux modèles"
# Référentiel rejouable : ajoute les capteurs multigrandeurs du site.
composer run --rm --no-deps -T api python outils/initialiser_base.py "${SASI_SITE:-brasserie}"

if [ "${SANS_SFPP:-}" != "1" ]; then
    titre "Moteur prédictif"
    # 900 Mo plafonnés : on ne le démarre pas si le serveur partagé n'a plus la marge.
    libre=$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)
    if [ "$libre" -lt 1200 ]; then
        rouge "  $libre Mio disponibles (< 1200) : moteur prédictif non démarré"
    else
        composer --profile sfpp up -d --build sfpp
        [ "$modeles_installes" = 1 ] && composer --profile sfpp restart sfpp >/dev/null
        vert "  démarré ($libre Mio disponibles avant)"
    fi
fi

titre "État"
sleep 10
composer ps --format 'table {{.Service}}\t{{.Status}}'
for service in ia sfpp; do
    composer logs --tail 3 "$service" 2>/dev/null | sed "s/^/  /" || true
done
code=$(curl -sS --max-time 15 -o /dev/null -w '%{http_code}' "https://$DOMAINE/api/etat" || true)
[ "$code" = "200" ] && vert "  https://$DOMAINE répond ($code)" || rouge "  https://$DOMAINE : code $code"
free -h | sed -n 2p | awk '{print "  mémoire disponible : " $7}'
vert "Mise en ligne terminée."
exit 0
}
