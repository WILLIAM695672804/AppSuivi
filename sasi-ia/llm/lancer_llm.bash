#!/usr/bin/env bash
# IA du site sur ce poste : le LLM local (llama.cpp + Qwen3.5-4B) et son relais
# vers le serveur SASI en ligne.
#
#   ./llm/lancer_llm.bash            démarre le LLM puis le relais
#   ./llm/lancer_llm.bash arreter    arrête les deux
#   ./llm/lancer_llm.bash etat       état et derniers journaux
#
# Réglages dans llm/relais.env (jamais dans Git, droits 600) :
#   SASI_SERVEUR=https://smartpredict.the7ing.site
#   SASI_RELAIS_JETON=<le même jeton que dans le .env du serveur>
#
# Le poste ne fait que des connexions sortantes : aucun port à ouvrir.

set -Eeuo pipefail
ICI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RACINE="$(dirname "$ICI")"
MODELE="$ICI/modeles/Qwen3.5-4B-Q4_K_M.gguf"
JOURNAUX="$ICI/journaux"
PORT_LLM="${PORT_LLM:-8090}"
FILS="${FILS:-$(( $(nproc) > 8 ? 8 : $(nproc) ))}"

serveur_llm() {
  find "$ICI/moteur" -type f -name llama-server -perm -u+x 2>/dev/null | head -n1
}

arreter() {
  for nom in relais llm; do
    if [[ -f "$JOURNAUX/$nom.pid" ]] && kill -0 "$(cat "$JOURNAUX/$nom.pid")" 2>/dev/null; then
      kill -TERM -- "-$(cat "$JOURNAUX/$nom.pid")" 2>/dev/null || kill "$(cat "$JOURNAUX/$nom.pid")"
      echo "  ✓ $nom arrêté"
    fi
    rm -f "$JOURNAUX/$nom.pid"
  done
}

case "${1:-demarrer}" in
  arreter) arreter; exit 0 ;;
  etat)
    for nom in llm relais; do
      if [[ -f "$JOURNAUX/$nom.pid" ]] && kill -0 "$(cat "$JOURNAUX/$nom.pid")" 2>/dev/null
      then echo "  ✓ $nom en marche"; else echo "  - $nom arrêté"; fi
      tail -n 3 "$JOURNAUX/$nom.log" 2>/dev/null | sed 's/^/      /' || true
    done
    exit 0 ;;
  demarrer) ;;
  *) echo "Commande inconnue : $1"; exit 1 ;;
esac

[[ -f "$MODELE" ]] || { echo "Modèle absent : $MODELE"; exit 1; }
BINAIRE="$(serveur_llm)"
[[ -n "$BINAIRE" ]] || { echo "llama-server absent sous $ICI/moteur"; exit 1; }
[[ -f "$ICI/relais.env" ]] || { echo "Créez llm/relais.env (voir l'en-tête de ce script)."; exit 1; }
chmod 600 "$ICI/relais.env"
mkdir -p "$JOURNAUX"
arreter >/dev/null

echo "› LLM local : $(basename "$MODELE"), $FILS fils, port $PORT_LLM"
# --jinja : gabarit de discussion du modèle, nécessaire aux appels d'outils.
# Écoute sur 127.0.0.1 seulement : le LLM n'est pas joignable depuis le réseau.
LD_LIBRARY_PATH="$(dirname "$BINAIRE"):${LD_LIBRARY_PATH:-}" setsid "$BINAIRE" \
  -m "$MODELE" --host 127.0.0.1 --port "$PORT_LLM" --jinja -c 8192 -t "$FILS" \
  >"$JOURNAUX/llm.log" 2>&1 </dev/null &
echo $! >"$JOURNAUX/llm.pid"
for _ in $(seq 1 120); do
  curl -sf "http://127.0.0.1:$PORT_LLM/health" >/dev/null && break
  kill -0 "$(cat "$JOURNAUX/llm.pid")" 2>/dev/null || { tail -n 20 "$JOURNAUX/llm.log"; exit 1; }
  sleep 1
done
curl -sf "http://127.0.0.1:$PORT_LLM/health" >/dev/null || { echo "LLM non prêt"; exit 1; }
echo "  ✓ LLM prêt"

echo "› Relais vers le serveur"
# une adresse donnée à la commande (SASI_SERVEUR=… ./llm/lancer_llm.bash) l'emporte
SERVEUR_IMPOSE="${SASI_SERVEUR:-}"
set -a; source "$ICI/relais.env"; set +a
[[ -n "$SERVEUR_IMPOSE" ]] && export SASI_SERVEUR="$SERVEUR_IMPOSE"
LLM_URL="http://127.0.0.1:$PORT_LLM" PYTHONUNBUFFERED=1 setsid "$RACINE/venv/bin/python" \
  "$RACINE/outils/relais_llm.py" >"$JOURNAUX/relais.log" 2>&1 </dev/null &
echo $! >"$JOURNAUX/relais.pid"
sleep 3
if kill -0 "$(cat "$JOURNAUX/relais.pid")" 2>/dev/null; then
  echo "  ✓ $(grep -m1 "Relais prêt" "$JOURNAUX/relais.log" || echo "relais démarré")"
  echo "    préchauffage du LLM en cours (20 s environ) : la première réponse n'attendra pas"
else
  tail -n 10 "$JOURNAUX/relais.log"; exit 1
fi
echo "Arrêt : ./llm/lancer_llm.bash arreter    État : ./llm/lancer_llm.bash etat"
