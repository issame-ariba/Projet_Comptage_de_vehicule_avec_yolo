# Système intelligent de surveillance du trafic routier

Prototype universitaire d'analyse de vidéos routières avec YOLO : détection et
classification des véhicules, suivi (ByteTrack), comptage par catégorie et par
sens, estimation de vitesse, état du feu, passages potentiels au feu rouge,
excès de vitesse potentiels, congestion, historique SQLite, statistiques,
export CSV et interface graphique Tkinter.

> **Avertissement.** Toutes les infractions signalées sont des **alertes
> potentielles à vérifier par un humain** (statut « à vérifier »). Le logiciel
> n'émet aucune décision juridique et ne constitue pas un constat officiel.

![Tableau de bord](docs/captures/gui_dashboard.png)

---

## 1. Fonctionnalités

| ID cahier | Fonctionnalité | Module | État (voir `RAPPORT_FINAL.md`) |
|---|---|---|---|
| F01 | Sélection et aperçu d'une vidéo | `src/interface.py` | validé |
| F02 | Détection YOLO (4 classes du modèle) | `src/detection.py` | validé (mAP mesurée) |
| F03 | Suivi avec identifiants (ByteTrack) | `src/detection.py`, `src/tracking_count.py` | validé, limites décrites |
| F04 | Comptage sans doublon par catégorie et par sens | `src/tracking_count.py` | validé (vidéo de démo) |
| F05 | Vitesse par calibration (homographie) | `src/speed.py` | calcul validé sur données synthétiques ; **km/h non validés** (précision réelle non mesurée, masqués à l'écran si calibration non vérifiée) |
| F06 | Excès de vitesse (limite + marge + confirmation) | `src/speed_estimation.py`, `src/violations.py` | logique validée |
| F07 | État du feu : HSV, cycle simulé ou manuel | `src/traffic_light.py` | HSV **expérimental**, testé sur données synthétiques seulement |
| F08 | Passage potentiel au feu rouge (ligne d'arrêt) | `src/violations.py` | logique validée (feu simulé sur la démo) |
| F09 | Historique SQLite + captures | `src/database.py` | validé |
| F10 | Tableau de bord | `src/interface.py` | validé |
| F11 | Graphiques par catégorie et par période | `src/statistics.py`, `src/interface.py` | validé |
| F12 | Congestion prolongée (zone optionnelle) | `src/congestion.py` | logique testée ; **non évaluée sur une vidéo dense** |
| F13 | Export CSV | `src/statistics.py` | validé |

Non réalisés (optionnels du cahier) : OCR de plaques, sens interdit, flux caméra
temps réel, rapport PDF.

## 2. Architecture

```
vehicle-monitoring/
├── config.py                  chargement + validation de la configuration
├── config.json                configuration de l'équipe (ligne, calibration)
├── config.demo.json           configuration de la vidéo de démonstration
├── main.py                    CLI historique du pipeline (membre 3), inchangée
├── src/
│   ├── detection.py           M1  YOLO + ByteTrack (VehicleDetector)
│   ├── tracking_count.py      M2  suivi, IDs, ligne virtuelle, comptage, sens
│   ├── congestion.py          M2  niveau de congestion (+ CongestionMonitor, CongestionZone)
│   ├── speed.py               M3  SpeedEstimator (homographie)
│   ├── speed_estimation.py    M3  réexport + SpeedLimitChecker (limite, alertes)
│   ├── video_loader.py        M3  lecture vidéo
│   ├── pipeline.py            M3  pipeline historique vidéo -> CSV + MP4
│   ├── traffic_light.py       M4  état du feu (HSV / simulé / manuel) + stabilisation
│   ├── violations.py          M4  ligne d'arrêt, feu rouge, enregistrement vitesse
│   ├── database.py            M4  historique SQLite
│   ├── statistics.py          M4  agrégations, statistiques, export CSV
│   ├── interface.py           M4  interface Tkinter
│   └── main.py                M4  intégration finale (AnalysisSession) + CLI
├── tests/                     134 tests pytest (voir section 9)
├── tools/                     pick_points.py, tester_lignes.py, evaluate_model.py
├── models/best.pt             modèle YOLO11n du projet
├── dataset/                   dataset Roboflow (YOLO)
├── docs/captures/             captures d'écran ; docs/exemples_csv/ : exports réels
├── data/  results/            données locales / résultats générés (ignorés par Git)
└── videos/input/              vidéos à analyser (ignorées par Git)
```

Flux d'une image dans `src/main.py` (`AnalysisSession.run`) :

```
read_frames ─► VehicleDetector.track_frame (YOLO + ByteTrack)
            ─► VehicleTrackerCounter.update (IDs, sens, comptage)
            ─► SpeedEstimator.update (km/h ou None) ─► SpeedLimitChecker (alerte)
            ─► feu.update (LightReading stabilisé)
            ─► RedLightViolationDetector / SpeedViolationRecorder / CongestionMonitor
            ─► SQLite (événements + captures) ─► vidéo annotée + tracks.csv
            ─► on_frame(image, état) ─► interface (thread principal via file)
```

Format commun d'un véhicule (annexe du cahier), construit par
`src/main.py:to_common_format` à partir des sorties des membres 2 et 3 :

```json
{"id": 12, "class": "car", "confidence": 0.91, "bbox": [100, 150, 220, 260],
 "center": [160, 205], "ground_point": [160, 260], "direction": "down",
 "speed_kmh": 48.5, "timestamp": 12.4, "frame": 310}
```

`speed_kmh` vaut `null` si la vitesse n'est pas calculable (pas de calibration,
véhicule hors de la zone calibrée ou moins de 0,5 s d'historique).

**Interface** : le thread d'analyse ne touche jamais aux widgets. Il dépose la
dernière image dans un emplacement protégé par un verrou et les alertes dans
une file ; le thread Tk les lit toutes les 40 ms (`after`). L'arrêt passe par
un `threading.Event`.

## 3. Installation (Windows, Python 3.12)

```powershell
git clone <url-du-depot>
cd vehicle-monitoring
py -3.12 -m venv .venv
.venv\Scripts\activate
# 1) PyTorch avec CUDA 12.8 (GPU NVIDIA) — à installer AVANT le reste
pip install torch==2.8.0 torchvision==0.23.0 --index-url https://download.pytorch.org/whl/cu128
#    sans GPU NVIDIA : pip install torch==2.8.0 torchvision==0.23.0
# 2) Dépendances du projet
pip install -r requirements.txt
# 3) Vérification
python -c "import torch; print(torch.__version__, torch.cuda.is_available())"
python -c "from ultralytics import YOLO; print(YOLO('models/best.pt').names)"
```

Attendu : `2.8.0+cu128 True` puis `{0: 'bus', 1: 'car', 2: 'motorbike', 3: 'truck'}`.
Sans l'index cu128, pip installe un PyTorch CPU : l'analyse fonctionne, mais plus
lentement.

### Vidéo de démonstration

Le dépôt ne contient pas de vidéo (fichiers lourds ignorés par Git). La démo
utilise une vidéo publique sous licence CC BY 4.0 (Intel IoT DevKit,
https://github.com/intel-iot-devkit/sample-videos) :

```powershell
mkdir videos\input
curl.exe -L -o videos\input\car-detection.mp4 https://github.com/intel-iot-devkit/sample-videos/raw/master/car-detection.mp4
```

*« car-detection.mp4 » © Intel Corporation, CC BY 4.0.* C'est une vue
zénithale d'un parking : 768×432 px, 12,5 img/s, 30 s. **Aucun feu de
circulation n'y est visible.**

## 4. Lancement

Toujours depuis la racine du projet, environnement activé. **Utiliser
`python -m ...`** : `src/statistics.py` porte le nom d'un module standard, et
`python src/main.py` le masquerait.

| Commande | Effet |
|---|---|
| `python -m src.main` | Interface graphique |
| `python -m src.main --video videos\input\car-detection.mp4 --config config.demo.json` | Interface avec la vidéo pré-sélectionnée |
| `python -m src.main --video V --headless --config config.demo.json` | Analyse sans interface (alertes affichées dans la console) |
| `python -m src.main --video V --headless --show` | Analyse avec fenêtre OpenCV (`q` pour quitter) |
| `python main.py --video V --config config.json` | Pipeline historique du membre 3 (inchangé) |
| `python -m pytest -v` | Tous les tests |
| `python tools\evaluate_model.py --split test` | Évaluation mAP de `best.pt` (copie du split dans `results/eval`) |
| `python tools\pick_points.py V` | Cliquer pour relever des coordonnées (ligne, ROI, calibration) |
| `python -m src.traffic_light --video V --roi x1 y1 x2 y2 --csv feu.csv` | Diagnostic HSV du feu image par image |

Sorties d'une analyse `n` : `results/analysis_000n/annotated.mp4`,
`results/analysis_000n/tracks.csv`, `results/analysis_000n/captures/*.jpg`.
L'historique, conservé après fermeture, se trouve dans `results/traffic_history.db`.
Le journal d'erreurs de l'interface est `results/logs/app.log`.

## 5. Configuration (`config.json`)

Seules `line_y` et `calibration` existaient avant l'intégration ; elles sont
inchangées. Toutes les autres clés sont optionnelles, avec des valeurs par
défaut dans `config.py`, et une erreur de configuration produit un message clair.

| Clé | Rôle | Défaut |
|---|---|---|
| `line_y` | ligne de comptage horizontale (px) | 300 |
| `calibration` | `image_points` (4 coins au sol : haut-gauche, haut-droit, bas-droit, bas-gauche), `width_m`, `length_m` | `null` (pas de vitesse) |
| `speed.calibration_status` | `verified` seulement si la calibration a été mesurée ou contrôlée | `unverified` |
| `speed.show_unverified_kmh` | `false` : km/h **masqués** à l'écran tant que la calibration n'est pas `verified` (mention « calibration non validée ») ; `true` : estimations affichées avec un astérisque | `false` |
| `speed.limit_kmh`, `margin_kmh`, `min_consecutive` | limite, marge, nombre de mesures consécutives au-dessus | 50, 5, 5 |
| `traffic_light.mode` | `off`, `hsv`, `schedule` (cycle simulé), `manual` (boutons de l'interface) | `off` |
| `traffic_light.roi` | `[x1, y1, x2, y2]` du feu (mode `hsv`) | — |
| `traffic_light.s_min`, `v_min`, `min_ratio`, `min_margin` | seuils HSV : saturation, luminosité, part de pixels, dominance | 90, 120, 0.03, 1.5 |
| `traffic_light.window`, `min_votes`, `hold_frames` | stabilisation : fenêtre, votes, maintien si incertain | 7, 5, 15 |
| `traffic_light.cycle`, `offset_s` | cycle simulé `[["green", 10], ["yellow", 3], ["red", 10]]` | — |
| `stop_line.points` | 2 points de la ligne d'arrêt (peut être oblique) | `null` (règle désactivée) |
| `stop_line.crossing_direction` ou `after_point` | côté « franchi » (`down`/`up`/`left`/`right` ou un point au-delà) | `down` |
| `violations.confirm_frames`, `min_red_duration_s` | confirmation après franchissement ; rouge depuis au moins N s | 3, 0.5 |
| `violations.allowed_directions` | sens soumis à la règle du feu rouge : `null` (tous) ou liste parmi `"down"`, `"up"` (sens fournis par le suivi du membre 2, déplacement vertical) | `null` |
| `congestion.low_threshold`, `high_threshold`, `slow_speed_kmh`, `min_duration_s` | seuils de densité, vitesse lente, durée minimale | 5, 12, 10 km/h, 5 s |
| `congestion.zone` | zone de surveillance : polygone d'au moins 3 points `[x, y]` **en pixels de l'image** (pas en proportions), même repère que `line_y` ; un véhicule y est compté si son point au sol (milieu du bas de la boîte) est dedans ou sur le bord ; `null` = toute l'image | `null` |
| `output.*` | dossier, base SQLite, vidéo annotée, captures | `results/` |

## 6. Règles d'infraction (section 7 du cahier)

**Feu rouge.** Une alerte n'est créée que si **toutes** ces conditions sont réunies :
1. le véhicule (ID de suivi) a été vu du côté d'approche ;
2. son point de contact au sol (milieu du bas de la boîte) traverse réellement
   le segment de la ligne d'arrêt, dans le sens configuré ;
3. au moment du franchissement, l'état **stabilisé** du feu est rouge depuis au
   moins `min_red_duration_s` ;
4. le véhicule reste au-delà de la ligne pendant `confirm_frames` images.

Avec un feu inconnu, aucune alerte n'est créée ; le franchissement est compté
comme « indéterminé ». Il y a une seule alerte par ID, sans doublon (contrainte
SQLite unique). La capture correspond à l'image du franchissement.

**Excès de vitesse.** Le calcul de vitesse est celui du membre 3
(`SpeedEstimator`). `SpeedLimitChecker` compare la vitesse à `limit_kmh + margin_kmh`
et exige `min_consecutive` mesures consécutives au-dessus. Une mesure
indisponible remet le compteur à zéro. Une seule alerte par véhicule.

**Affichage des vitesses (règle 7.1).** Tant que `speed.calibration_status` ne
vaut pas `verified`, les km/h sont **masqués** dans la vidéo annotée, les
captures, l'interface (tableaux, alertes, historique, statistiques) et la sortie
console, avec la mention « calibration non validée ». Les calculs du membre 3 ne
changent pas : les valeurs brutes restent dans `tracks.csv`, la base SQLite et
les exports CSV, où elles doivent être lues comme des **estimations non
validées** (la colonne `calibration_status` de chaque export l'indique).

**Alertes d'excès de vitesse sans calibration vérifiée.** Elles restent
produites : la règle et `SpeedLimitChecker` ne sont pas modifiés, et la décision
appartient au membre 3. Elles ne sont **pas présentées comme fiables** :
- l'interface affiche au-dessus des alertes « Excès de vitesse : fondés sur des
  vitesses estimées NON validées… » ;
- la capture porte la mention « exces fonde sur une estimation NON validee » ;
- la console ajoute « excès fondé sur une estimation non validée » ;
- les exports CSV portent `calibration_status = unverified`.

**Congestion.** Le niveau doit être `dense` et la vitesse moyenne inférieure à
`slow_speed_kmh` pendant `min_duration_s`. Sans vitesse disponible, seule la
densité est utilisée, et l'événement l'indique. Si `congestion.zone` est définie,
seuls les véhicules de la zone sont comptés et leur vitesse moyenne utilisée ;
sinon c'est toute l'image. Aucune zone n'est imposée par défaut. Ces seuils
n'ont **pas encore été évalués sur une vidéo dense**.

## 7. Historique et export CSV

Base `results/traffic_history.db`, avec trois tables :
- `analyses` : vidéo, dates, statut `running`/`completed`/`stopped`/`error`,
  paramètres, totaux ;
- `vehicles` : un véhicule par ligne, avec catégorie majoritaire, sens, comptage
  et vitesses dernière/max/médiane ;
- `events` : alertes.

L'onglet **Historique** permet de filtrer par analyse, type, catégorie et statut,
d'afficher la capture, de marquer un événement « confirmé » ou « rejeté », et
d'exporter.

Colonnes documentées (encodage UTF-8 avec BOM, lisible dans Excel) :

| Fichier | Colonnes |
|---|---|
| événements | `analysis_id, event_id, event_type, video_time_s, frame_index, track_id, vehicle_class, speed_kmh, speed_limit_kmh, light_state, confidence, snapshot_path, review_status, calibration_status` |
| véhicules | `analysis_id, track_id, vehicle_class, first_time_s, last_time_s, direction, counted, counted_time_s, last_speed_kmh, max_speed_kmh, median_speed_kmh, n_speed_samples, calibration_status` |
| statistiques | `analysis_id, dimension, key, value` (totaux, par catégorie, par sens, par type, par période, vitesses, et la ligne `vitesse, calibration_status`) |
| `tracks.csv` (par image) | colonnes du pipeline du membre 3 + `light_state`, `calibration_status` |

`calibration_status` vaut :
- `verified` : km/h issus d'une calibration vérifiée ;
- `unverified` : km/h **bruts**, estimations non validées ;
- `absente` : pas de calibration, donc pas de vitesse.

Les valeurs brutes ne sont jamais supprimées. La colonne a été ajoutée en
dernière position pour ne pas décaler les colonnes existantes.

`event_type` vaut `red_light`, `speeding` ou `congestion`. Des exemples réels,
issus de l'analyse de la vidéo de démonstration, sont dans `docs/exemples_csv/`.

## 8. Procédure de démonstration (environ 10 minutes)

1. `python -m pytest -q` : 134 tests réussis, en 25 à 70 s environ (voir section 9).
2. `python -m src.main --video videos\input\car-detection.mp4 --config config.demo.json`
3. **Tableau de bord** : cliquer **Lancer l'analyse**. On voit :
   - la vidéo annotée, avec IDs et catégories ; les km/h sont **masqués**
     (« vitesse masquee : calibration non validee ») car la calibration de la
     démo n'est pas vérifiée ;
   - la ligne de comptage (bleue) et la ligne d'arrêt, colorée selon le feu ;
   - le feu **simulé** (affiché « simulé ») et les compteurs par catégorie et par sens ;
   - les alertes qui apparaissent dans la liste.
4. Relancer, puis cliquer **Arrêter** au milieu : le statut « arrêtée » est
   enregistré dans l'historique.
5. **Véhicules & vitesses** : IDs, sens, comptage ; colonnes de vitesse
   « masquée » avec la calibration de démonstration.
6. **Historique** : sélectionner l'analyse, puis un événement, pour afficher sa
   capture ; le marquer confirmé ou rejeté ; exporter en CSV et ouvrir le fichier.
7. **Statistiques** : période de 10 s, **Afficher** (graphiques), puis export CSV.
8. Pour montrer le mode **manuel**, créer une copie de `config.demo.json` avec
   `"traffic_light": {"mode": "manual"}`. Les boutons ROUGE/ORANGE/VERT
   apparaissent pendant l'analyse.

Résultat attendu sur la vidéo de démonstration (mesuré, voir le rapport) :
4 voitures comptées (2 vers le bas, 2 vers le haut), 1 alerte feu rouge avec un
feu **simulé** (id 17 ; la vidéo ne contient aucun feu) et 2 alertes de vitesse
(ids 7 et 17). La limite de 10 km/h est un réglage de démonstration et les
vitesses ne sont **pas validées en km/h** (calibration approximative).

## 9. Tests

`python -m pytest -v` lance 134 tests (97 au commit `37d0bec` + 37 ajoutés après
l'audit `AUDIT_FINAL.md`). Résultat attendu :
- **134 réussis** lorsque toutes les ressources de test sont présentes ;
- **133 réussis et 1 ignoré** lorsque la vidéo `videos/input/car-detection.mp4`
  est absente (clone neuf sans téléchargement) : `test_tracking_reel_ids_et_comptage`
  est alors ignoré. Au commit de référence, c'était 97 réussis, ou 96 réussis
  et 1 ignoré sans la vidéo.

Les données synthétiques sont signalées dans chaque fichier ;
`tests/synthetic.py` décrit la scène utilisée. Seuls les 3 tests de
`test_detection_model.py` utilisent le vrai modèle et de vraies données.

| Fichier | Contenu |
|---|---|
| `test_detection.py` (M1) | détecteur avec faux YOLO |
| `test_detection_model.py` | **vrai `best.pt`** sur 20 images réelles du test, **vrai ByteTrack** sur la vidéo de démo (comptage 4, sens 2/2) |
| `test_counting.py`, `test_vehicle_tracker.py` (M2) | IDs, ligne, doublons, sens, congestion |
| `test_speed.py` (M3), `test_speed_limit.py` | vitesse, limite, marge, confirmation, vitesses indisponibles |
| `test_congestion_monitor.py` | congestion prolongée |
| `test_traffic_light.py` | rouge, orange, vert, inconnu, ambigu, stabilisation, cycle, manuel, vidéo synthétique |
| `test_violations.py` | séquences rouge/vert × franchissement/non-franchissement, transition, tremblement, doublons, sens |
| `test_database.py`, `test_statistics.py` | champs enregistrés, persistance, filtres, statistiques, colonnes CSV |
| `test_main_integration.py` | chaîne complète, arrêt, erreurs expliquées, compatibilité avec `pipeline.py` |
| `test_interface.py` | contrôleur ; fenêtre Tk réelle : lancer, arrêter, historique, statistiques, sélection après une 2ᵉ analyse, km/h masqués, boutons d'export CSV |
| `test_config.py` | valeurs par défaut, erreurs de configuration, nouvelles clés (`allowed_directions`, `zone`, `show_unverified_kmh`) |
| `test_congestion_zone.py` | zone de congestion : polygone convexe/concave, bord, zone invalide, intégration avec et sans zone |
| `test_speed_display_and_directions.py` | masquage des km/h selon la calibration, mention sur les captures, `calibration_status` dans `tracks.csv`, `allowed_directions` depuis la configuration |

## 10. Valider sur une vidéo réelle (à faire avec une vidéo adaptée)

**Feu (HSV).** Il faut une vidéo à caméra fixe où le feu est visible.
1. Avec `tools/pick_points.py`, relever la ROI qui encadre le feu.
2. `python -m src.traffic_light --video V --roi ... --csv feu.csv`
3. Étiqueter à la main l'état réel sur environ 200 images réparties dans les trois
   couleurs, puis calculer le taux d'accord (états stabilisés) et la part
   d'« inconnu ».
4. Ajuster `s_min`, `v_min` et les plages de teinte si nécessaire.

Ne déclarer le HSV fiable qu'après cette mesure.

**Feu rouge.**
1. Placer la ligne d'arrêt sur le marquage au sol, en mode `hsv`.
2. Relever à la main chaque franchissement (rouge / non rouge).
3. Comparer aux alertes : vrais positifs, faux positifs, oublis.

**Vitesse.**
1. Calibrer avec un rectangle au sol de dimensions connues (marquages, places
   de parking).
2. Chronométrer quelques véhicules sur une distance connue (km/h = m / s × 3,6)
   et comparer.
3. Ne passer `calibration_status` à `verified` qu'après ce contrôle.

**Comptage.** Compter à la main les franchissements de la ligne et rapporter
l'écart en %.

## 11. Limites connues

- **Modèle** : 4 classes (`bus`, `car`, `motorbike`, `truck`), pas 6.
  `best.pt` a été **affiné à partir de `yolo11n.pt` pré-entraîné**
  (`pretrained=True`, 50 époques, dans les métadonnées du fichier), et non
  entraîné depuis zéro. Le jeu d'entraînement est constitué de caméras CCTV de
  Yogyakarta (640×640, avec beaucoup de motos).
- **Suivi** : sur la vidéo de démo, 6 IDs pour 4 voitures (2 changements d'ID à
  l'entrée du champ). Le comptage n'est pas affecté.
- **Feux** : la détection HSV est **expérimentale** et n'a été testée que sur des
  données synthétiques. Aucune vidéo réelle avec un feu visible n'était
  disponible ; le feu de la démonstration est **simulé** (mode `schedule`).
- **Vitesse** : les vitesses ne sont **pas validées en km/h**. La calibration de
  la démo est approximative (largeur d'une voiture ≈ 1,76 m) et la précision
  réelle n'a pas été mesurée faute de référence ; les km/h sont donc masqués à
  l'écran.
- **Franchissement de la ligne d'arrêt : deux cas limites** (sondes de
  `AUDIT_FINAL.md`, comportements prudents qui produisent des oublis, pas de
  fausses alertes) :
  1. si le suivi change l'ID d'un véhicule **au moment même** où il franchit la
     ligne, le nouvel ID n'a jamais été vu du côté d'approche : **aucune alerte**
     (faux négatif) ;
  2. la stabilisation HSV retarde l'état rouge d'environ 4 images
     (`window` 7, `min_votes` 5), puis `min_red_duration_s` (0,5 s) s'ajoute
     à partir de l'état stabilisé : un véhicule qui franchit dans les
     ≈ 0,5 s + 4 images après le vrai passage au rouge n'est **pas** signalé.
- **Ligne de comptage** : horizontale uniquement (code du membre 2). La ligne
  d'arrêt peut être oblique.
- **Congestion** : seuils non évalués sur une vidéo dense, faute de vidéo ; la
  zone (`congestion.zone`) est optionnelle et testée sur données synthétiques.
- **Confidentialité** : les captures peuvent montrer des plaques. Elles restent
  en local dans `results/` (ignoré par Git) et peuvent être désactivées avec
  `output.save_captures: false`.

## 12. Données et licences

- Dataset : Roboflow Universe « Vehicle Detection v2 » (skripsi-1qzlz), CC BY 4.0.
- Vidéo de démonstration : Intel IoT DevKit sample-videos, CC BY 4.0.
- Ultralytics YOLO : AGPL-3.0.
