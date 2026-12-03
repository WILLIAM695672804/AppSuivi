"""SFPP — Smart Fire Predictive Platform, bâtie sur SASI.

Alignement sur le document « Architecture technique de SFPP » :

    niveau 0  jumeau numérique         sfpp.jumeau, sfpp.simulink
    niveau 1  instrumentation          sfpp.grandeurs, sites/sfpp_pilote.json
    niveau 2  acquisition              sfpp.acquisition (Modbus, OPC UA, ADAM, vibration)
    niveau 3  prétraitement            sfpp.pretraitement
    niveau 4  intelligence artificielle sfpp.modeles (autoencodeur, forêt adaptative, LSTM)
    niveau 5  évaluation du risque     sfpp.fusion
    niveau 6  hypervision, GMAO        sfpp.gmao, API et interface de SASI, Grafana

SASI apporte le reste : messagerie MQTT, base TimescaleDB, comptes, alertes,
bons d'intervention, journal d'audit.
"""
