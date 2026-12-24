# Audit technique final : Système intelligent de surveillance du trafic

> **Document historique : audit du commit `37d0bec`** ; contenu inchangé (seul ce bandeau a été ajouté).
> Corrigé ensuite dans `f03f4a9` (voir `RAPPORT_CORRECTIONS.md`, sections 1 et
> 1.8) : I2 (km/h masqués), I3 (zone de congestion configurable, toujours non
> évaluée sur vidéo dense), m1 (onglet Statistiques), m2 (`allowed_directions`),
> m5 (versions de numpy et OpenCV), m8 (nombre de tests), m7 en partie (boutons
> d'export testés). **Toujours ouverts** : I1 (feu non validé sur un vrai feu),
> m3, m4, m6, m9 et les limites de validation réelle (`README.md`, section 11).
> Travaux postérieurs à `f03f4a9` : `RAPPORT_CORRECTIONS.md`, sections 7 à 11.

- **Objet** : commit `37d0bec30f0e8b27e240b7e012d9fd9d06d1e22a`, branche `feature/violations-ui`.
- **Date** : 23/12/2026.
- **Référentiel** : cahier des charges v1.0 du 29/10/2026.

**Méthode.** L'audit s'est fait en lecture seule ; ce fichier est le seul créé
dans le projet. L'état exact du commit a été extrait avec `git archive` dans un
dossier temporaire hors du projet, avec en plus la vidéo de démonstration non
versionnée. Tous les tests et toutes les exécutions ont eu lieu dans cette
copie, avec l'interpréteur du `.venv` du projet (Python 3.12.3, torch
2.8.0+cu128, ultralytics 8.4.197, GPU RTX 4060).

J'ai relu le code source lui-même, sans me fier à `RAPPORT_FINAL.md`. J'ai
aussi exécuté des sondes ciblées sur les cas limites.

---

## 1. Verdict général

### PRÊT AVEC RÉSERVES

La chaîne complète fonctionne avec le vrai modèle, sur GPU et sur une vraie
vidéo : détection, suivi, comptage, vitesse, feu, infractions, SQLite,
statistiques, CSV et interface. Je l'ai vérifiée de façon indépendante. Je n'ai
trouvé aucun défaut bloquant.

Il y a quatre réserves :
1. **La détection du feu par HSV n'a jamais été évaluée sur une vidéo réelle.**
   La règle du feu rouge n'a été démontrée sur une vraie vidéo qu'avec un feu
   **simulé**.
2. **Les km/h de la démonstration reposent sur une calibration approximative non
   vérifiée.** Ils sont pourtant affichés, avec un astérisque, alors que le
   cahier (§7.1) demande de n'afficher la vitesse réelle que si la caméra est
   correctement calibrée.
3. La congestion est calculée sur toute l'image, et non « dans une zone » (§7.3).
   Ses seuils n'ont pas été évalués sur une vidéo dense.
4. Le projet n'a été validé que sur **une seule vraie vidéo** : un parking vu de
   dessus, 30 s, 4 voitures. Ce n'est pas une scène de carrefour.

---

## 2. Tableau des fonctionnalités

Légende : **V** = validée sur données réelles ; **P** = partiellement validée
(logique testée, pas de mesure réelle, ou mesure limitée) ; **N** = non validée
ou absente.

