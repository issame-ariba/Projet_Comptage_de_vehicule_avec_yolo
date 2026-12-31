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

## Comportement (tests du 31/12/2026)
`tests/test_comportement_modele.py` : inférence sur CPU, 20 images de `dataset/test`, 293 véhicules
détectés au seuil 0,25.

| Attendu | Mesuré | Seuil du test |
|---|---|---|
| Image vide (grise, noire, blanche) : aucun véhicule | 0 détection | 0 |
| Même image deux fois : même résultat | identique | identique |
| Image retournée gauche-droite : mêmes véhicules | 91 % retrouvés, 98 % de même classe | 85 % et 90 % |
| Lumière ×0,85 / ×1,15 : mêmes véhicules | 98 % / 99 % retrouvés, 100 % de même classe | 90 % et 90 % |
| Véhicule le plus sûr masqué : il disparaît | 18 images sur 20 | 80 % |

Ces images viennent des caméras d'entraînement : ces mesures ne disent rien de la généralisation
aux vidéos du projet.

## Explication des alertes
`GET /v1/analyses/{id}/events/{event_id}/explication` rend, pour chaque alerte, les faits mesurés,
la règle déclenchée, la conclusion et les limites (même module que l'onglet « Explication » de la
fenêtre : `src/explainability.py`). Il s'agit des règles du système, pas de l'intérieur du réseau
YOLO.

## Limites
Généralisation faible hors des caméras d'entraînement, pas de classe vélo, changements
d'identifiant possibles pendant le suivi. Détail : README, « Limites connues ».

## Surveillance
`python -m src.drift` compare la luminosité, le contraste et la netteté des vidéos reçues par
l'API à ceux des images d'entraînement.
