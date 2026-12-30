# Protocole de validation humaine — détection et comptage

*Rédigé le 25/12/2026 (membre 4). Aucun résultat de ce document n'est une
vérité terrain certifiée tant que ce protocole n'a pas été appliqué.*

## 1. Ce qui existe et ce que cela vaut

| Fichier | Contenu | Origine | Statut |
|---|---|---|---|
| `docs/verification_comptage/franchissements_reference.json` | franchissements de la ligne (image, x, classe) sur 7 scènes | relevés par un assistant d'IA sur balayages de ligne et vues recadrées, **après** avoir vu les comptages des modèles pour certaines scènes | proposition — à valider |
| `docs/verification_categories/verite_test_v2.json` | boîtes de 66 images de test (846 objets évalués) | propositions du modèle tiers **yolo11n (COCO)**, classées, rejetées ou complétées par un assistant d'IA | proposition — biaisée vers la géométrie des boîtes yolo11n |
| `docs/verification_categories/etiquettes_manuelles.json` | catégorie de véhicules précis (vidéos réelles) | revue visuelle par un assistant d'IA | proposition — à valider |
| `docs/verification_categories/revue_annotations_v2.json` | revue des annotations du jeu v2 | revue par un assistant d'IA | proposition — à valider |

Biais connus à corriger par la validation humaine :

1. **Biais de proposition** : les boîtes de test partent des boîtes de yolo11n.
   Le score de yolo11n (mAP50 0,52) et, dans une moindre mesure, celui des autres
   modèles en dépendent ; le mAP50-95 est le plus touché (ajustement des boîtes).
2. **Biais de confirmation** : 9 franchissements de Jiangsu et le camion
   articulé ont été corrigés le 25/12 après un désaccord avec le modèle
   5 classes (corrections faites sur des vues recadrées sans marqueurs, mais
   déclenchées par le modèle).
3. **Précision temporelle** : la référence donne l'image approximative du
   passage du centroïde (tolérance d'appariement 0,8 s et 12 % de la largeur).
   Pour les véhicules longs, l'image relevée sur le balayage (milieu de la
   trace) peut s'écarter de plus de 0,8 s du passage du centroïde (cas du
   camion articulé de Jiangsu, corrigé).
4. **Fuite d'entraînement** : le jeu `data/dataset_v2` contient en
   entraînement des images de `car-detection.mp4` (parking, 32 images) et de
   Jiangsu (85 images), et en validation des images de Tampere (11 images).
   Les vidéos de **validation du comptage** ne sont donc PAS indépendantes du
   modèle 5 classes ; seules les 6 vidéos de test le sont (vérifié dans
   `provenance.csv` : aucune image de A40, Ramsum, Lysaker, San Francisco,
   Tioumen ou Cuttack en entraînement ou validation).

## 2. Extraits représentatifs à annoter

Chaque extrait est choisi pour un type d'erreur observé
(`results/diag_comptage/eval_*.json`). Les images sont celles de la vidéo
d'origine (index à partir de 0).

| Scène (jeu) | Images | Pourquoi |
|---|---|---|
| parking_demo (validation) | 0–377 (tout) | référence simple, 4 véhicules : contrôle de l'annotateur |
| nouv_autoroute_e63_tampere (validation) | 0–160, 440–560 | camion présent dès le début, voitures détectées tard, fourgon + voiture fusionnés |
| infra_contresens_jiangsu_s238 (validation) | 100–800 | deux-roues et tricycle entrant par le bord droit sur la ligne |
| infra_contresens_jiangsu_s238 (validation) | 1850–2000 | camion articulé compté deux fois (cabine puis ensemble) par `best.pt` |
| autoroute_a40 (test) | 150–500, 640–700 | voitures de la chaussée éloignée ; camion blanc compté deux fois (5 classes) |
| nouv_autoroute_e18_ramsum (test) | 0–100, 280–620 | voitures détectées seulement après la ligne |
| nouv_intersection_tioumen (test) | 300–650 | fourgon blanc et berlines perdus juste avant la ligne ; cycliste presque parallèle à la ligne |
| nouv_trafic_dense_e18_lysaker (test) | 50–150, 400–460, 560–720, 860–911 | bus articulés rouges, trafic dense, doubles du modèle 5 classes |
| nouv_multi_categories_san_francisco (test) | 700–780 | cas #250/#351 (boîte partielle derrière un cycliste) ; **et** choix d'une ligne exploitable (voir § 3.4) |
| trafic_dense_cuttack (test) | 30 s au choix, puis tout | trafic très dense, aucune référence : priorité d'annotation |