| Réf. | Fonctionnalité | Statut | Preuve observée dans cet audit |
|---|---|---|---|
| F01 | Sélection et aperçu de la vidéo | **V** | interface pilotée avec la vraie vidéo ; aperçu par `_preview` |
| F02 | Détection YOLO + classes | **V** | `best.pt` sur GPU ; 20 images réelles du test (`test_detection_model`) ; mAP du split test mesurée à la session précédente : 0,918 / 0,712. Je ne l'ai pas recalculée, mais `results/eval/metrics_test.json` existe |
| F03 | Suivi (IDs ByteTrack) | **V avec limite** | vidéo réelle : 6 IDs pour 4 voitures, dont 2 changements d'ID à l'entrée du champ |
| F04 | Comptage par catégorie et par sens | **V (1 vidéo)** | 4 voitures, 2 vers le bas et 2 vers le haut. Résultat identique entre `src.main`, `main.py` racine et le test réel ; conforme au contrôle visuel documenté |
| F05 | Vitesse avec calibration | **P** | calcul exact sur données synthétiques (36 km/h) ; sur la vraie vidéo, calibration approximative ; **erreur réelle non mesurée** |
| F06 | Excès de vitesse (limite, marge, confirmation) | **P** | logique testée (8 tests) ; 2 alertes sur la démo avec une limite de **démonstration** de 10 km/h et des vitesses non validées |
| F07 | État du feu | **P** | HSV : 14 tests sur images et vidéo **synthétiques** uniquement. Modes simulé et manuel : validés |
| F08 | Feu rouge (ligne d'arrêt) | **P** | 18 tests de logique ; sur la vraie vidéo, 1 alerte avec un feu **simulé** (id 17). Jamais avec un feu réellement détecté |
| F09 | Historique et captures | **V** | SQLite persistant (relu après fermeture) ; 3 événements avec capture sur la démo |
| F10 | Tableau de bord | **V** | interface pilotée avec le vrai modèle : compteurs, feu, congestion, alertes |
| F11 | Graphiques par catégorie et par période | **V** | onglet Statistiques (matplotlib) ; un défaut de sélection, voir m1 |
| F12 | Congestion | **P** | 5 tests synthétiques ; pas de zone configurable ; sur la démo, l'état reste « fluide » |
| F13 | Export CSV | **V** (fonctions) / **P** (boutons) | colonnes testées ; CSV réels dans `docs/exemples_csv` ; boutons de l'interface non pilotés automatiquement (boîtes de dialogue) |
| F14 | Sens interdit (optionnel) | **N** | absent |
| F15 | Lecture de plaque (optionnel) | **N** | absent |
| — | Caméra en direct, rapport PDF (optionnels) | **N** | absents |

---

## 3. Cohérence entre les modules des quatre membres

| Interface | Producteur | Consommateur | Constat |
|---|---|---|---|
| `track_frame(frame, confidence)` → `[{class, confidence, bbox, id}]` ou `[]` | M1 `detection.py` | M2 `tracking_count.update` | cohérent : c'est soit toutes les boîtes avec ID, soit liste vide, donc pas de mélange d'IDs dans `_match` |
| `update()` → `{id, class, confidence, bbox, centroid, direction}` + `counted_ids` | M2 | `src/main.py` | cohérent ; `counted_now` calculé par différence, comme dans `pipeline.py` |
| `SpeedEstimator.update(id, point_sol, t)` → km/h ou `None` | M3 | `main.py`, `SpeedLimitChecker` | même point au sol (milieu du bas de la boîte) que dans `pipeline.py` ; `None` géré partout |
| `to_common_format` | M4 `main.py` | `violations`, `statistics` | correspond à l'annexe du cahier (`center`, `speed_kmh`, `timestamp`) + `ground_point`, `frame` |
| `LightReading` (état stabilisé, `since_timestamp`, source) | M4 `traffic_light` | `violations`, interface | calculé sur l'image brute **avant** la règle, pour la même image : bon instant |
| `ViolationEvent.to_dict()` | M4 `violations` | `database.insert_event` | champs alignés avec le schéma SQLite |

**Compatibilité avec le code existant.**
- `test_compatibilite_avec_le_pipeline_existant` compare les colonnes communes
  de `tracks.csv` (`src/main.py`) et de `pipeline.py` : elles sont identiques.
- `main.py` à la racine, exécuté avec `config.json` de l'équipe, fonctionne et
  donne le même comptage.

---

## 4. Règle du feu rouge : analyse du code (`src/violations.py`)

Conditions vérifiées dans le code, toutes nécessaires :
- piste vue du côté d'approche (`_seen_approach`) ;
- trajet du point au sol qui coupe **réellement** le segment, de −1 à +1 :
  test d'intersection standard, extrémités incluses ;
- état **stabilisé** égal à `red` et `state_duration_s ≥ min_red_duration_s` ;
- filtre de sens optionnel ;
- confirmation pendant `confirm_frames` images ;
- un seul événement par ID, renforcé par l'index SQLite unique partiel ;
- feu `unknown` : aucune alerte, franchissement compté comme indéterminé.

Les points exactement sur la ligne (côté 0) ne servent pas de référence, ce qui
est correct.

L'alerte et la capture portent l'**instant du franchissement**, et non celui de
la confirmation. C'est vérifié par test (image 49) et sur la démo (image 330).

**Comportements révélés par les sondes de l'audit.** Ils sont conservateurs,
mais doivent être connus :
- **(S1) Changement d'ID au moment du franchissement : aucune alerte** (faux
  négatif). L'ID 2 n'a jamais été vu du côté d'approche.
