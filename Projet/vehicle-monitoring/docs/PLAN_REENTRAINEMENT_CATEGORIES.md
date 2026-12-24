# Plan de réentraînement : classe vélo et séparation voiture / camion

*Proposition du membre 4 (24/12/2026). **Rien n'a été entraîné.** Ce plan
demande l'accord de l'équipe ; `models/best.pt` ne doit jamais être remplacé :
le nouveau modèle serait un **nouveau fichier**, comparé à `best.pt` sur le
même jeu de test.*

## 1. Pourquoi un réentraînement est nécessaire

Diagnostic sur 6 vidéos réelles (135 véhicules comptés, étiquetés à la main,
voir `docs/verification_categories/etiquettes_manuelles.json` et
`RAPPORT_FINAL_PROJET.md` § 12) :

| Erreur | Cas observés | Corrigeable sans réentraîner ? |
|---|---|---|
| camion compté « car » | A40 #52, #83, #141 ; E18 #155 ; San Francisco #4 | **non** : best.pt donne « car » sur la majorité des images de ces IDs (confiance au franchissement 0,48 à 0,93) ; ni le vote sur plusieurs images, ni `agnostic_nms` ne changent la catégorie |
| camion compté « bus » | E18 #26, #63 | **non** (le vote donnerait « car », toujours faux) |
| bus compté « car » | Lysaker #436 (confiance 0,18) | **non** |
| vélo compté « motorbike » | San Francisco, Montréal, Tioumen, Cuttack | **en partie** : avis du modèle externe (7 avis « vélo probable », tous corrects ; mais 1 vélo de Cuttack déclaré « moto confirmée », 1 cycliste de Montréal non confirmé) |

Une règle du type « une boîte truck superposée à une boîte car → camion » a
été examinée et **écartée** : de vraies voitures de Tioumen (#165, #181) ont
aussi une boîte « truck » superposée.

## 2. Classes visées

`bus`, `car`, `motorbike`, `truck`, **`bicycle`** (5 classes). Les indices des
4 classes actuelles sont conservés (0 à 3) ; `bicycle` = 4. Le code lit les noms
de classes depuis le modèle (`model.names`) ; il faudra tout de même adapter
la note « 4 classes » de l'interface, les tests de `tests/test_classes_modele.py`
et le mode vélo externe (inutile si la classe existe).

## 3. Données à annoter

| Besoin | Quantité minimale indicative | Source possible (licence à vérifier fichier par fichier) |
|---|---|---|
| vélos, cyclistes vus de dessus / de côté / de face | 300 à 500 boîtes | images extraites des vidéos du projet déjà sourcées (Wikimedia Commons, licences dans `docs/NOUVELLES_VIDEOS.md`) ; COCO (annotations CC BY 4.0, images Flickr sous licences variées) ; Open Images (annotations CC BY 4.0, images CC BY 2.0) |
| camions vus de côté, de dos, de près (A40, E18) | 300 boîtes supplémentaires | idem ; images de l'équipe |
| camionnettes et fourgons (règle à fixer : `car` ou `truck`) | 100 boîtes | idem |
| bus articulés, trolleybus | 100 boîtes | idem |
| **négatifs** : piétons, poteaux, poubelles (pris pour des motos) | 200 images sans boîte | Cuttack, Tioumen, Montréal |

Règles d'annotation à écrire **avant** de commencer (une page) : définition de
chaque classe, fourgon utilitaire, pick-up, remorque (une boîte avec le
tracteur), cycliste (boîte vélo + personne ou vélo seul), occultation.

## 4. Vérification des annotations

- Double relecture : chaque image annotée par un membre est relue par un autre.
- Contrôle automatique : boîtes vides, hors image, classes inconnues, doublons.
- Mesure de l'accord entre annotateurs sur 50 images communes (IoU moyen,
  désaccords de classe) ; seuil d'accord à fixer en équipe.

## 5. Jeu de test séparé

- Découpage **par vidéo** (jamais des images d'une même vidéo à la fois en
  entraînement et en test), pour éviter la fuite d'information.
- Jeu de test proposé : images de A40, E18 Ramsum, San Francisco, Tioumen
  (scènes où les erreurs sont connues), **exclues de l'entraînement**.
- Le même jeu de test sert à évaluer `best.pt` **et** le nouveau modèle.

## 6. Critères d'acceptation (à valider en équipe)

- mAP50 par classe ≥ celle de `best.pt` pour bus, car, motorbike, truck sur le
  jeu de test (aucune régression non expliquée) ;
- matrice de confusion : moins de confusions truck → car et truck → bus ;
- vélo : précision et rappel mesurés sur le jeu de test (objectif à fixer, par
  exemple ≥ 0,8 / ≥ 0,7) ;
- relance de `tools/diagnostic_categories.py` sur les 6 vidéos : moins
  d'erreurs de catégorie, sans hausse des doubles comptages.

## 7. Entraînement (non lancé)

- Départ : poids de `best.pt` (fine-tuning), sortie dans un **nouveau
  fichier**, par exemple `models/best_5classes_v1.pt` ; `best.pt` reste intact
  (vérifier son SHA-256 `e523a0a4…bc1f` avant et après).
- Matériel disponible : RTX 4060 (8 Go). Ordre de grandeur, à confirmer par un
  essai court : YOLO11n, imgsz 640, quelques milliers d'images, environ 100
  époques → de l'ordre d'une à quelques heures.
- Journal : commande, version d'Ultralytics, graine, courbes, matrice de
  confusion ; aucun résultat annoncé sans évaluation sur le jeu de test.

## 8. Ce que l'équipe doit décider

1. Accord pour annoter puis entraîner (et qui annote quoi).
2. Règle des fourgons / camionnettes (`car` ou `truck`).
3. Sources d'images autorisées (licences).
4. Critères d'acceptation chiffrés.
5. Remplacement éventuel du modèle **dans la configuration** (jamais du fichier
   `best.pt`) une fois le nouveau modèle validé.
