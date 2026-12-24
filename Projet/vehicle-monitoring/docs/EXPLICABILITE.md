# Explicabilité des décisions (Explainable AI)

Le module `src/explainability.py` explique les détections et les alertes du
système **à partir des seules données enregistrées**. Il ne dépend d'aucun
modèle de langage. Interface : onglet « Explicabilité », bouton « Expliquer cet
événement » de l'Historique, et questions sur un véhicule dans l'onglet
« Assistant RAG ».

## Nature de chaque information

Chaque élément d'une explication porte une nature :

| Nature | Sens | Exemples |
|---|---|---|
| **observé** | sortie directe d'un modèle ou d'un capteur | classe et confiance YOLO, boîte, ID ByteTrack, couleur du feu mesurée (HSV) |
| **calculé** | obtenu par une règle du système à partir d'éléments observés | point au sol, sens, position par rapport à la ligne, vitesse estimée, durée du rouge |
| **paramètre** | valeur fixée dans la configuration, non mesurée | limite et marge de vitesse, ligne d'arrêt, durée minimale de rouge |
| **supposé** | hypothèse non vérifiée | calibration non validée, sol plan, feu **simulé** ou saisi à la main |

Une information absente des données est affichée « non enregistré » ; elle
n'est jamais reconstituée.

## Données utilisées

- `events` (SQLite) : type, ID, image, temps, vitesse, limite, état du feu,
  `details_json` (marge, mesures consécutives, origine du feu, durée du rouge,
  direction et sa source, statut de calibration) ;
- `analyses.config_json` : paramètres de l'analyse (ligne d'arrêt, seuils, calibration) ;
- `tracks.csv` : pour chaque image et chaque ID, classe, confiance, boîte, sens,
  vitesse, statut de calibration ;
- la vidéo d'origine, pour la visualisation (image brute à l'image de l'événement).

## Détections YOLO et suivis

- **Détection** (une ligne de `tracks.csv`) :
  - classe, confiance du modèle, boîte englobante et ID de suivi (observés) ;
  - centre, point au sol, sens donné par le suivi, déplacement du point au sol
    depuis l'image précédente, vitesse estimée (calculés).
- **Suivi** complet d'un ID :
  - nombre d'images et intervalle de temps ;
  - classes données par YOLO et confiance (min, moyenne, max) ;
  - déplacement total, sens, comptage, vitesse médiane.
- La confiance YOLO est présentée pour ce qu'elle est : le score de sortie du
  modèle, **pas une explication** de la raison pour laquelle il a reconnu la
  classe.

Ajouts du 24/12/2026 :

- **Vitesse indisponible.** Le suivi d'un ID dit **pourquoi** il n'a pas de
  km/h (`speed_unavailable_reason`) :
  - scène non calibrée ;
  - point au sol jamais entré dans la zone de mesure ;
  - moins de 0,5 s dans la zone ;
  - pas de valeur fournie par l'estimateur.
- **Incertitude de classe.** Un changement de classe sur un même ID est signalé
  comme une hésitation du modèle. La limite des 4 classes de `best.pt` (pas de
  classe vélo) est rappelée.
- **Deux-roues.** Quand la vérification par le modèle externe est active
  (`src/two_wheelers.py`), son avis est ajouté au suivi, présenté comme
  l'avis d'un **modèle externe COCO** et pas comme celui du modèle de l'équipe :
  vélo probable, moto confirmée ou non confirmé, avec la liste des
  vérifications.
- **Bilan d'une analyse** (`explain_analysis`) : comptages, catégories, alertes
  et leur nature, calibration. Il sert à l'assistant pour les questions sur
  les résultats.

  Il rappelle la **règle de catégorie** : une seule catégorie par véhicule
  (celle du franchissement de la ligne, figée ; avant le comptage, la classe
  la plus fréquente), identique dans la vidéo, la base, les alertes et les
  exports. Les classes image par image restent dans `tracks.csv`. Si le mode
  « vélos comptés à part » a produit une catégorie `bicycle`, le bilan
  l'attribue au **modèle externe**, et non à `best.pt` (qui n'a que 4 classes).

- **Franchissement écarté comme double** (24/12/2026) : si la garde
  anti-double comptage (`src/count_guard.py`) a écarté le franchissement d'un
  ID, l'explication du suivi l'indique, par exemple « NON compté :
  franchissement à l'image 895 écarté comme double de l'ID 436 (R1 boîte géante
  éphémère) ». Elle cite la source, lue dans
  `quality.json` (`suppressed_double_counts`).

L'algorithme de détection du membre 1 (`src/detection.py`) n'est pas modifié.

## Alertes

