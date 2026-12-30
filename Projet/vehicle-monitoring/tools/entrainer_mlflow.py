"""Fine-tuning YOLO suivi avec MLflow : chaque entraînement devient un « run » comparable.

  python tools/entrainer_mlflow.py                          # yolo11n -> dataset/ (4 classes)
  python tools/entrainer_mlflow.py --epochs 1 --fraction 0.05    # essai rapide
  mlflow ui --backend-store-uri sqlite:///mlflow/mlflow.db       # consulter les runs

MLflow reçoit les paramètres, les métriques de chaque époque, les courbes, les
poids produits et l'empreinte des données. models/best.pt n'est jamais écrasé.
"""
import argparse
import hashlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "mlflow"
EXPERIMENT = "vehicules-finetuning"


def data_md5(data_yaml):
    """Empreinte du jeu de données : data.yaml, noms des images et contenu des annotations."""
    root = Path(data_yaml).resolve().parent
    digest = hashlib.md5(Path(data_yaml).read_bytes())
    for path in sorted(root.rglob("*")):
        if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".txt"}:
            digest.update(path.relative_to(root).as_posix().encode())
            if path.suffix == ".txt":
                digest.update(path.read_bytes())
    return digest.hexdigest()


def main(argv=None):
    p = argparse.ArgumentParser(description="Fine-tuning YOLO suivi avec MLflow.")
    p.add_argument("--data", default=str(ROOT / "dataset" / "data.yaml"))
    p.add_argument("--modele", default="yolo11n.pt",
                   help="Poids de départ (yolo11n.pt est téléchargé s'il manque).")
    p.add_argument("--epochs", type=int, default=50)
    p.add_argument("--imgsz", type=int, default=640)
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--fraction", type=float, default=1.0, help="Part des images d'entraînement.")
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--device", default=None, help="cpu, 0... (défaut : automatique)")
    p.add_argument("--nom", default="finetuning-yolo11n")
    args = p.parse_args(argv)

    data = Path(args.data).resolve()
    if not data.is_file():
        print(f"Jeu de données introuvable : {data}", file=sys.stderr)
        return 2
    try:
        import mlflow
    except ImportError:
        print("MLflow n'est pas installé : voir README, « Entraînement suivi avec MLflow ».",
              file=sys.stderr)
        return 2
    from ultralytics import YOLO, settings

    STORE.mkdir(exist_ok=True)
    os.environ.setdefault("MLFLOW_TRACKING_URI", f"sqlite:///{(STORE / 'mlflow.db').as_posix()}")
    os.environ["MLFLOW_EXPERIMENT_NAME"] = EXPERIMENT
    os.environ["MLFLOW_RUN"] = args.nom
    os.environ["MLFLOW_KEEP_RUN_ACTIVE"] = "true"   # pour ajouter l'empreinte des données
    mlflow.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])
    if mlflow.get_experiment_by_name(EXPERIMENT) is None:
        mlflow.create_experiment(EXPERIMENT, artifact_location=(STORE / "artifacts").as_uri())
    if not settings["mlflow"]:
        settings.update({"mlflow": True})           # suivi intégré d'Ultralytics

    status = "FAILED"
    try:
        model = YOLO(args.modele)
        model.train(data=str(data), epochs=args.epochs, imgsz=args.imgsz, batch=args.batch,
                    fraction=args.fraction, workers=args.workers, device=args.device, seed=0,
                    project=str(ROOT / "results" / "entrainements"), name=args.nom)
        run = mlflow.active_run()
        if run is None:
            print("Entraînement terminé mais non suivi par MLflow.", file=sys.stderr)
            return 1
        mlflow.log_param("data_md5", data_md5(data))
        status = "FINISHED"
        print(f"Run MLflow : {run.info.run_id}\nPoids : {model.trainer.best}")
    finally:
        if mlflow.active_run():
            mlflow.end_run(status=status)
    return 0


if __name__ == "__main__":
    sys.exit(main())
