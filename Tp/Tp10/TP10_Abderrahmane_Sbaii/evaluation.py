"""TP10 : évaluer le modèle MaintAI par le coût des erreurs.

Auteur : Abderrahmane Sbaii (5IIR G1) · 30/12/2026

Usage : python evaluation.py --data data/sensors.csv --model models/model.joblib
"""
import argparse

import joblib
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

FEATURES = ["temperature_c", "vibration_mm_s", "load_pct", "runtime_hours"]
CIBLE = "failure"
SEED = 42
COUT_PANNE = 10_000
COUT_ALERTE = 1_500
SEUILS = [i / 100 for i in range(5, 100, 5)]


def charger_test(chemin_donnees: str):
    """Le jeu de test : 20 % des relevés, découpage stratifié et reproductible."""
    df = pd.read_csv(chemin_donnees)
    _, x_test, _, y_test = train_test_split(
        df[FEATURES], df[CIBLE], test_size=0.2, stratify=df[CIBLE], random_state=SEED
    )
    return x_test, y_test


def matrice_confusion(y_vrai, proba, seuil: float) -> dict:
    """Vrais/faux positifs et négatifs ; il y a alerte si proba >= seuil."""
    reel = np.asarray(y_vrai) == 1
    alerte = np.asarray(proba) >= seuil
    return {
        "vp": int(np.sum(alerte & reel)),
        "fp": int(np.sum(alerte & ~reel)),
        "fn": int(np.sum(~alerte & reel)),
        "vn": int(np.sum(~alerte & ~reel)),
    }


def metriques(m: dict) -> dict:
    """Exactitude, rappel, précision et F1 ; 0 si le dénominateur est nul."""

    def rapport(a, b):
        return a / b if b else 0.0

    total = m["vp"] + m["fp"] + m["fn"] + m["vn"]
    return {
        "exactitude": rapport(m["vp"] + m["vn"], total),
        "rappel": rapport(m["vp"], m["vp"] + m["fn"]),
        "precision": rapport(m["vp"], m["vp"] + m["fp"]),
        "f1": rapport(2 * m["vp"], 2 * m["vp"] + m["fp"] + m["fn"]),
    }


def cout(m: dict, cout_panne: float = COUT_PANNE, cout_alerte: float = COUT_ALERTE) -> float:
    """Coût total en dirhams des pannes ratées et des fausses alertes."""
    return m["fn"] * cout_panne + m["fp"] * cout_alerte


def balayer(y_vrai, proba, cout_panne: float = COUT_PANNE, cout_alerte: float = COUT_ALERTE,
            seuils=SEUILS) -> list[dict]:
    """Une ligne par seuil : matrice, métriques et coût."""
    lignes = []
    for seuil in seuils:
        m = matrice_confusion(y_vrai, proba, seuil)
        lignes.append({"seuil": seuil, **m, **metriques(m), "cout": cout(m, cout_panne, cout_alerte)})
    return lignes


def meilleur_seuil(lignes: list[dict]) -> dict:
    """La ligne la moins chère ; à coût égal, le seuil le plus haut (moins d'alertes)."""
    return min(lignes, key=lambda ligne: (ligne["cout"], -ligne["seuil"]))


def seuil_theorique(cout_panne: float = COUT_PANNE, cout_alerte: float = COUT_ALERTE) -> float:
    """Seuil optimal si les probabilités du modèle sont bien calibrées."""
    return cout_alerte / (cout_alerte + cout_panne)


def main(argv: list[str] | None = None) -> dict:
    p = argparse.ArgumentParser(description="Coût du modèle MaintAI selon le seuil")
    p.add_argument("--data", default="data/sensors.csv")
    p.add_argument("--model", default="models/model.joblib")
    p.add_argument("--cout-panne", type=float, default=COUT_PANNE)
    p.add_argument("--cout-alerte", type=float, default=COUT_ALERTE)
    a = p.parse_args(argv)

    x_test, y_test = charger_test(a.data)
    proba = joblib.load(a.model).predict_proba(x_test)[:, 1]
    lignes = balayer(y_test, proba, a.cout_panne, a.cout_alerte)
    meilleur = meilleur_seuil(lignes)

    print(f"Jeu de test : {len(y_test)} relevés, {int(y_test.sum())} pannes")
    print("seuil   VP   FP   FN   VN  exact.  rappel  précis.     F1   coût (DH)")
    for li in lignes:
        marque = "  <- le moins cher" if li is meilleur else ""
        print(f"{li['seuil']:5.2f} {li['vp']:4d} {li['fp']:4d} {li['fn']:4d} {li['vn']:4d} "
              f"{li['exactitude']:7.3f} {li['rappel']:7.3f} {li['precision']:8.3f} {li['f1']:6.3f} "
              f"{li['cout']:11,.0f}{marque}")
    theorique = seuil_theorique(a.cout_panne, a.cout_alerte)
    print(f"Seuil théorique : {theorique:.3f} ; seuil mesuré le moins cher : {meilleur['seuil']:.2f}")
    return {"lignes": lignes, "meilleur": meilleur, "seuil_theorique": theorique}


if __name__ == "__main__":
    main()
