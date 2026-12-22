# Partie 3 : vidéo, tracking, comptage, vitesse

Travaille sur une branche : `git checkout -b feature/tracking-speed`

`detection.py` et `tracking_count.py` sont ta version adaptée. Fais un commit avant de les remplacer.

## Étape 0 : installation
Ajoute à `requirements.txt` (sans effacer le reste) :

    ultralytics
    opencv-python
    numpy
    lap
    pytest

Puis `pip install -r requirements.txt`.

## Étape 1 : tests sans le modèle
    python -m pytest tests/test_vehicle_tracker.py tests/test_speed.py tests/test_pipeline.py -v
Attendu : tous les tests réussis.

## Étape 2 : vérifier best.pt
    python -c "from ultralytics import YOLO; print(YOLO('models/best.pt').names)"
Attendu : 0 car, 1 motorcycle, 2 bus, 3 truck, 4 bicycle, 5 van.
Sinon, vois avec le membre 2.

## Étape 3 : préparer une vidéo
Mets une vidéo dans `videos/input/test.mp4` (caméra fixe, jamais utilisée à l'entraînement).

## Étape 4 : placer la ligne de comptage
    python tools/pick_points.py videos/input/test.mp4
Clique à la hauteur voulue et copie la 2e valeur (y) dans `line_y` de `config.json`.

## Étape 5 : détection, tracking, comptage
    python main.py --video videos/input/test.mp4 --show
Résultats : `videos/output/result.mp4` et `results/tracks.csv` (à donner au membre 4).

## Étape 6 : calibrer la vitesse
1. Choisis au sol un rectangle dont tu connais la largeur et la longueur réelles en mètres.
2. Clique ses 4 coins : haut-gauche, haut-droit, bas-droit, bas-gauche (haut = loin).
3. Remplace `calibration` dans `config.json` comme dans `config.exemple_calibration.json`.
Les valeurs de l'exemple sont fictives : utilise les tiennes.
La vitesse n'est affichée que pour les véhicules dans ce rectangle.

## Étape 7 : test final avec le vrai modèle
| Test | Comment | Résultat |
|---|---|---|
| Détection | regarder 1 minute de la vidéo annotée | classes correctes |
| Identifiants | suivre quelques véhicules | le numéro reste le même |
| Comptage | compter à la main, comparer au total | noter l'erreur en % |
| Vitesse | chronométrer un véhicule sur une distance connue : km/h = mètres / secondes x 3,6 | noter l'écart |
| Difficultés | nuit, trafic dense, occultations | noter les échecs |

## Problèmes fréquents
- Aucune boîte : modèle trop faible ; teste `model.predict` avec le membre 2.
- Numéros qui changent : détection instable ou véhicules cachés.
- Total à 0 : la ligne est mal placée.
- Vitesses fausses : refaire la calibration ; la caméra doit être fixe.

## Étape 8 : publier
Ajoute `videos/`, `results/`, `dataset/` et `*.pt` au `.gitignore`, puis commit et Pull Request.
