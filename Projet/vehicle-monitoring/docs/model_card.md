# Fiche du modèle : `models/best.pt`

## Usage prévu
Détecter des véhicules sur des vidéos de trafic (prototype universitaire). Les alertes sont des
alertes potentielles à vérifier par un humain, jamais des infractions constatées. Ne pas l'utiliser
pour sanctionner ni pour identifier des personnes.

## Modèle
YOLO11n affiné à partir de poids COCO pré-entraînés, 50 époques, 4 classes :
`bus`, `car`, `motorbike`, `truck`. Licence Ultralytics : AGPL-3.0.

## Données
Roboflow « Vehicle Detection v2 » (CC BY 4.0), dossier `dataset/` : caméras de Yogyakarta,
images 640×640, avec beaucoup de motos.

## Performances
Jeu de test indépendant (66 images, 6 vidéos du projet), seuil 0,25 : mAP50 0,090 et mAP50-95 0,057.
Le modèle candidat à 5 classes (`best_5classes_v1.pt`) obtient 0,395 et 0,265 sur le même jeu
(voir `models/best_5classes_v1.json`). La vérité terrain de ce jeu a été relue par un assistant
d'IA et reste à vérifier par un humain.

## Limites
Généralisation faible hors des caméras d'entraînement, pas de classe vélo, changements
d'identifiant possibles pendant le suivi. Détail : README, « Limites connues ».

## Surveillance
`python -m src.drift` compare la luminosité, le contraste et la netteté des vidéos reçues par
l'API à ceux des images d'entraînement.