- **(S2) La stabilisation HSV retarde l'état rouge** : 4 images avec
  `window=7` et `min_votes=5`. Comme `since_timestamp` est l'instant de la
  stabilisation, il s'y ajoute `min_red_duration_s = 0,5 s`. La tolérance
  effective est donc d'environ 0,5 s + 4 images après le vrai passage au rouge.
- **(S3)** `allowed_directions` existe dans la classe mais **n'est pas
  configurable** : `src/main.py` ne le transmet pas. Le sens est néanmoins pris
  en compte par le côté de franchissement (`crossing_direction` / `after_point`).

---

## 5. Persistance, historique, statistiques, export

- **SQLite** (`src/database.py`) :
  - tables `analyses`, `vehicles`, `events` ;
  - clés étrangères, mode WAL, requêtes paramétrées, aucune injection possible
    (les noms de colonnes des filtres sont figés dans le code) ;
  - une connexion par thread ;
  - événements écrits au fil de l'eau : un arrêt ou une erreur conserve
    l'historique (statuts `stopped` et `error` testés).
- **Champs du §7.4** présents : ID, type, horodatage vidéo, vitesse, catégorie,
  état du feu, capture, niveau de confiance et statut de vérification.
- **Chemins des captures** relatifs à la racine du projet, donc portables.
  Seul `video_path` est stocké tel que saisi.
- **Statistiques** par catégorie, sens, type, période et vitesses : testées.
- **CSV** : UTF-8 avec BOM, colonnes documentées dans le README §7 et vérifiées
  par test.

---

## 6. Interface graphique et lancement

- Tkinter. Le thread d'analyse ne touche aucun widget : il passe par un verrou
  et une file, lues par `after(40 ms)`. Arrêt par `threading.Event`. Fermeture
  avec arrêt puis `join`.
- Erreurs expliquées (`messagebox` + journal `results/logs/app.log`). Vérifié en
  ligne de commande : vidéo absente donne le code de sortie 1 avec message,
  configuration HSV sans ROI donne le code 2 avec message.
- La compatibilité DPI de Windows est activée ; les chemins avec accents
  fonctionnent (sonde S4).
- Pilotage réel dans l'audit : 377 images en 12,1 s, 4 comptées, 3 alertes,
  historique, capture et statistiques affichés.

---

## 7. Les 97 tests : résultats et nature réelle

**Exécution dans l'audit.** `python -m pytest -v -rs` sur la copie du commit :
**97 réussis, 0 échec, 0 ignoré, en 31,8 s.**

