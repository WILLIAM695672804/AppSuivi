"""Enregistrement SFPP dans TimescaleDB : grandeurs, prédictions de risque, étiquettes."""

from datetime import datetime, timezone


def _instant(secondes):
    return datetime.fromtimestamp(float(secondes), tz=timezone.utc)


class DepotSFPP:
    def __init__(self, adresse):
        import psycopg
        self.connexion = psycopg.connect(adresse, autocommit=True)

    def enregistrer_grandeurs(self, message):
        instant = _instant(message["horodatage"])
        with self.connexion.cursor() as curseur:
            curseur.executemany(
                "INSERT INTO mesure_grandeur (horodatage, equipement, grandeur, valeur, source,"
                " id_message) VALUES (%s, %s, %s, %s, %s, %s)",
                [(instant, message["equipement"], g, v, message.get("source", "capteur"),
                  message.get("id_message")) for g, v in message["valeurs"].items()])

    def enregistrer_prediction_risque(self, p):
        with self.connexion.cursor() as curseur:
            curseur.execute(
                "INSERT INTO prediction_risque (horodatage, equipement, score_anomalie, classe,"
                " proba_classe, derive, risque, p5, p15, p30, incertitude, scenario, confiance,"
                " action, version_modele) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,"
                " %s, %s, %s, %s)",
                (_instant(p["horodatage"]), p["equipement"], p["score_anomalie"], p["classe"],
                 p["proba_classe"], p["derive"], p["risque"], p["p5"], p["p15"], p["p30"],
                 p["incertitude"], p["scenario"], p["confiance"], p["action"], p.get("version")))

    def enregistrer_etiquette(self, e):
        with self.connexion.cursor() as curseur:
            curseur.execute(
                "INSERT INTO etiquette (equipement, debut, fin, classe, scenario, origine, alerte,"
                " par, commentaire) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (e["equipement"], _instant(e["debut"]), _instant(e["fin"]), e["classe"],
                 e.get("scenario"), e.get("origine", "operateur"), e.get("alerte"), e.get("par"),
                 e.get("commentaire")))
