#!/usr/bin/env bash
# SASI — démarrage, arrêt et suivi du système sur le poste de développement.
#
#   ./sasi.bash                         démarre la brasserie, avec le jumeau en direct
#   ./sasi.bash demarrer minoterie      démarre un autre site (voir sites/)
#   ./sasi.bash arreter                 arrête tout ce que ce script a démarré
#   ./sasi.bash etat                    services, ports, liaison au serveur de messages
#   ./sasi.bash journaux [service]      suit les journaux (Ctrl+C pour quitter)
#
# Options de « demarrer » :
#   --port N         port de l'interface              (défaut : 8000)
#   --mqtt-port N    port du serveur de messages      (défaut : 1883)
#   --panne S        secondes entre deux pannes simulées (défaut : 300)
#   --sans-jumeau    aucune mesure simulée (caméras réelles, essais)
#   --reseau         interface accessible depuis le réseau local (défaut : ce poste seul)
#   --construire     recompile l'interface même si elle paraît à jour
#   --ouvrir         ouvre l'interface dans le navigateur
#   --suivre         affiche les journaux une fois le système prêt
#
# Variables facultatives : SASI_BASE (adresse PostgreSQL ; sans elle, rien n'est
# conservé à l'arrêt).
#
# Principe : chaque service tourne dans son propre groupe de processus, dont
# l'identifiant est noté dans journaux/pids/. L'arrêt ne vise que ces groupes,
# jamais un processus choisi par son nom : un autre SASI lancé ailleurs sur la
# machine n'est pas touché.

set -Eeuo pipefail

RACINE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$RACINE"

PYTHON="$RACINE/venv/bin/python"
JOURNAUX="$RACINE/journaux"
PIDS="$JOURNAUX/pids"
SERVICES=(mosquitto connecteur ia alertes sfpp api jumeau)

# ---------------------------------------------------------------- affichage
if [[ -t 1 ]]; then
  GRAS=$'\e[1m'; VERT=$'\e[32m'; ROUGE=$'\e[31m'; JAUNE=$'\e[33m'; FIN=$'\e[0m'
else
  GRAS=""; VERT=""; ROUGE=""; JAUNE=""; FIN=""
fi
etape()  { printf '%s›%s %s\n' "$GRAS" "$FIN" "$*"; }
ok()     { printf '  %s✓%s %s\n' "$VERT" "$FIN" "$*"; }
avert()  { printf '  %s!%s %s\n' "$JAUNE" "$FIN" "$*"; }
erreur() { printf '%s✗ %s%s\n' "$ROUGE" "$*" "$FIN" >&2; }
abandon() { erreur "$*"; exit 1; }

# ---------------------------------------------------------------- processus
pid_de() { [[ -f "$PIDS/$1.pid" ]] && head -n1 "$PIDS/$1.pid" || true; }

# Vivant ET toujours le même programme : un identifiant peut être réattribué
# par le système à un tout autre processus après un redémarrage.
en_marche() {
  local pid marque
  pid="$(pid_de "$1")"; [[ -n "$pid" ]] || return 1
  marque="$(sed -n 2p "$PIDS/$1.pid")"
  [[ -r "/proc/$pid/cmdline" ]] || return 1
  tr '\0' ' ' <"/proc/$pid/cmdline" | grep -qF -- "$marque"
}

# lancer <nom> <marque> <commande…> : groupe de processus propre, journal propre.
lancer() {
  local nom="$1" marque="$2"; shift 2
  local journal="$JOURNAUX/$nom.log"
  [[ -f "$journal" ]] && mv -f "$journal" "$journal.precedent"
  setsid "$@" >"$journal" 2>&1 </dev/null &
  printf '%s\n%s\n' "$!" "$marque" >"$PIDS/$nom.pid"
}

arreter_service() {
  local nom="$1" pid
  if ! en_marche "$nom"; then rm -f "$PIDS/$nom.pid"; return 0; fi
  pid="$(pid_de "$nom")"
  kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
  for _ in $(seq 1 50); do
    kill -0 "$pid" 2>/dev/null || break
    sleep 0.2
  done
  if kill -0 "$pid" 2>/dev/null; then
    kill -KILL -- "-$pid" 2>/dev/null || kill -KILL "$pid" 2>/dev/null || true
    avert "$nom ne répondait pas : arrêt forcé"
  fi
  rm -f "$PIDS/$nom.pid"
  ok "$nom arrêté"
}