| Catégorie | Nb | Fichiers | Ce que cela prouve |
|---|---|---|---|
| **Données et modèle réels** | **3** | `test_detection_model.py` | classes réelles de `best.pt` ; détection sur 20 images réelles ; ByteTrack + comptage sur la vraie vidéo (total 4, sens 2/2) |
| **Intégration de modules réels, données synthétiques** | **11** | `test_main_integration.py` (6), `test_interface.py` (3 tests Tk), `test_pipeline.py` (1), `test_speed_limit::test_chaine_estimateur_puis_comparaison` (1) | enchaînement réel lecture vidéo → suivi → vitesse → feu HSV → règles → SQLite → CSV → interface, mais avec un **faux détecteur** et une vidéo générée |
| **Unitaires, synthétiques** | **83** | tous les autres (dont `test_detection.py` avec un faux YOLO, et `test_config.py`, qui lit aussi les vrais fichiers de configuration) | logique de chaque module |

Points à retenir :
- Aucun test automatisé n'utilise un feu réel. Le seul test « vidéo » du feu
  porte sur une vidéo synthétique.
- Aucun test automatisé ne lance l'interface avec le vrai modèle. Cela a été
  fait manuellement pendant l'audit (pilotage par script).
- `test_tracking_reel_ids_et_comptage` est **ignoré** si la vidéo n'a pas été
  téléchargée. Sur un clone neuf, on obtient donc « 96 passed, 1 skipped ».
- Ce même test vérifie une valeur exacte (4). Elle a été stable sur GPU dans
  toutes les exécutions, mais pourrait varier sur CPU ou avec une autre version
  d'OpenCV ou de PyTorch.
- `pytest.ini` utilise `--capture=sys`, pour contourner un conflit
  Tcl / pytest-capture sous Windows. Le contournement est documenté et ne masque
  aucune assertion.

---

## 8. Dépendances et configuration

- `requirements.txt` : `ultralytics==8.4.197` épinglé ; torch cu128 à installer
  d'abord (documenté). `numpy` et `opencv-python` ne sont **pas épinglés**. Les
  accents dans l'annotation vidéo (« simulé ») dépendent du rendu de texte
  d'OpenCV 5 ; avec OpenCV 4, ils s'afficheraient comme « ? ».
- `config.py` : valeurs par défaut, fusion et validation, avec messages clairs
  (14 tests). `config.json` de l'équipe est inchangé et reste compatible avec
  `main.py` à la racine.
- **Risque de démonstration** : `python -m src.main` lancé **sans** `--config`
  charge `config.json`, dont la calibration (points y ≤ 204, 7,3 × 24,4 m)
  correspond à une autre scène. Appliquée à la vidéo de démonstration, elle
  donnerait des km/h sans signification, simplement marqués « non validés ».
- **Git** : `dataset/` (591 images) et `models/best.pt` sont suivis malgré le
  `.gitignore`. Le §10 du cahier recommande de ne pas pousser les modèles et les
  données lourdes sans vérifier les licences.

---

## 9. Limites dans le README et le rapport