## 3. Protocole A — franchissements de la ligne (comptage)

### 3.1 Préparation

- Générer les balayages **sans marqueurs** (pas de comptage des modèles
  affiché) : `python tools\diagnostic_comptage.py balayage SCENE`
  (sortie `results/diag_comptage/SCENE/`).
- Lire la vidéo au ralenti (VLC, ×0,25) avec la ligne `line_y` de
  `configs/SCENE.json` tracée (ou sur les vignettes du balayage).

### 3.2 Définitions (à appliquer à la lettre)

- **Un franchissement** = le centre de la partie visible du véhicule passe la
  ligne `line_y`, dans un sens ou dans l'autre, pendant l'extrait.
- Véhicule déjà sur la ligne à la première image, ou encore dessus à la
  dernière : noter avec `"ignorer": true`.
- Véhicule articulé, camion + remorque, bus articulé : **1** véhicule.
- Classes : `car` (voiture, SUV, pick-up, fourgonnette, taxi), `truck` (camion,
  porteur, semi-remorque, camionnette utilitaire lourde), `bus` (bus, car,
  trolleybus), `motorbike` (moto, scooter, cyclomoteur), `bicycle` (vélo, y
  compris vélo à assistance) ; tricycle motorisé ou cas douteux : `"?"` avec
  une note.
- Ne pas regarder les comptages de l'application avant d'avoir fini.

### 3.3 Double annotation et accord

1. Deux annotateurs (membres différents) relèvent chacun, indépendamment,
   `{frame, x, classe, sens}` pour chaque extrait.
2. Accord mesuré avec l'appariement de l'outil (même tolérance 0,8 s / 12 %) :
   copier chaque relevé dans un fichier au format de
   `franchissements_reference.json`, puis comparer
   (`evaluer` accepte `--reference FICHIER`) ; viser ≥ 95 % de
   franchissements communs et ≥ 90 % d'accord de classe.
3. Les désaccords sont tranchés par un troisième membre, à l'image près.
4. Le fichier final remplace la proposition, avec, dans chaque scène,
   `"valide_par": ["membre X", "membre Y"]` et `"date"`.

### 3.4 Cas San Francisco

La ligne actuelle (y = 750) est dans la zone où les véhicules proches de la
caméra (téléobjectif) remplissent l'image : leurs boîtes sont tronquées en bas
et le passage du centroïde n'a pas de sens physique stable. Avant d'annoter,
choisir une ligne plus haute (par exemple y ≈ 500) avec
`python tools\tester_lignes.py`, puis annoter avec cette ligne. La scène est
exclue de la référence en attendant.

## 4. Protocole B — boîtes sur les images de test (détection)

1. Tirer au hasard 20 des 66 images (graine notée) et les annoter **à partir de
   zéro**, sans proposition de modèle (CVAT ou LabelImg, format YOLO), en
   suivant les définitions du § 3.2 ; côté minimal 16 px, zones lointaines ou
   ambiguës en « ignorer ».
2. Mesurer l'écart avec `verite_test_v2.json` sur ces 20 images (boîtes
   ajoutées, retirées, reclassées ; IoU moyenne des boîtes communes). Si
   l'écart est faible, relire les 46 autres images ; sinon, toutes les
   annoter de zéro.
3. Relancer `python tools\evaluer_modeles.py evaluer models\best.pt
   models\best_5classes_v1.pt` sur la vérité validée et remplacer les tableaux
   du rapport (§ 13.3 et § 14).

## 5. Ce qui reste valable sans cette validation

- Les **comparaisons relatives** faites avec la même référence et la même
  tolérance (avant/après une règle, un modèle contre l'autre) : les biais de la
  référence s'appliquent aux deux côtés. Exception : les vidéos de validation
  pour le modèle 5 classes (§ 1, point 4).
- Les cas analysés image par image et décrits dans le rapport (SF #351,
  camion articulé de Jiangsu, Tampere #146, etc.), qui sont visibles sur les
  images citées.
- Les mentions « simulation », « séquence contrôlée » et « vitesse estimée »
  restent obligatoires : aucune de ces validations ne porte sur les
  infractions ni sur les vitesses.
