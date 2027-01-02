#!/usr/bin/env bash
# Envoie au serveur les modèles entraînés sur le poste : ils ne passent pas par
# Git (poids SFPP exclus, entraînement interdit sur le serveur partagé).
#
#     ./outils/envoyer_modeles.bash                  vers root@152.53.116.238
#     ./outils/envoyer_modeles.bash root@autre-hote
#
# À exécuter sur le poste, depuis le dossier sasi-ia. Le mot de passe SSH est
# demandé une fois. L'archive est déposée dans ~/sasi-modeles.tgz du serveur ;
# outils/mettre_en_ligne.sh l'installe ensuite dans le volume des modèles.
set -euo pipefail
cd "$(dirname "$0")/.."

SERVEUR="${1:-root@152.53.116.238}"
SITE="${SASI_SITE:-brasserie}"
ID=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['site']['id'].lower())" "sites/$SITE.json")

contenu=()
for chemin in "modeles/$ID" "modeles/${ID}_sfpp" "modeles/${ID}_generations.json"; do
    [ -e "$chemin" ] && contenu+=("${chemin#modeles/}")
done
[ -f "modeles/$ID/modeles.json" ] || { echo "✗ modeles/$ID/modeles.json absent : rien à envoyer" >&2; exit 1; }

archive=$(mktemp --suffix=.tgz)
trap 'rm -f "$archive"' EXIT
tar czf "$archive" -C modeles "${contenu[@]}"

temperature=$(python3 -c "import json; print(json.load(open('modeles/$ID/modeles.json'))['version'])")
sfpp=$(python3 -c "import json; print(next((v['version'] for v in json.load(open('modeles/${ID}_sfpp/versions.json')) if v.get('en_service')), 'aucune'))" 2>/dev/null || echo "absent")
echo "› Modèles du site $SITE ($ID) : température $temperature, SFPP $sfpp — $(du -h "$archive" | cut -f1)"
echo "› Envoi vers $SERVEUR:~/sasi-modeles.tgz (le mot de passe SSH peut être demandé)"
scp -q "$archive" "$SERVEUR:sasi-modeles.tgz"
echo "  ✓ envoyé. Sur le serveur : cd ~/AppSuivi/sasi-ia && bash outils/mettre_en_ligne.sh"
