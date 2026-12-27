#!/usr/bin/env bash
# Présentation en visioconférence : le jumeau Blender de ce poste, analysé par SASI en ligne.
#
#   jumeau_blender/presenter.bash            démarre la passerelle et ouvre Blender
#   jumeau_blender/presenter.bash arreter    arrête ce que ce script a démarré
#   jumeau_blender/presenter.bash etat       passerelle, serveur de messages local
#
# Avant la première présentation :
#   1. sur le serveur, Administration › Essais et présentation : « Présentation avec Blender » ;
#   2. ici, renseigner jumeau_blender/passerelle.env (créé au premier lancement) :
#      l'adresse du serveur et le jeton SASI_PASSERELLE_JETON, identique à celui du serveur.
#
# Dans Blender : touche N, onglet SASI, choisir un scénario, « Lancer le scénario ».
# Partagez la fenêtre de Blender et celle de l'application dans la visioconférence.
set -euo pipefail
cd "$(dirname "$0")/.."

REGLAGES="jumeau_blender/passerelle.env"
JOURNAUX="jumeau_blender/journaux"
PIDS="$JOURNAUX/pids"
BLENDER="${BLENDER:-$HOME/Téléchargements/blender-5.3.0-linux-x64/blender}"
MAQUETTE="${MAQUETTE:-jumeau_blender/usine_SIM01.blend}"
mkdir -p "$PIDS"

if [ ! -f "$REGLAGES" ]; then
    umask 077
    cat > "$REGLAGES" <<'MODELE'
# Réglages de la passerelle du jumeau (hors de Git, lisible par vous seul).
# Adresse de SASI en ligne :
SASI_SERVEUR=https://smartpredict.the7ing.site
# Jeton : identique à SASI_PASSERELLE_JETON du serveur (outils/regler.sh l'affiche).
SASI_PASSERELLE_JETON=
# Serveur de messages local, celui où Blender publie :
SASI_PASSERELLE_MQTT=localhost
SASI_PASSERELLE_PORT=1883
MODELE
    echo "Réglages créés : $REGLAGES. Renseignez le jeton, puis relancez." >&2
    exit 1
fi
set -a; . "./$REGLAGES"; set +a
PORT="${SASI_PASSERELLE_PORT:-1883}"

vivant() { [ -f "$PIDS/$1.pid" ] && kill -0 "$(cat "$PIDS/$1.pid")" 2>/dev/null; }

arreter() {
    for nom in passerelle mosquitto_local; do
        if vivant "$nom"; then kill "$(cat "$PIDS/$nom.pid")" && echo "  $nom arrêté"; fi
        rm -f "$PIDS/$nom.pid"
    done
}

etat() {
    for nom in passerelle mosquitto_local; do
        if vivant "$nom"; then echo "  $nom : en marche"; else echo "  $nom : arrêté"; fi
    done
    [ -f "$JOURNAUX/passerelle.log" ] && tail -n 3 "$JOURNAUX/passerelle.log" | sed 's/^/    /'
}

case "${1:-demarrer}" in
    arreter) arreter; exit 0 ;;
    etat) etat; exit 0 ;;
    demarrer) ;;
    *) echo "Usage : $0 [demarrer|arreter|etat]" >&2; exit 2 ;;
esac

[ -n "${SASI_PASSERELLE_JETON:-}" ] || { echo "Jeton absent de $REGLAGES" >&2; exit 1; }
[ -x "$BLENDER" ] || { echo "Blender introuvable : $BLENDER (variable BLENDER)" >&2; exit 1; }
[ -x ./venv/bin/python ] || { echo "Environnement Python absent : ./venv" >&2; exit 1; }

# Serveur de messages local : celui du système s'il répond, sinon un à nous.
if ! (exec 3<>"/dev/tcp/${SASI_PASSERELLE_MQTT:-localhost}/$PORT") 2>/dev/null; then
    command -v mosquitto >/dev/null || { echo "mosquitto absent : sudo apt install mosquitto" >&2; exit 1; }
    mosquitto -p "$PORT" > "$JOURNAUX/mosquitto_local.log" 2>&1 &
    echo $! > "$PIDS/mosquitto_local.pid"
    sleep 1
    echo "  serveur de messages local démarré sur le port $PORT"
fi
# Un SASI local qui écoute le même serveur de messages répondrait à la place du
# serveur en ligne : la maquette recevrait deux avis contradictoires.
if [ "$PORT" = "1883" ] && [ -f journaux/pids/ia.pid ] && kill -0 "$(cat journaux/pids/ia.pid)" 2>/dev/null; then
    echo "SASI tourne aussi sur ce poste, sur le même serveur de messages : arrêtez-le" \
         "(./sasi.bash arreter) ou réglez SASI_PASSERELLE_PORT sur un autre port." >&2
    exit 1
fi

if ! vivant passerelle; then
    nohup ./venv/bin/python -u outils/passerelle_jumeau.py > "$JOURNAUX/passerelle.log" 2>&1 &
    echo $! > "$PIDS/passerelle.pid"
fi
for _ in $(seq 1 30); do
    grep -q "Passerelle prête" "$JOURNAUX/passerelle.log" 2>/dev/null && break
    vivant passerelle || { cat "$JOURNAUX/passerelle.log" >&2; exit 1; }
    sleep 1
done
grep -m1 "Passerelle prête" "$JOURNAUX/passerelle.log" | sed 's/^/  ✓ /' || \
    echo "  passerelle démarrée, serveur encore injoignable : voir $JOURNAUX/passerelle.log"
grep "Attention" "$JOURNAUX/passerelle.log" | sed 's/^/  /' || true

echo "  ouverture de Blender ($MAQUETTE)"
SASI_MQTT="${SASI_PASSERELLE_MQTT:-localhost}" SASI_MQTT_PORT="$PORT" SASI_SITE="${SASI_SITE:-brasserie}" \
    nohup setsid -f "$BLENDER" "$MAQUETTE" -P jumeau_blender/extension_sasi.py \
    > "$JOURNAUX/blender.log" 2>&1
echo "  Dans Blender : N › onglet SASI › scénario › « Lancer le scénario »."
echo "  Fin de la présentation : $0 arreter"