tout_arreter() {
  local i quelque_chose=0
  for nom in "${SERVICES[@]}"; do en_marche "$nom" && quelque_chose=1; done
  if (( quelque_chose == 0 )); then
    ok "rien à arrêter"
    rm -f "$PIDS"/*.pid 2>/dev/null || true
    return 0
  fi
  # ordre inverse : la source des mesures d'abord, le serveur de messages en dernier
  for (( i=${#SERVICES[@]}-1; i>=0; i-- )); do arreter_service "${SERVICES[i]}"; done
}

port_occupe() { ss -Hltn "sport = :$1" 2>/dev/null | grep -q .; }
qui_ecoute() { ss -Hltnp "sport = :$1" 2>/dev/null | grep -o 'users:(([^)]*' | head -n1 | sed 's/users:((//'; }

attendre_port() {   # attendre_port <port> <secondes> <service>
  for _ in $(seq 1 $(( $2 * 5 ))); do
    port_occupe "$1" && return 0
    en_marche "$3" || return 1
    sleep 0.2
  done
  return 1
}

montrer_echec() {
  erreur "$1 n'a pas démarré. Fin de son journal ($JOURNAUX/$1.log) :"
  tail -n 15 "$JOURNAUX/$1.log" 2>/dev/null | sed 's/^/    /' >&2 || true
}

# ---------------------------------------------------------------- commandes
demarrer() {
  local site="brasserie" port=8000 port_mqtt=1883 panne=300
  local jumeau=1 hote="127.0.0.1" construire=0 ouvrir=0 suivre=0
  while (( $# )); do
    case "$1" in
      --port)        port="${2:?--port attend un numéro}"; shift ;;
      --mqtt-port)   port_mqtt="${2:?--mqtt-port attend un numéro}"; shift ;;
      --panne)       panne="${2:?--panne attend un nombre de secondes}"; shift ;;
      --sans-jumeau) jumeau=0 ;;
      --reseau)      hote="0.0.0.0" ;;
      --construire)  construire=1 ;;
      --ouvrir)      ouvrir=1 ;;
      --suivre)      suivre=1 ;;
      -h|--help)     aide; exit 0 ;;
      -*)            abandon "Option inconnue : $1 (voir ./sasi.bash aide)" ;;
      *)             site="$1" ;;
    esac
    shift
  done

  etape "Contrôles préalables"
  [[ -x "$PYTHON" ]] || abandon "Environnement Python absent. Installation : python3 -m venv venv && ./venv/bin/pip install -r requirements-app.txt"
  [[ -f "sites/$site.json" ]] || abandon "Site inconnu : $site. Disponibles : $(ls sites/*.json | xargs -n1 basename | sed 's/\.json$//' | tr '\n' ' ')"
  "$PYTHON" - "$site" <<'PY' || abandon "Le site ou son modèle n'est pas prêt (voir ci-dessus)."
import sys
from ia.site import Site
from ia.modeles_en_service import dossier
import fastapi, paho.mqtt, lightgbm, uvicorn  # noqa: F401  bibliothèques indispensables
site = Site.charger(sys.argv[1])
if not (dossier(site) / "modeles.json").exists():
    sys.exit(f"  Aucun modèle pour {site.identifiant} : ./venv/bin/python lancer_site.py {sys.argv[1]}")
PY
  ok "site $site, modèle et bibliothèques présents"

  mkdir -p "$PIDS"
  local deja=0
  for nom in "${SERVICES[@]}"; do en_marche "$nom" && deja=1; done
  if (( deja )); then
    etape "Un SASI lancé par ce script tourne déjà : redémarrage propre"
    tout_arreter
  fi

  if port_occupe "$port"; then
    abandon "Le port $port est déjà pris ($(qui_ecoute "$port")). Arrêtez ce programme ou choisissez : ./sasi.bash --port 8002"
  fi

  # Interface compilée : à refaire si absente ou plus ancienne que ses sources.
  if (( construire )) || [[ ! -f frontend/dist/index.html ]] \
     || [[ -n "$(find frontend/src frontend/index.html -newer frontend/dist/index.html -type f -print -quit)" ]]; then
    etape "Compilation de l'interface"
    if ! command -v npm >/dev/null && [[ -s "$HOME/.nvm/nvm.sh" ]]; then
      # shellcheck disable=SC1091
      set +u; source "$HOME/.nvm/nvm.sh"; set -u
    fi
    if command -v npm >/dev/null; then
      [[ -d frontend/node_modules ]] || (cd frontend && npm install --no-audit --no-fund)
      (cd frontend && npm run build >"$JOURNAUX/construction.log" 2>&1) \
        || { tail -n 20 "$JOURNAUX/construction.log" >&2; abandon "La compilation a échoué."; }
      ok "interface compilée"
    else
      avert "npm introuvable : l'ancienne interface sera servie"
    fi
  else
    ok "interface déjà compilée et à jour"
  fi

  export SASI_SITE="$site"
  export SASI_MQTT="127.0.0.1"
  export SASI_MQTT_PORT="$port_mqtt"
  export SASI_BASE="${SASI_BASE:-}"
  # Sans HTTPS, un cookie « sécurisé » n'est pas renvoyé sur le réseau local :
  # la connexion échouerait. En production, le frontal HTTPS le rétablit.
  export SASI_COOKIE_SECURE=0
  # Double authentification suspendue sur le poste : SASI_DOUBLE_AUTH=1 ./sasi.bash la rétablit
  export SASI_DOUBLE_AUTH="${SASI_DOUBLE_AUTH:-0}"
  export PYTHONUNBUFFERED=1
  # IA du site : le jeton du relais est repris de llm/relais.env, s'il existe,
  # pour que le LLM de ce poste puisse répondre au serveur local.
  if [[ -z "${SASI_RELAIS_JETON:-}" && -f "$RACINE/llm/relais.env" ]]; then
    SASI_RELAIS_JETON="$(sed -n 's/^SASI_RELAIS_JETON=//p' "$RACINE/llm/relais.env" | tail -n1)"
    export SASI_RELAIS_JETON
  fi
  # Passerelle du jumeau Blender : jeton repris de jumeau_blender/passerelle.env.
  if [[ -z "${SASI_PASSERELLE_JETON:-}" && -f "$RACINE/jumeau_blender/passerelle.env" ]]; then
    SASI_PASSERELLE_JETON="$(sed -n 's/^SASI_PASSERELLE_JETON=//p' "$RACINE/jumeau_blender/passerelle.env" | tail -n1)"
    export SASI_PASSERELLE_JETON
  fi

  etape "Serveur de messages (port $port_mqtt)"
  if port_occupe "$port_mqtt"; then
    ok "déjà en service ($(qui_ecoute "$port_mqtt" || echo 'service du système')) : réutilisé"
    if (( jumeau )) && pgrep -f "outils/direct.py $site" >/dev/null 2>&1; then
      avert "un autre jumeau publie déjà pour « $site » sur ce serveur : les mesures seraient doublées."
      avert "Arrêtez-le, ou isolez ce lancement : ./sasi.bash --mqtt-port 1885"
    fi
  else
    local mosq; mosq="$(command -v mosquitto || echo /usr/sbin/mosquitto)"
    [[ -x "$mosq" ]] || abandon "Mosquitto absent : sudo apt install mosquitto"
    printf 'listener %s 127.0.0.1\nallow_anonymous true\npersistence false\n' "$port_mqtt" \
      >"$JOURNAUX/mosquitto.conf"
    lancer mosquitto "mosquitto -c" "$mosq" -c "$JOURNAUX/mosquitto.conf"
    attendre_port "$port_mqtt" 10 mosquitto || { montrer_echec mosquitto; tout_arreter; exit 1; }
    ok "démarré pour ce lancement"
  fi

  etape "Services SASI"
  lancer connecteur "-m connecteur.main" "$PYTHON" -m connecteur.main
  lancer ia         "-m ia.service"      "$PYTHON" -m ia.service
  lancer alertes    "-m alertes.service" "$PYTHON" -m alertes.service
  lancer api        "api.serveur:app"    "$PYTHON" -m uvicorn api.serveur:app \
                                         --host "$hote" --port "$port" --log-level warning

  local reponse="" adresse="http://127.0.0.1:$port"
  for _ in $(seq 1 60); do
    reponse="$(curl -s --max-time 2 "$adresse/api/etat" || true)"
    [[ "$reponse" == *'"serveur_de_messages":true'* ]] && break
    en_marche api || break
    sleep 0.5
  done
  local echec=0
  for nom in connecteur ia alertes api; do
    if en_marche "$nom"; then ok "$nom"; else montrer_echec "$nom"; echec=1; fi
  done
  if (( echec )) || [[ "$reponse" != *'"serveur_de_messages":true'* ]]; then
    [[ -n "$reponse" ]] && erreur "Réponse du serveur : $reponse"
    etape "Arrêt de ce qui a démarré"
    tout_arreter
    exit 1
  fi

  # Moteur prédictif multigrandeurs : lancé si un modèle existe pour ce site
  # (./venv/bin/python lancer_sfpp.py --site <site> --en-service). Sur un site
  # simulé « par plage », il produit aussi les grandeurs des capteurs virtuels.
  local identifiant
  identifiant="$("$PYTHON" -c "import json,sys; print(json.load(open('sites/'+sys.argv[1]+'.json'))['site']['id'].lower())" "$site" 2>/dev/null || true)"
  if [[ -n "$identifiant" && -f "modeles/${identifiant}_sfpp/versions.json" ]]; then
    lancer sfpp "-m sfpp.service" "$PYTHON" -m sfpp.service
    for _ in $(seq 1 40); do grep -q "Service SFPP prêt" "$JOURNAUX/sfpp.log" 2>/dev/null && break
      en_marche sfpp || break; sleep 0.5; done
    if grep -q "Service SFPP prêt" "$JOURNAUX/sfpp.log" 2>/dev/null; then ok "moteur prédictif (risque à 5, 15 et 30 min)"
    else montrer_echec sfpp; avert "le système tourne sans le moteur prédictif"; fi
  else
    avert "moteur prédictif absent : aucun modèle pour ce site (lancer_sfpp.py --site $site --en-service)"
  fi

  if (( jumeau )); then
    lancer jumeau "outils/direct.py" "$PYTHON" outils/direct.py "$site" --panne "$panne"
    sleep 2
    if en_marche jumeau; then ok "jumeau en direct : une mesure toutes les 10 s, une panne toutes les $panne s"
    else montrer_echec jumeau; avert "le système tourne, mais sans mesures"; fi
  fi

  echo
  etape "${VERT}SASI est prêt${FIN} — $adresse"
  [[ "$hote" == "0.0.0.0" ]] && echo "  Réseau local : http://$(hostname -I | awk '{print $1}'):$port"
  if [[ -n "$SASI_BASE" ]]; then echo "  Base de données : conservation active"
  else echo "  Sans base de données : alertes et courbes disparaissent à l'arrêt."; fi

  if ! "$PYTHON" -c "from api.comptes import Comptes; import sys; sys.exit(0 if Comptes().existe() else 1)" 2>/dev/null; then
    echo
    avert "Aucun compte. Créez d'abord le super-administrateur (phrase sans écho, puis code du téléphone) :"
    echo "      ./venv/bin/python outils/comptes.py creer <identifiant> --nom \"<Nom>\" --role superadmin"
  fi
  echo "  Arrêt : ./sasi.bash arreter    État : ./sasi.bash etat    Journaux : ./sasi.bash journaux"

  (( ouvrir )) && { xdg-open "$adresse" >/dev/null 2>&1 & }
  if (( suivre )); then echo; journaux; fi
  return 0
}

etat() {
  etape "Services lancés par ce script"
  local nom pid
  for nom in "${SERVICES[@]}"; do
    if en_marche "$nom"; then pid="$(pid_de "$nom")"; ok "$nom (processus $pid)"
    else printf '  - %s : arrêté\n' "$nom"; fi
  done
  if en_marche api; then
    local port
    port="$(tr '\0' ' ' <"/proc/$(pid_de api)/cmdline" | grep -o -- '--port [0-9]*' | awk '{print $2}')"
    etape "Serveur (http://127.0.0.1:$port)"
    echo "  $(curl -s --max-time 3 "http://127.0.0.1:$port/api/etat" || echo 'aucune réponse')"
  fi
}

journaux() {
  local fichiers=()
  if (( $# )); then fichiers=("$JOURNAUX/$1.log")
  else for nom in "${SERVICES[@]}"; do [[ -f "$JOURNAUX/$nom.log" ]] && fichiers+=("$JOURNAUX/$nom.log"); done; fi
  (( ${#fichiers[@]} )) || abandon "Aucun journal dans $JOURNAUX."
  exec tail -n 20 -F "${fichiers[@]}"
}

aide() { sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//'; }

# ---------------------------------------------------------------- aiguillage
commande="${1:-demarrer}"
case "$commande" in
  demarrer|start)   [[ $# -gt 0 ]] && shift; demarrer "$@" ;;
  arreter|stop)     etape "Arrêt de SASI"; tout_arreter ;;
  redemarrer)       shift; tout_arreter; demarrer "$@" ;;
  etat|status)      etat ;;
  journaux|logs)    shift; journaux "$@" ;;
  aide|-h|--help)   aide ;;
  -*)               demarrer "$@" ;;
  *)                if [[ -f "sites/$commande.json" ]]; then demarrer "$@"
                    else abandon "Commande inconnue : $commande (voir ./sasi.bash aide)"; fi ;;
esac