C'est **correct dans l'ensemble**. Sont bien indiqués :
- feu HSV validé sur données synthétiques seulement ;
- feu simulé pendant la démo ;
- calibration approximative ;
- changements d'ID ;
- seuils de congestion non évalués ;
- 4 classes ;
- fine-tuning de `yolo11n.pt` (pas d'entraînement depuis zéro) ;
- risque lié aux plaques visibles sur les captures.

À compléter :
- (a) le test ignoré sur un clone sans vidéo : le README annonce « 97 tests
  réussis » ;
- (b) la congestion calculée sur toute l'image et non sur une zone ;
- (c) les sondes S1 et S2 (faux négatif en cas de changement d'ID, tolérance
  effective au passage au rouge) ;
- (d) le fait que le README §1 qualifie F04 de « validé » sur une seule vidéo
  courte.

---

## 10. Modifications des modules des autres membres

- `git diff b40befd 37d0bec` : seuls `src/congestion.py` (ajout de
  `CongestionMonitor` en fin de fichier, 48 lignes), `requirements.txt` et
  `.gitignore` sont modifiés.
- `detection.py`, `tracking_count.py`, `speed.py`, `pipeline.py`,
  `video_loader.py`, `main.py` racine, `config.json` et les 13 tests existants
  sont **inchangés**. Ces 13 tests passent.
- `src/speed_estimation.py` est un ajout du membre 4 dans le périmètre du
  membre 3 (comparaison avec la limite). Il est signalé dans le code et dans le
  rapport, et reste **à faire valider par le membre 3**. De même pour
  `CongestionMonitor` avec le membre 2.

---

## 11. Problèmes

### Critiques

Aucun défaut bloquant pour une démonstration n'a été trouvé dans le code.

### Importants (non bloquants, à traiter ou à assumer explicitement)

- **I1.** F07 et F08 ne sont pas validés sur une vidéo réelle avec un feu
  visible. C'est une exigence de **priorité haute** du cahier, et le §13 demande
  une vidéo avec un feu visible et une ligne d'arrêt.
- **I2.** Des km/h sont affichés alors que la calibration n'est pas vérifiée,
  ce qui s'écarte du §7.1. L'astérisque et la mention « non validée » atténuent
  l'écart sans le supprimer.
- **I3.** Pas de zone configurable pour la congestion (§7.3, F12).

### Mineurs

- **m1.** L'onglet Statistiques ne sélectionne pas la nouvelle analyse après une
  exécution : la liste déroulante garde l'ancienne valeur (`src/interface.py`,
  lignes 590-591, `if labels and not self.stats_analysis.get()`). Constaté
  pendant l'audit : après l'analyse n°2, l'onglet affichait encore la n°1.
- **m2.** `allowed_directions` n'est pas configurable (S3).
- **m3.** Lancement par défaut sur `config.json`, avec un risque de km/h faux
  sur la vidéo de démonstration (§8).
- **m4.** Les dictionnaires internes `SpeedLimitChecker._streaks` et
  `SpeedEstimator._history` (M3) ne sont pas purgés pour les pistes disparues.
  Ce n'est pas gênant pour des vidéos courtes.
