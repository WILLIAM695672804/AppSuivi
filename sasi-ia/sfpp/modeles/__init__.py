"""Intelligence artificielle (niveau 4) : architecture hybride du document SFPP.

    Module A  autoencodeur en ligne      score d'anomalie A(t)
    Module B  Adaptive Random Forest     classe de risque C0–C3, C(t)
    Module C  LSTM                       prévision temporelle, dérive T(t)

Références de comparaison : Isolation Forest, XGBoost, Hoeffding Adaptive Tree.
"""
