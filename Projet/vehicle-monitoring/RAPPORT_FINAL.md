# Rapport final : intégration et partie du membre 4

> **Document historique : état du commit `37d0bec`.** Rédigé avant ce commit
> et inclus dans celui-ci (d'où la mention « rien n'a été commité » ci-dessous).
> Contenu inchangé (seul ce bandeau a été ajouté) : chiffres (97 tests), affichage des km/h et
> colonnes CSV sont ceux de cette date. État actuel : `README.md`. Corrections
> ultérieures : `RAPPORT_CORRECTIONS.md` (commit `f03f4a9`, puis sections 7 à 11).
> Guide de démonstration actuel : `docs/GUIDE_DEMO.md`.

Date : 23/12/2026. Branche Git **locale** `feature/violations-ui`, créée depuis
`main` (b40befd). **Rien n'a été commité ni poussé** : toutes les modifications
sont dans l'arbre de travail, en attente de relecture.

## 1. Résumé

L'application analyse une vidéo enregistrée. Elle détecte les véhicules (YOLO,
`best.pt`), les suit (ByteTrack), les compte par catégorie et par sens, estime
leur vitesse après calibration, détermine l'état du feu, signale les passages
potentiels au feu rouge, les excès de vitesse potentiels et la congestion
prolongée. Elle enregistre tout dans SQLite (historique persistant, captures),
calcule des statistiques, exporte en CSV et propose une interface Tkinter
(tableau de bord, véhicules, historique, statistiques).

La chaîne complète a été **exécutée avec le vrai modèle sur le GPU** et une
vraie vidéo publique. La logique des règles a été validée par des tests
automatisés sur des données synthétiques. **Limite principale :** aucune vidéo
réelle avec un feu visible n'était disponible. La détection HSV du feu n'est
donc validée que sur des images synthétiques, et la démonstration utilise un
feu **simulé**, clairement signalé.

## 2. Fonctionnalités et niveau de validation

