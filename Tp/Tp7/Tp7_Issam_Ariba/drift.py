
"""Dérive des données : les relevés reçus par l'API ressemblent-ils encore aux données d'entraînement ?

Pour chaque variable, on compare la moyenne des relevés reçus à celle de l'entraînement,
en nombre d'écarts-types de l'entraînement. Au-delà de la limite, on signale une dérive.

Usage : python -m maintai.drift
       python -m maintai.drift --limit 0.3

Code de sortie :
    0 si tout va bien
    1 si une variable présente une dérive
"""
import argparse
import sys
from pathlib import Path

import pandas as pd

from maintai.config import FEATURES, get_settings
from maintai.data import load_data

# Seuil de détection de dérive : 0.5 écart-type
LIMIT = 0.5

# Nombre minimal de relevés nécessaires pour effectuer l'analyse
MIN_ROWS = 30


def mean_shift(reference: pd.Series, current: pd.Series) -> float:
    """Calcule l'écart entre les moyennes des données de référence et actuelles.

    Le résultat est exprimé en nombre d'écarts-types de la référence.

    Plus le résultat est élevé, plus les nouvelles données s'éloignent
    de la distribution des données d'entraînement.
    """

    # Calculer l'écart-type des données de référence
    std = reference.std()

    # Éviter une division par zéro si toutes les valeurs de référence
    # sont identiques.
    if std == 0:
        if current.mean() == reference.mean():
            return 0.0
        return float("inf")

    # Calculer la différence absolue entre les deux moyennes,
    # puis la diviser par l'écart-type de référence.
    shift = abs(current.mean() - reference.mean()) / std

    return float(shift)


def drift_report(
    reference: pd.DataFrame,
    current: pd.DataFrame,
    limit: float = LIMIT,
) -> dict:
    """Compare les variables et indique celles qui présentent une dérive."""

    report = {}

    # Parcourir toutes les variables utilisées par le modèle
    for feature in FEATURES:

        # Calculer le déplacement de la moyenne pour cette variable
        shift = mean_shift(reference[feature], current[feature])

        # Comparer le résultat au seuil de détection
        report[feature] = {
            "shift": round(shift, 2),
            "drift": shift > limit,
        }

    return report


def load_predictions(path: Path) -> pd.DataFrame:
    """Charge les relevés enregistrés dans le journal JSONL."""

    # Si le fichier n'existe pas encore, retourner un DataFrame vide
    if not path.exists():
        return pd.DataFrame(columns=FEATURES)

    # Lire les prédictions enregistrées, une ligne JSON par relevé
    return pd.read_json(path, lines=True)


def main(argv: list[str] | None = None) -> int:
    """Point d'entrée du programme de détection de dérive."""

    # Définir les arguments de la ligne de commande
    p = argparse.ArgumentParser(
        prog="python -m maintai.drift"
    )

    p.add_argument(
        "--limit",
        type=float,
        default=LIMIT,
        help="écart toléré, en écarts-types",
    )

    args = p.parse_args(argv or [])

    # Récupérer la configuration du projet
    settings = get_settings()

    # Charger les données de référence utilisées pour l'entraînement
    reference = load_data(settings.data_path)

    # Charger les relevés reçus par l'API
    current = load_predictions(settings.predictions_log)

    # Vérifier qu'il y a suffisamment de relevés pour effectuer l'analyse
    if len(current) < MIN_ROWS:
        print(
            f"{len(current)} relevés reçus : "
            f"il en faut au moins {MIN_ROWS} pour juger."
        )
        return 0

    # Comparer les données actuelles aux données de référence
    report = drift_report(reference, current, args.limit)

    # Afficher le résumé de l'analyse
    print(
        f"{len(current)} relevés reçus, "
        f"comparés à {len(reference)} relevés d'entraînement"
    )

    # Afficher le résultat pour chaque variable
    for feature, result in report.items():
        status = "DÉRIVE" if result["drift"] else "ok"

        print(
            f"  {feature:<16} "
            f"écart {result['shift']:>5.2f}   "
            f"{status}"
        )

    # Identifier les variables qui dépassent le seuil
    drifting = [
        feature
        for feature, result in report.items()
        if result["drift"]
    ]

    # Si au moins une variable dérive, retourner le code 1
    if drifting:
        print(
            f"Dérive sur : {', '.join(drifting)}. "
            "Vérifiez les capteurs, puis réentraînez si besoin."
        )
        return 1

    # Sinon, aucune dérive n'a été détectée
    print("Pas de dérive.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