- **m5.** `numpy` et `opencv-python` ne sont pas épinglés (§8).
- **m6.** Le journal d'erreurs existe, mais l'interface ne permet pas de le
  consulter (§5 du cahier : « consulter les journaux d'erreurs »). Il est
  seulement accessible via le dossier de sortie.
- **m7.** Les boutons d'export CSV, l'ouverture du dossier et le marquage
  confirmé/rejeté ne sont pas couverts par un test d'interface. Les fonctions
  sous-jacentes le sont.
- **m8.** Le README annonce 97 tests réussis, alors qu'un clone sans vidéo
  donnera 96 réussis et 1 ignoré.
- **m9.** La ligne de comptage est horizontale uniquement (code du membre 2).

---

## 12. Écarts par rapport au cahier des charges

| Cahier | Exigence | État |
|---|---|---|
| §3.2 / F02 | voitures, motos, bus, camions + autres catégories du modèle | conforme : 4 classes du modèle |
| §7.1 | vitesse réelle affichée seulement si la calibration est correcte | **écart** (I2) |
| §7.2 / F08 | feu + ligne d'arrêt + sens + instant | logique conforme ; **validation réelle absente** (I1) |
| §7.3 / F12 | densité **dans une zone** + vitesse faible pendant une durée | **partiel** (I3) |
| §7.4 / F09 | champs de l'historique | conforme |
| §8 Robustesse | messages clairs : vidéo, modèle, configuration | conforme (vérifié) |
| §8 Précision | évaluation sur des vidéos de test, limites documentées | **partiel** : une seule vidéo réelle, sans feu |
| §9 | Pandas, Matplotlib ou Plotly | Matplotlib utilisé ; Pandas non utilisé (module `csv` standard). Acceptable |
| §10 | arborescence `src/`, `config.py`, `data/`, `results/`, README | conforme ; `speed_estimation.py` présent, `speed.py` conservé |
| §12 | une branche par tâche, Pull Request relue | branche `feature/violations-ui` ; **PR non ouverte** |
| §13 | vidéos : dense, avec feu, deux sens, calibrable | seule la scène « deux sens » est couverte |
| §14 Feu rouge | séquences rouge/vert, franchissement ou non | couvert par tests synthétiques |
| §14 Congestion | vidéo dense puis fluide | **non fait** |
| §16 | résultats de tests, comptage manuel vs automatique, exemples d'alertes, CSV | faits sur une seule vidéo ; rapport final académique et présentation orale à produire par l'équipe |
| F14, F15, PDF, caméra en direct | optionnels | non réalisés |

---

## 13. Points à corriger avant la présentation

Par ordre de priorité :

1. **Obtenir une courte vidéo à caméra fixe avec un feu visible et une ligne
   d'arrêt**, configurer `traffic_light.mode = "hsv"` avec la ROI, puis appliquer
   le protocole du README §10. Taux d'accord HSV sur environ 200 images
   étiquetées ; franchissements comptés à la main contre les alertes. **Sinon**,
   présenter F07 et F08 explicitement comme « logique validée, détection du feu
   expérimentale ».
2. **Vitesse (I2)** : au choix, calibrer une scène avec des distances connues et
   mesurer l'erreur, ou ajouter une option pour masquer les km/h quand
   `calibration_status != "verified"` et l'activer pendant la démo.
3. **Corriger m1** : sélectionner l'analyse la plus récente dans l'onglet
   Statistiques après chaque `refresh_history`.
4. **Toujours lancer la démo avec `--config config.demo.json`** (m3), ou faire
   pointer l'interface par défaut vers une configuration sans calibration.
5. **Mettre à jour le README** : 96 réussis + 1 ignoré sans vidéo ; congestion
   sur toute l'image ; comportements S1 et S2.
6. Faire **relire** `SpeedLimitChecker` par le membre 3 et `CongestionMonitor`
   par le membre 2, puis ouvrir la Pull Request (§12).
7. Facultatif : rendre `allowed_directions` et une zone de congestion
   configurables, et épingler numpy et OpenCV.

---

## 14. Recommandations pour la démonstration devant l'enseignant

1. **Préparer avant la séance** : `.venv` activé, vidéo téléchargée, `results/`
   vidé si l'on veut un historique propre, puis lancer `python -m pytest -q` une
   fois. Environ 30 s, que l'on peut montrer.
2. **Lancer** :
   `python -m src.main --video videos\input\car-detection.mp4 --config config.demo.json`
3. **Ce qu'il faut dire et montrer** :
   - **comptage et sens** : 4 voitures (2 / 2), conforme au contrôle visuel ;
     montrer les deux changements d'ID comme une limite connue ;
   - **feu** : dire clairement que l'état est **simulé** (affiché « simulé »),
     parce que la vidéo ne contient pas de feu. Montrer ensuite le mode
     **manuel** (boutons) pour illustrer la règle à la demande ;
   - **feu rouge** : expliquer les 4 conditions et montrer que l'id 7 franchit
     au vert sans alerte, l'id 17 au rouge avec alerte, et les ids 1 et 11 dans
     le mauvais sens sans alerte ;
   - **vitesses** : préciser « estimations non validées, calibration
     approximative » ; la limite de 10 km/h est un réglage de démonstration ;
   - **arrêt** : relancer, cliquer **Arrêter**, puis montrer le statut
     « stopped » dans l'Historique ;
   - **historique** : capture associée, marquage confirmé/rejeté, export CSV
     ouvert dans Excel (accents corrects) ;
   - **statistiques** : choisir l'analyse dans la liste (à cause de m1),
     période de 10 s, graphiques.
4. **Insister sur le cadre** : toutes les alertes sont **potentielles** et
   doivent être vérifiées par un humain.
5. **Avoir sous la main** :
   - les métriques du modèle sur le split test (P 0,912 ; R 0,847 ;
     mAP50 0,918 ; mAP50-95 0,712 ; motorbike, la classe la plus faible) ;
   - la remarque « affiné à partir de `yolo11n.pt` » ;
   - le protocole de validation sur vidéo réelle (README §10) comme suite du travail.
