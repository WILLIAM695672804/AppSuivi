#!/usr/bin/env bash
# Passage du serveur en ligne de la version 1 à la version 2.
#
#     cd ~/AppSuivi && git pull --ff-only && bash sasi-ia/outils/passer_en_v2.sh
#
# À exécuter sur le serveur. Idempotent : on peut le relancer sans dommage.
#  1. sauvegarde la base et les volumes de données (rien n'est effacé) ;
#  2. complète .env des trois secrets de la version 2, SANS toucher aux mots de
#     passe existants (regler.sh --forcer en changerait, et la base, créée avec
#     l'ancien, refuserait alors toute connexion) ;
#  3. arrête le jumeau de démonstration : banc d'essai et présentation exigent
#     un site silencieux ;
#  4. reconstruit, démarre, ajoute les tables de la version 2, contrôle.
# Aucun secret n'est affiché.
set -euo pipefail
cd "$(dirname "$0")/.."
COMPOSITION="docker-compose.production.yml"
composer() { docker compose -f "$COMPOSITION" "$@"; }
rouge() { printf '\033[31m%s\033[0m\n' "$*"; }
vert()  { printf '\033[32m%s\033[0m\n' "$*"; }
titre() { printf '\n\033[1m%s\033[0m\n' "$*"; }

[ -f .env ] || { rouge "Fichier .env absent : ce serveur n'a jamais été mis en service."
                 echo "    Suivez DEPLOIEMENT.md (outils/regler.sh puis outils/deployer.sh)."; exit 1; }
command -v openssl >/dev/null || { rouge "openssl absent : apt install -y openssl"; exit 1; }
set -a; . ./.env; set +a

# ------------------------------------------------------------- 1. sauvegarde
titre "1. Sauvegarde"
DOSSIER="$HOME/sauvegardes/avant-v2-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$DOSSIER"; chmod 700 "$DOSSIER"
if composer ps --status running --services 2>/dev/null | grep -qx base; then
    composer exec -T base pg_dump -U sasi -d sasi | gzip > "$DOSSIER/base.sql.gz"
    vert "  base : $(du -h "$DOSSIER/base.sql.gz" | cut -f1)"
else
    echo "  base arrêtée : pas de copie SQL (les volumes sont copiés ci-dessous)"
fi
for volume in comptes retours modeles journaux preuves; do
    if docker volume inspect "sasi_$volume" >/dev/null 2>&1; then
        docker run --rm -v "sasi_$volume:/v:ro" -v "$DOSSIER:/s" alpine \
            tar czf "/s/$volume.tar.gz" -C /v . 2>/dev/null
        vert "  volume $volume copié"
    fi
done
cp -p .env "$DOSSIER/env"
echo "  Copie complète : $DOSSIER"

# ------------------------------------------------------------- 2. secrets
titre "2. Réglages de la version 2"
for nom in AUDIT_CLE SASI_RELAIS_JETON SASI_PASSERELLE_JETON; do
    if grep -q "^$nom=." .env; then
        echo "  $nom déjà présent, conservé"
    else
        sed -i "/^$nom=/d" .env
        echo "$nom=$(openssl rand -hex 32)" >> .env
        vert "  $nom engendré"
    fi
done
chmod 600 .env
composer config >/dev/null || { rouge "docker compose refuse .env"; exit 1; }

# ------------------------------------------------------------- 3. jumeau
titre "3. Arrêt du jumeau de démonstration"
if composer --profile demonstration ps --services 2>/dev/null | grep -qx jumeau; then
    composer --profile demonstration stop jumeau >/dev/null 2>&1 || true
    composer --profile demonstration rm -f jumeau >/dev/null 2>&1 || true
    vert "  jumeau arrêté (relance éventuelle : sasi --profile demonstration up -d jumeau)"
else
    echo "  jumeau absent"
fi

# ------------------------------------------------------------- 4. mise en route
titre "4. Construction (quelques minutes)"
composer build
composer up -d
essais=0
until composer exec -T base pg_isready -U sasi -d sasi >/dev/null 2>&1; do
    essais=$((essais + 1))
    [ "$essais" -gt 30 ] && { rouge "  La base ne répond pas."; composer logs --tail 30 base; exit 1; }
    sleep 2
done
vert "  base prête"

titre "Tables de la version 2"
# schema.sql ne s'applique seul qu'à la création de la base ; il est écrit
# « IF NOT EXISTS » de bout en bout, donc sans effet sur l'existant.
composer exec -T base psql -q -U sasi -d sasi -v ON_ERROR_STOP=1 < base/schema.sql
composer run --rm --no-deps -T api python outils/initialiser_base.py "${SASI_SITE:-brasserie}"
composer restart api connecteur ia alertes >/dev/null
vert "  schéma à jour, services relancés"

titre "Contrôle"
sleep 15
composer ps --format '  {{.Service}}  {{.Status}}'
code=$(curl -sS --max-time 15 -o /dev/null -w '%{http_code}' "https://$DOMAINE/api/etat" || true)
if [ "$code" = 200 ]; then vert "  https://$DOMAINE répond ($code)"
else rouge "  https://$DOMAINE : code $code"; composer logs --tail 20 api; fi
if composer exec -T api python -c "import api.essais" 2>/dev/null; then
    vert "  version 2 en service"
else
    rouge "  l'API ne contient pas la version 2 : git pull a-t-il réussi ?"
fi
if [ -n "$(composer exec -T api sh -c 'ls comptes/*.json 2>/dev/null' || true)" ]; then
    echo "  Des comptes existent déjà."
else
    titre "Étape suivante : votre compte de super-administrateur"
    echo "  sasi exec api python outils/comptes.py creer william --nom \"William\" --role superadmin"
fi
echo
echo "  Pour relier votre PC (IA du site, passerelle Blender), lancez sur le PC :"
echo "      ./outils/relier_poste.bash"
echo "  Retour arrière : la copie de $DOSSIER (voir DEPLOIEMENT.md, § 6)."
