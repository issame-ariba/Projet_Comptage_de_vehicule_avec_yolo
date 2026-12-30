"""TP10 : expliquer le modèle MaintAI (régression logistique sur variables standardisées).

Auteur : Abderrahmane Sbaii (5IIR G1) · 30/12/2026

Pour un modèle linéaire, la valeur SHAP d'une variable sur l'échelle du logit vaut
coefficient x (valeur standardisée) : le relevé moyen de l'entraînement sert de référence.
(Exact au sens « interventionnel » : les variables sont traitées une à une.)

Usage : python explain.py --data data/sensors.csv --model models/model.joblib
"""
import argparse
import math

import joblib
import pandas as pd
from sklearn.inspection import permutation_importance

from evaluation import FEATURES, SEED, charger_test


def _etapes(model):
    """Le StandardScaler puis la régression logistique du pipeline."""
    return model.steps[0][1], model.steps[-1][1]


def importance_globale(model) -> dict:
    """Coefficient de chaque variable standardisée, du plus fort au plus faible."""
    _, clf = _etapes(model)
    coefs = dict(zip(FEATURES, (float(c) for c in clf.coef_[0])))
    return dict(sorted(coefs.items(), key=lambda kv: abs(kv[1]), reverse=True))


def importance_permutation(model, x, y, n_repeats: int = 10) -> dict:
    """Baisse de l'average precision quand on mélange une variable."""
    r = permutation_importance(
        model, x, y, scoring="average_precision", n_repeats=n_repeats, random_state=SEED
    )
    scores = dict(zip(FEATURES, (float(v) for v in r.importances_mean)))
    return dict(sorted(scores.items(), key=lambda kv: kv[1], reverse=True))


def contributions(model, releve: dict) -> dict:
    """Valeurs SHAP d'un relevé : base + somme des contributions = logit."""
    scaler, clf = _etapes(model)
    z = scaler.transform(pd.DataFrame([releve])[FEATURES])[0]
    parts = {f: float(c * v) for f, c, v in zip(FEATURES, clf.coef_[0], z)}
    base = float(clf.intercept_[0])
    logit = base + sum(parts.values())
    return {
        "base": base,
        "contributions": dict(sorted(parts.items(), key=lambda kv: abs(kv[1]), reverse=True)),
        "logit": logit,
        "probabilite": 1 / (1 + math.exp(-logit)),
    }


def main(argv: list[str] | None = None) -> dict:
    p = argparse.ArgumentParser(description="Explications du modèle MaintAI")
    p.add_argument("--data", default="data/sensors.csv")
    p.add_argument("--model", default="models/model.joblib")
    p.add_argument("--temperature", type=float, default=72.5)
    p.add_argument("--vibration", type=float, default=6.1)
    p.add_argument("--charge", type=float, default=85.0)
    p.add_argument("--heures", type=float, default=15000)
    a = p.parse_args(argv)

    model = joblib.load(a.model)
    x_test, y_test = charger_test(a.data)
    globale = importance_globale(model)
    permutation = importance_permutation(model, x_test, y_test)
    releve = dict(zip(FEATURES, [a.temperature, a.vibration, a.charge, a.heures]))
    locale = contributions(model, releve)

    print("Coefficients (effet d'un écart-type sur le logit) :")
    for f, v in globale.items():
        print(f"  {f:16s} {v:+.3f}")
    print("Importance par permutation (baisse de l'average precision) :")
    for f, v in permutation.items():
        print(f"  {f:16s} {v:.3f}")
    print(f"Relevé : {releve}")
    print(f"  base             {locale['base']:+.3f}")
    for f, v in locale["contributions"].items():
        print(f"  {f:16s} {v:+.3f}")
    print(f"  logit = {locale['logit']:+.3f} -> probabilité {locale['probabilite']:.4f}")
    direct = model.predict_proba(pd.DataFrame([releve])[FEATURES])[0, 1]
    print(f"  predict_proba du modèle : {direct:.4f}")
    return {"globale": globale, "permutation": permutation, "locale": locale}


if __name__ == "__main__":
    main()