- **Vitesse indicative / excès de vitesse potentiel :**
  - vitesse estimée et maximale ;
  - mesures consécutives ;
  - limite, marge et nombre de mesures exigé ;
  - statut de calibration ;
  - règle (`SpeedLimitChecker`, membre 3) et seuil limite + marge.
  - **Conclusion :**
    - « alerte INDICATIVE, pas une infraction confirmée » si la calibration
      n'est pas validée ;
    - « excès POTENTIEL, à vérifier par un humain » si elle est déclarée
      vérifiée.
  - Les km/h suivent la règle d'affichage du reste de l'application : masqués
    si la calibration n'est pas validée, sauf avec `show_unverified_kmh`
    (valeurs marquées « * »).
  - Stabilisation : fenêtre de la médiane glissante (`speed.smoothing_window`,
    paramètre) et estimations brutes de la fenêtre au déclenchement (calculé ;
    masquées si la calibration n'est pas validée). La règle précise qu'une
    mesure aberrante isolée ne peut pas déclencher l'alerte.
- **Contresens potentiel :**
  - voie (zone contenant le point au sol) et son sens autorisé (paramètre) ;
  - sens observé, déplacement du point au sol (dx, dy, longueur) entre les deux
    positions comparées, écart angulaire avec le sens interdit, nombre
    d'observations consécutives et première image à contresens (calculé) ;
  - contrôle indépendant du déplacement recalculé à partir de `tracks.csv` ;
  - sens donné par le suivi du membre 2, affiché pour information : il n'est
    pas utilisé par la règle ;
  - paramètres (`window`, `min_displacement_px`, `min_observations`,
    `max_angle_deg`) ;
  - hypothèse : le sens autorisé saisi par l'opérateur correspond à la réalité
    de la voie.
  - **Conclusion :** « contresens POTENTIEL, à vérifier par un humain » ; elle
    rappelle que « vers le haut » ou « vers le bas » n'est pas en soi un
    contresens. Limites : configuration manuelle, pixels non corrigés de la
    perspective, marche arrière indiscernable, changement d'ID.
- **Feu rouge :**
  - véhicule, image et confiance YOLO ;
  - état du feu au franchissement et son origine (HSV, simulé, manuel) ;
  - durée du rouge ;
  - direction calculée (point au sol au franchissement, ou repli sur le suivi)
    et sens donné par le suivi ;
  - position du point au sol avant et après la ligne : la référence est la
    dernière position qui n'était pas sur la ligne, comme dans le détecteur ;
  - image de confirmation et paramètres de la règle.
  - Si le feu est **simulé**, la conclusion le dit : l'événement illustre la
    règle, il ne décrit pas un vrai feu.
- **Congestion :** début, durée, nombre de véhicules, vitesse moyenne, seuils
  et zone.
- Chaque explication se termine par ses **limites**, par exemple : HSV
  expérimental, changement d'ID, précision des km/h non mesurée.

## Visualisation

`render_event_image` dessine, sur l'image **brute** de la vidéo à l'image de
l'événement (ou, si la vidéo est absente, sur la capture enregistrée) :
- toutes les boîtes de l'image avec leur ID, leur classe et leur confiance ;
- le véhicule concerné en orange ;
- la trajectoire de son point au sol (20 images) ;
- la ligne d'arrêt et la ligne de comptage ;
- pour un contresens : les zones de voie, le déplacement observé (flèche rouge)
  et le sens autorisé de la voie (flèche cyan) ;
- une légende indiquant la nature de chaque élément.

## Carte d'occlusion (expérimental)

Pour aller au-delà de la simple confiance, `occlusion_map` mesure la
sensibilité d'**une détection précise** à l'occlusion :
1. la boîte est divisée en 6 × 6 cases ;
2. chaque case est masquée tour à tour (gris uniforme) et le modèle est relancé
   (37 passages en tout, environ 5 à 7 s sur GPU) ;
3. on mesure la confiance de la même détection (même classe, IoU ≥ 0,5).

Les cases « chaudes » sont celles dont le masquage fait le plus baisser la
confiance. Sur la vidéo de démo (ID 7, confiance 0,891), masquer une case du
haut de la boîte fait tomber la confiance à environ 0,08.

**Limites :**
- une baisse peut venir d'un changement de forme de la boîte (IoU < 0,5) et non
  d'un indice de classe ;
- la méthode ne décrit pas le raisonnement interne du réseau ;
- elle utilise `ultralytics` et les poids `best.pt` en lecture, sans modifier
  le code du membre 1.

## Méthodes étudiées et écartées

**EigenCAM** (première composante principale des activations) a été testé sur
`best.pt` (YOLO11n), sur les couches P3, P4 et P5 du cou du réseau
(entrées de `Detect`) :
- la méthode est techniquement compatible ;
- mais sur P3/P4, la première composante capte surtout l'activation globale de
  l'image (84 % et 54 % de la variance) : la carte couvre toute la scène ;
- P5 (grille 12 × 20) est trop grossier ;
- la carte ne dépend ni de la classe ni de la détection.

Elle n'apportait donc pas de valeur explicative et n'a pas été intégrée.
**Grad-CAM** nécessite un gradient par détection à travers le post-traitement
(NMS) de YOLO. Il n'a pas été retenu, au profit de la carte d'occlusion,
plus simple et fidèle à une détection donnée.

## Utilisation

- **Interface :**
  - Historique → sélectionner un événement → « Expliquer cet événement » ;
  - ou onglet « Explicabilité » → choisir l'analyse et l'événement (ou un
    véhicule suivi, puis « Expliquer le suivi ») → « Carte d'occlusion »
    si besoin.
- **Assistant :** « Pourquoi le véhicule ID 7 a-t-il reçu une alerte ? »
- **Python :**

```python
from src import explainability as xai
e = xai.explain_event(event_row, analysis_row, xai.read_tracks(tracks_csv))
print(e.render())
```
