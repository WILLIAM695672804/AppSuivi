#!/usr/bin/env bash
# Lance le jumeau numérique : les trois services de SASI, puis Blender avec la
# maquette et l'extension. À la fermeture de Blender, les services s'arrêtent.
#
#   jumeau_blender/lancer_jumeau.sh              maquette de travail, SASI en direct
#   jumeau_blender/lancer_jumeau.sh --sans-sasi  maquette seule (bouton « Prévisualiser »)
#   jumeau_blender/lancer_jumeau.sh --vitrine    version réaliste (plus lente à l'écran)
#
# Journaux des services : jumeau_blender/journaux/

set -euo pipefail
RACINE="$(cd "$(dirname "$0")/.." && pwd)"
cd "$RACINE"
BLENDER="${BLENDER:-$HOME/Téléchargements/blender-5.3.0-linux-x64/blender}"
MAQUETTE="jumeau_blender/usine_SIM01.blend"
AVEC_SASI=1
for argument in "$@"; do
    case "$argument" in
        --sans-sasi) AVEC_SASI=0 ;;
        --vitrine) MAQUETTE="jumeau_blender/usine_SIM01_vitrine.blend" ;;
        *) echo "Option inconnue : $argument" >&2; exit 2 ;;
    esac
done

[ -x "$BLENDER" ] || { echo "Blender introuvable : $BLENDER (variable BLENDER)" >&2; exit 1; }
[ -f "$MAQUETTE" ] || { echo "Maquette absente : $MAQUETTE" >&2; exit 1; }

PIDS=()
arreter() {
    for pid in "${PIDS[@]:-}"; do
        [ -n "$pid" ] && kill "$pid" 2>/dev/null || true
    done
}
trap arreter EXIT INT TERM

if [ "$AVEC_SASI" = 1 ]; then
    if ! (exec 3<>/dev/tcp/localhost/1883) 2>/dev/null; then
        echo "Le serveur MQTT ne répond pas sur localhost:1883." >&2
        echo "Démarrez-le : sudo systemctl start mosquitto" >&2
        exit 1
    fi
    mkdir -p jumeau_blender/journaux
    export SASI_SITE="${SASI_SITE:-brasserie}"
    for service in connecteur.main ia.service alertes.service; do
        ./venv/bin/python -u -m "$service" > "jumeau_blender/journaux/${service%%.*}.log" 2>&1 &
        PIDS+=("$!")
        echo "SASI : $service démarré (journal : jumeau_blender/journaux/${service%%.*}.log)"
    done
    sleep 3
    for pid in "${PIDS[@]}"; do
        kill -0 "$pid" 2>/dev/null || {
            echo "Un service s'est arrêté au démarrage : voir jumeau_blender/journaux/" >&2
            exit 1
        }
    done
fi

echo "Blender : vue 3D, touche N, onglet SASI."
"$BLENDER" "$MAQUETTE" -P jumeau_blender/extension_sasi.py