| Fonctionnalité | Niveau | Preuve |
|---|---|---|
| Détection YOLO (4 classes) | **Validée** | `tools/evaluate_model.py` sur le split test : P 0,912, R 0,847, mAP50 0,918, mAP50-95 0,712 ; 20 images réelles dans `test_detection_model.py` |
| Exécution GPU | **Validée** | `predictor.device = cuda:0` (RTX 4060), environ 30 img/s détection + suivi + comptage sur 768×432 |
| Suivi ByteTrack (IDs) | **Validé, avec limite** | vidéo de démo : 6 IDs pour 4 voitures (2 changements d'ID à l'entrée du champ) |
| Comptage par catégorie et sens | **Validé** | vidéo de démo : 4 comptées, 2 vers le bas, 2 vers le haut, identique à un contrôle visuel (planche d'une image sur 8) |
| Vitesse (calcul du membre 3) | **Partiellement validée** | calcul exact sur données synthétiques (36 km/h) ; sur la démo, calibration approximative, précision réelle **non mesurée** |
| Comparaison avec la limite, alertes vitesse | **Logique validée** | `test_speed_limit.py` (marge, confirmation, None, une alerte par ID) ; 2 alertes sur la démo (limite 10 km/h de démonstration) |
| État du feu HSV + stabilisation | **Partiellement validé** | 14 tests sur images et vidéo synthétiques ; **non mesuré sur vidéo réelle** |
| Feu simulé (cycle) et manuel | **Validés** | tests unitaires + interface (boutons manuels) |
| Passage potentiel au feu rouge | **Logique validée** | 18 tests (rouge/vert × franchissement/non, transition, tremblement, doublons, sens) ; sur la démo, 1 alerte (id 17) avec feu simulé, vérifiée à la main dans `tracks.csv` : id 7 au vert, ids 1 et 11 en sens inverse, donc aucune alerte pour eux |
| Congestion prolongée | **Logique validée** | `test_congestion_monitor.py` ; pas de vidéo dense pour évaluer les seuils |
| Historique SQLite persistant + captures | **Validé** | `test_database.py` (champs relus après fermeture) ; démo : 3 événements avec capture |
| Statistiques (catégorie, type, période) | **Validées** | `test_statistics.py` ; onglet Statistiques avec graphiques |
| Export CSV | **Validé** | colonnes vérifiées par test ; fichiers réels dans `docs/exemples_csv/` (UTF-8 avec BOM, accents contrôlés octet par octet) |
| Interface : lancer, arrêter, consulter | **Validée** | `test_interface.py` (fenêtre Tk réelle) + pilotage avec le vrai modèle et la vraie vidéo (captures dans `docs/captures/`) |
| Pipeline historique inchangé | **Validé** | `python main.py --video ... --config config.demo.json` donne le même comptage ; `test_compatibilite_avec_le_pipeline_existant` |
| Messages d'erreur clairs | **Validés** | vidéo illisible, modèle absent, ROI hors image, configuration invalide (tests) |

Non réalisé : les options du cahier (OCR de plaques, sens interdit, caméra
temps réel, PDF).

## 3. Fichiers créés

| Fichier | Rôle |
|---|---|
| `config.py` | configuration par défaut, fusion, validation (`ConfigError`) |
| `config.demo.json` | paramètres de la vidéo de démonstration (calibration approximative, feu simulé) |
| `src/traffic_light.py` | feu HSV + stabilisation, cycle simulé, manuel, CLI de diagnostic |
| `src/violations.py` | ligne d'arrêt, règle du feu rouge, enregistrement des alertes vitesse, événement congestion |
| `src/database.py` | historique SQLite (analyses, véhicules, événements) |
| `src/statistics.py` | agrégation par véhicule, statistiques, export CSV |
| `src/interface.py` | interface Tkinter + `AnalysisController` (thread) |
| `src/main.py` | intégration finale `AnalysisSession` + CLI (`--headless`) |
| `src/speed_estimation.py` | nom de fichier prévu par le cahier : réexport de `SpeedEstimator` + `SpeedLimitChecker` (voir §4) |
| `tools/evaluate_model.py` | évaluation mAP de `best.pt` sur une copie d'un split |
| `tests/conftest.py`, `tests/synthetic.py` | configuration des tests ; scène synthétique documentée |
| `tests/test_traffic_light.py`, `test_violations.py`, `test_speed_limit.py`, `test_congestion_monitor.py`, `test_database.py`, `test_statistics.py`, `test_config.py`, `test_main_integration.py`, `test_interface.py`, `test_detection_model.py` | 84 nouveaux tests |
| `pytest.ini` | `--capture=sys` (contournement d'un conflit Tcl/pytest sous Windows, voir §6) |
| `README.md`, `RAPPORT_FINAL.md` | documentation |
| `docs/captures/*.png`, `docs/exemples_csv/*.csv` | captures d'écran et exports réels de la démo |
| `data/.gitkeep`, `results/.gitkeep` | dossiers prévus par le cahier (section 10) |

## 4. Fichiers modifiés

| Fichier | Modification | Justification |
|---|---|---|
| `src/congestion.py` (M2) | **ajout** de la classe `CongestionMonitor` en fin de fichier ; `CongestionEstimator` intact | la règle 7.3 (densité ET vitesse faible pendant une durée) n'existait pas |
| `requirements.txt` | `ultralytics==8.4.197` épinglé, ajout de `pillow` et `matplotlib`, instructions PyTorch CUDA | version qui a produit `best.pt` ; dépendances de l'interface |
| `.gitignore` | ajout de `.venv/`, `.ultralytics/`, `results/*`, `data/*`, `*.db`, `runs/`, `.pytest_cache/` ; BOM UTF-8 retiré | le BOM rendait la première règle (`dataset/`) inopérante |

**Non modifiés** (vérifié avec `git diff`) : `src/detection.py`, `src/tracking_count.py`,
`src/speed.py`, `src/pipeline.py`, `src/video_loader.py`, `main.py`, `config.json`,
les tests existants, le dataset et le modèle.

**Complément au membre 3, à faire relire.** Le cahier attribue au membre 3 la
« comparaison avec la limite » et les « alertes d'excès de vitesse ». Elles
n'existaient pas dans le code. `SpeedLimitChecker` (dans `src/speed_estimation.py`)
est le complément minimal qui consomme les vitesses de `SpeedEstimator` sans les
recalculer. `speed.py` n'a pas été modifié.

## 5. Dépendances installées (uniquement dans `.venv`)

- `torch==2.8.0+cu128` et `torchvision==0.23.0+cu128` (index officiel PyTorch
  cu128) ; `torch.cuda.is_available()` vaut True sur la RTX 4060 Laptop
  (pilote 621.47).
- `ultralytics==8.4.197` (même version que celle qui a créé `best.pt`), `lap 0.5.14`,
  `pytest 9.2.0`, `PyYAML 6.0.5`, plus les dépendances automatiques : `opencv-python 5.1.0.95`,
  `numpy 2.5.5`, `pillow 13.0.0`, `matplotlib 3.11.2`, `polars 2.2.0`, etc.
- Le Python global n'a pas été modifié.

Autres téléchargements :
- `videos/input/car-detection.mp4` : 2,8 Mo, Intel IoT DevKit, CC BY 4.0,
  licence vérifiée avant téléchargement ;
- `Arial.ttf` : 755 Ko, police officielle téléchargée **automatiquement** par
  Ultralytics lors de l'évaluation, stockée dans `.ultralytics/` (dans le projet).

Aucun poids pré-entraîné supplémentaire n'a été téléchargé, et **aucun
entraînement n'a été lancé**.

## 6. Tests exécutés

Commande : `.venv\Scripts\python -m pytest -v`. Résultat : **97 réussis, 0 échoué,
0 ignoré**, exécuté plusieurs fois, de 14 à 56 s.

| Fichier | Tests | Données |
|---|---|---|
| test_config.py | 14 | fichiers de configuration du dépôt + JSON de test |
| test_congestion_monitor.py | 5 | synthétiques |
| test_counting.py (M2, existant) | 5 | synthétiques |
| test_database.py | 5 | synthétiques |
| test_detection.py (M1, existant) | 2 | faux YOLO |
| test_detection_model.py | 3 | **réelles** : `best.pt`, images du test, vidéo de démo |
| test_interface.py | 5 | fenêtre Tk réelle, scène synthétique |
| test_main_integration.py | 6 | scène synthétique |
| test_pipeline.py (M3, existant) | 1 | synthétiques |
| test_speed.py (M3, existant) | 2 | synthétiques |
| test_speed_limit.py | 8 | synthétiques |
| test_statistics.py | 6 | synthétiques |
| test_traffic_light.py | 14 | synthétiques (images et vidéo) |
| test_vehicle_tracker.py (M3, existant) | 3 | synthétiques |
| test_violations.py | 18 | synthétiques |

Les 13 tests existants passent sans modification. Avant l'installation, seuls
11 pouvaient s'exécuter (`test_detection.py` échouait à l'import, faute
d'ultralytics).

**Incident corrigé** : `test_interface_feu_manuel` était parfois ignoré, avec
l'erreur Tk « couldn't read file button.tcl ». La cause a été isolée : la capture
des descripteurs de fichiers par pytest, quand plusieurs fenêtres Tk sont créées
dans le même processus. Le même scénario passe avec `-s`, et hors pytest. La
solution est `--capture=sys` dans `pytest.ini`. Les assertions ne sont pas modifiées.

**Vérifications manuelles réelles**
- Évaluation du modèle sur le split test (55 images, 657 boîtes), résultats dans
  `results/eval/metrics_test.json`. mAP50-95 par classe : bus 0,803 ; car 0,749 ;
  motorbike 0,514 ; truck 0,783.
- Analyse intégrée de la démo, en ligne de commande et dans l'interface : 377
  images en environ 13-15 s (25-29 img/s). Résultat : 4 véhicules comptés, 3
  alertes potentielles.
- Contrôle visuel du comptage et contrôle des franchissements de la ligne
  d'arrêt dans `tracks.csv` (voir §2).
- Captures d'écran des 4 onglets avec le vrai modèle : `docs/captures/`.

## 7. Limites

1. **Feu** : la méthode HSV n'a pas été mesurée sur vidéo réelle, faute de vidéo
   avec un feu visible. Le protocole de mesure est dans le README, §10.
2. **Modèle** : 4 classes (pas de `van` ni de `bicycle` ; `motorbike` au lieu de
   `motorcycle`). `best.pt` est un **fine-tuning de `yolo11n.pt` pré-entraîné**
   (`pretrained=True` dans ses métadonnées), pas un entraînement depuis zéro.
   C'est à signaler si le cours l'exige.
3. **Vitesse** : la calibration de la démo est approximative (largeur d'une
   Prius ≈ 1,76 m ≈ 112 px). Les km/h sont affichés « non validés », et la
   limite de 10 km/h est un paramètre de démonstration.
4. **Suivi** : des changements d'ID sont possibles (2 sur la démo).
5. **Congestion** : seuils non évalués, faute de vidéo dense.
6. **Ligne de comptage** horizontale uniquement (code du membre 2).
7. **Git** : `dataset/` et `models/best.pt` restent suivis par Git malgré le
   `.gitignore`. Je ne les ai pas retirés : c'est une décision d'équipe
   (`git rm --cached`).
8. **Captures** : elles peuvent contenir des plaques. Elles restent en local et
   peuvent être désactivées (`output.save_captures`).

## 8. Commandes

```powershell
.venv\Scripts\activate
python -m pytest -v                                    # 97 tests
python -m src.main --video videos\input\car-detection.mp4 --config config.demo.json   # interface
python -m src.main --video videos\input\car-detection.mp4 --config config.demo.json --headless
python tools\evaluate_model.py --split test            # mAP du modèle
python -m src.traffic_light --video V --roi x1 y1 x2 y2 --csv feu.csv   # diagnostic du feu
python main.py --video V --config config.json          # pipeline historique
```

## 9. Étapes restantes

1. **Obtenir une vidéo à caméra fixe avec un feu visible et une ligne d'arrêt**.
   Configurer `traffic_light.mode = "hsv"`, puis mesurer la fiabilité selon le
   protocole du README (§10).
2. Calibrer la vitesse sur une vidéo avec des repères de distance connus,
   comparer à un chronométrage, puis passer `calibration_status` à `verified`.
3. Tester la congestion sur une vidéo dense et une vidéo fluide.
4. Faire relire `SpeedLimitChecker` par le membre 3 et `CongestionMonitor` par
   le membre 2.
5. Décider en équipe pour les 6 classes et pour l'entraînement « depuis zéro »
   (membre 1).
6. Relire les changements, puis commit et Pull Request de `feature/violations-ui`
   vers `main` (non fait : à faire sur ton autorisation).
