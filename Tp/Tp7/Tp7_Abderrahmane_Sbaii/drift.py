"""Surveillance de la dérive des relevés reçus par l'API MaintAI.

Pour chaque variable explicative, je compare la moyenne des relevés observés
à celle des données d'entraînement. L'écart est exprimé en écarts-types.
Au-delà de la limite configurée, le script signale une dérive des données.

Exécution locale :
    python -m maintai.drift
    python -m maintai.drift --limit 0.3

Le code de sortie vaut 0 lorsqu'aucune dérive n'est détectée et 1 lorsqu'au
moins une variable dérive. Ce comportement permet son usage dans un script ou
dans une étape CI.
"""
import argparse
import sys
from pathlib import Path

import pandas as pd

from maintai.config import FEATURES, get_settings
from maintai.data import load_data

LIMIT = 0.5
MIN_ROWS = 30


def mean_shift(reference: pd.Series, current: pd.Series) -> float:
    """Calcule l'écart absolu entre les moyennes en écarts-types de référence."""
    ref_mean = float(reference.mean())
    ref_std = float(reference.std())
    if ref_std == 0:
        return 0.0
    cur_mean = float(current.mean())
    return abs(cur_mean - ref_mean) / ref_std


def drift_report(reference: pd.DataFrame, current: pd.DataFrame, limit: float = LIMIT) -> dict:
    """Construit le rapport de dérive pour toutes les variables MaintAI."""
    report = {}
    for feature in FEATURES:
        shift = mean_shift(reference[feature], current[feature])
        report[feature] = {"shift": round(shift, 2), "drift": shift > limit}
    return report


def load_predictions(path: Path) -> pd.DataFrame:
    """Charge le journal JSONL des prédictions dans une table pandas."""
    if not path.exists():
        return pd.DataFrame(columns=FEATURES)
    return pd.read_json(path, lines=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m maintai.drift")
    parser.add_argument(
        "--limit",
        type=float,
        default=LIMIT,
        help="écart toléré, en écarts-types",
    )
    args = parser.parse_args(argv or [])

    settings = get_settings()
    reference = load_data(settings.data_path)
    current = load_predictions(settings.predictions_log)

    if len(current) < MIN_ROWS:
        print(
            f"{len(current)} relevés reçus : "
            f"il en faut au moins {MIN_ROWS} pour juger."
        )
        return 0

    report = drift_report(reference, current, args.limit)
    print(
        f"{len(current)} relevés reçus, "
        f"comparés à {len(reference)} relevés d'entraînement"
    )
    for feature, result in report.items():
        label = "DÉRIVE" if result["drift"] else "ok"
        print(
            f"  {feature:<16} "
            f"écart {result['shift']:>5.2f}   {label}"
        )

    drifting = [feature for feature, result in report.items() if result["drift"]]
    if drifting:
        print(
            f"Dérive sur : {', '.join(drifting)}. "
            "Vérifiez les capteurs, puis réentraînez si besoin."
        )
        return 1

    print("Pas de dérive.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
