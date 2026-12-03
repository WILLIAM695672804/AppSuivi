-- Rôle en lecture seule pour Grafana : il ne voit que les séries et les prédictions.
--   docker compose exec base psql -U sasi -d sasi -v mdp="'…'" -f /config/grafana/lecteur.sql
CREATE ROLE grafana_lecteur LOGIN PASSWORD :mdp;
GRANT CONNECT ON DATABASE sasi TO grafana_lecteur;
GRANT USAGE ON SCHEMA public TO grafana_lecteur;
GRANT SELECT ON mesure_grandeur, prediction_risque, etiquette, capteur, equipement, mesure,
    prediction, alerte TO grafana_lecteur;
