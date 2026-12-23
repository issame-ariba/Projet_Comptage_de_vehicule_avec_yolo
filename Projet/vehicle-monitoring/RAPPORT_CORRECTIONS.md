# Rapport de corrections après l'audit final

- **Base** : commit `37d0bec` sur la branche `feature/violations-ui`, branche
  inchangée. Les corrections forment un 2ᵉ commit local, sans push.
- **Référence** : `AUDIT_FINAL.md` (verdict « prêt avec réserves »).
- **État** : 2ᵉ commit local, autorisé par l'équipe. Aucun push.

---

## 1. Problèmes corrigés

### 1.1 Vitesses affichées alors que la calibration n'est pas validée (audit I2, cahier §7.1)

**Problème.** Les km/h s'affichaient, avec un astérisque, alors que la
calibration n'était pas vérifiée.

**Correction.** Une seule règle, `speed_display_allowed(cfg)` dans
`src/main.py`, décide de l'affichage. Les km/h ne s'affichent que dans deux
cas :
- `calibration_status == "verified"` ;
- l'option explicite `speed.show_unverified_kmh: true` est activée. Les valeurs
  sont alors suivies d'un astérisque, comme avant.

Dans tous les autres cas, les vitesses sont masquées, avec la mention
« calibration non validée » ou « masquée », aux endroits suivants :
- vidéo annotée (bandeau du bas : « vitesse masquee : calibration non validee ») ;
- captures d'alerte (2ᵉ ligne de légende) ;
- sortie console du mode sans interface ;
- interface :
  - tableau Véhicules & vitesses ;
  - colonne km/h des alertes ;
  - colonne Vitesse de l'Historique, déterminée par analyse à partir de la
    configuration enregistrée ;
  - texte de l'onglet Statistiques ;
  - note explicative.

**Ce qui ne change pas.**
- `SpeedEstimator` (membre 3) et `SpeedLimitChecker` : aucun calcul n'est
  modifié et la vitesse n'est recalculée nulle part.
- Les valeurs brutes restent dans `tracks.csv`, la base SQLite et les exports
  CSV. Le README précise qu'il s'agit d'estimations non validées.

**Choix assumé.** Les alertes d'excès de vitesse sont toujours produites, sans
modifier le travail du membre 3, mais elles ne sont **pas présentées comme
fiables** (voir 1.8).

### 1.2 Onglet Statistiques resté sur l'ancienne analyse (audit m1, `src/interface.py:590-591`)

**Cause.** La liste n'était initialisée que si elle était vide.
- Après une 2ᵉ analyse, elle restait sur la 1ʳᵉ.
- Son libellé, qui contient le statut, restait figé sur « (running) » et ne
  correspondait plus à aucune entrée de la liste.

**Correction.**
- `refresh_history(select_analysis_id=None)` reconstruit toujours le libellé.
- La sélection suit cet ordre de priorité :
  1. l'analyse demandée ;
  2. sinon, celle déjà choisie si elle existe encore ;
  3. sinon, la plus récente.
- À la fin d'une analyse, `_finish` sélectionne cette analyse et rafraîchit les
  statistiques.

**Test de régression.** `test_statistiques_suivent_la_nouvelle_analyse`.
- Il échoue avec l'ancien code, ce que j'ai vérifié sur une copie où l'ancienne
  logique était remise en place.
- Il passe avec la correction.

### 1.3 Zone de surveillance de la congestion (audit I3, cahier §7.3)

**Ajout.** Une classe `CongestionZone` est ajoutée **à la fin** de
`src/congestion.py`. C'est un ajout pur de 54 lignes : aucune ligne du membre 2
n'est modifiée.
- `CongestionEstimator` et `CongestionMonitor` sont inchangés, ainsi que leur
  API.
- La zone sert uniquement à choisir les véhicules transmis à
  `CongestionMonitor.update`, c'est-à-dire leur nombre et leur vitesse moyenne.

**Configuration.** La clé est `congestion.zone`.
- La valeur est un polygone d'au moins 3 points `[x, y]`, **en pixels de
  l'image** et non en proportions, dans le même repère que `line_y`,
  `stop_line` et la ROI du feu.
- Un véhicule est dans la zone si son point au sol (milieu du bas de la boîte)
  est à l'intérieur ou sur le bord.

**Aucune zone imposée.**
- La valeur par défaut est `null`, c'est-à-dire toute l'image, ce qui est
  l'ancien comportement.
- `config.json` et `config.demo.json` ne sont pas modifiés.

**Validation.**
- Polygone non dégénéré : au moins 3 points et une aire non nulle.
- Les points doivent être dans l'image, sinon l'analyse s'arrête avec un
  message clair.
- La zone est dessinée sur la vidéo et le bandeau indique « Trafic:…(zone) ».

### 1.4 `allowed_directions` configurable (audit m2)

**Ajout.** La clé `violations.allowed_directions` est maintenant transmise à
`RedLightViolationDetector`, dont le paramètre existait déjà.

**Valeurs acceptées.**
- `null` (valeur par défaut, aucun filtre) ;
- une liste non vide, sans doublon, de valeurs parmi `"down"` et `"up"`. Ce sont
  les seuls sens produits par le suivi du membre 2.

**Valeurs refusées**, avec un message clair :
- une chaîne au lieu d'une liste ;
- une liste vide ;
- `"left"` ou `"right"` : le suivi ne les produit jamais, donc ces valeurs
  désactiveraient la règle sans prévenir ;
- un doublon.

Aucune configuration existante n'est modifiée.

### 1.5 Documentation (README)

Le README précise maintenant :
- le nombre de tests :
  - au commit de référence : **97 réussis** avec toutes les ressources, et
    **96 réussis + 1 ignoré** sans la vidéo ;
  - après corrections : **134 réussis** avec toutes les ressources, et
    **133 réussis + 1 ignoré** sans la vidéo. J'ai vérifié les deux cas ;
- la détection HSV du feu est **expérimentale** et n'a été testée que sur des
  données synthétiques ;
- le feu de la démonstration est **simulé** ;
- les vitesses ne sont **pas validées en km/h** et sont masquées à l'écran ;
- la congestion n'a **pas été évaluée sur une vidéo dense** ; la zone est
  optionnelle ;
- les **deux cas limites** de franchissement relevés dans l'audit :
  - un changement d'ID au moment du franchissement donne un faux négatif ;
  - la stabilisation HSV ajoute environ 4 images, plus `min_red_duration_s`,
    avant que le rouge soit pris en compte ;
- les nouvelles clés de configuration, la procédure de démonstration et le
  résultat attendu (vitesses masquées).

### 1.6 Dépendances (audit m5)

Deux versions sont épinglées dans `requirements.txt`, sur celles du `.venv`
testé, sans mise à jour :
- `numpy==2.5.5` ;
- `opencv-python==5.1.0.95`.

La raison est notée dans le fichier : OpenCV 5 est nécessaire pour afficher les
accents dans l'annotation.

**Compatibilité vérifiée.**
- Contraintes d'ultralytics 8.4.197 : `opencv-python>=4.7.0`, `numpy>=1.23.0`.
- `pip check` : « No broken requirements found ».
- `pip install -r requirements.txt --dry-run` dans `.venv` : rien à installer.

Aucune autre version n'est changée.

### 1.7 Correction annexe dans mon module

L'interface annule désormais sa boucle `after()` dans `destroy()`. Les messages
Tk « invalid command name …_poll » ne s'affichent donc plus pendant les tests.
Ces messages existaient déjà au commit de référence et étaient sans conséquence.

### 1.8 Vérifications avant le 2ᵉ commit

**Exports CSV et statut de calibration.**
- *Constat* : aucun export ne permettait de distinguer une vitesse brute d'une
  vitesse issue d'une calibration vérifiée. Le statut n'était que dans la table
  `analyses`.
- *Correction* : colonne `calibration_status` (`verified`, `unverified` ou
  `absente`) ajoutée **en dernière position**, pour ne pas décaler les colonnes
  existantes, dans :
  - les exports CSV des événements et des véhicules ;
  - `tracks.csv`.
- L'export des statistiques reçoit une ligne `vitesse, calibration_status`.
- Les valeurs brutes de km/h sont conservées.
- Les exemples de `docs/exemples_csv/` ont été régénérés à partir de la même
  analyse de démonstration (analyse n°1). Le diff ne porte que sur la nouvelle
  colonne.
- *Fichiers* : `src/statistics.py` (M4 : paramètre optionnel
  `calibration_status` dans `export_events_csv`, `export_vehicles_csv` et
  `summary_rows`), `src/interface.py`, `src/main.py` (`TRACKS_FIELDS`).

**Alertes d'excès de vitesse sans calibration vérifiée.** Elles ne sont plus
présentées comme fiables. Ni `SpeedLimitChecker` (M3) ni la règle d'alerte ne
sont modifiés ; seul l'affichage l'est :
- **interface** : avertissement au-dessus de la liste des alertes, « Excès de
  vitesse : fondés sur des vitesses estimées NON validées (calibration non
  vérifiée). Indicatifs uniquement, non fiables. » ;
- **capture** : 3ᵉ ligne, « exces fonde sur une estimation NON validee
  (calibration non verifiee) » ;
- **console** : « excès fondé sur une estimation non validée » ;
- **CSV** : `calibration_status = unverified`.

La décision de garder ou de désactiver ces alertes appartient au membre 3
(section 6).

**Test instable découvert et corrigé.**
- *Symptôme* : sur la copie du projet sans la vidéo,
  `test_boutons_export_csv_avec_statut_de_calibration` échouait environ une
  fois sur deux (délai dépassé), avec des avertissements « main thread is not
  in main loop ».
- *Cause* : des objets Tk des fenêtres des tests précédents étaient libérés par
  le ramasse-miettes **dans le thread d'analyse**. Hors `mainloop()`, Tkinter y
  attend environ 1 s par objet, ce qui ralentissait l'analyse au-delà du délai.
- *Portée* : c'est un artefact des tests (`update()` au lieu de `mainloop()`),
  pas un défaut de l'application.
- *Correction* : `gc.collect()` dans le thread principal après chaque fenêtre
  détruite, dans la fixture de `tests/test_interface.py`. Aucune assertion
  existante n'est modifiée.
- *Vérification* : 6 exécutions sur la copie sans vidéo et 5 dans le projet,
  avec `-W error::pytest.PytestUnraisableExceptionWarning` : toutes réussies.

---

## 2. Fichiers modifiés

| Fichier | Propriétaire | Nature |
|---|---|---|
| `config.py` | M4 | 3 clés optionnelles (`speed.show_unverified_kmh`, `violations.allowed_directions`, `congestion.zone`) et leur validation |
| `src/main.py` | M4 | `speed_display_allowed`, masquage des km/h (annotation, captures, console), zone de congestion, transmission de `allowed_directions`, contrôle de la zone par rapport à l'image. `annotate` et `capture_image` reçoivent des arguments **optionnels** dont les valeurs par défaut gardent l'ancien comportement |
| `src/interface.py` | M4 | masquage des km/h, avertissement sur les excès de vitesse, correction de l'onglet Statistiques, `calibration_status` dans les exports, `destroy()` |
| `src/statistics.py` | M4 | colonne `calibration_status` dans les exports (paramètre optionnel) |
| `docs/exemples_csv/*.csv` (3) | M4 | régénérés avec la colonne `calibration_status` (mêmes données, analyse n°1) |
| `src/congestion.py` | **M2** | **ajout** de `CongestionZone` en fin de fichier ; rien n'est supprimé ni modifié |
| `requirements.txt` | commun | épinglage de numpy et d'opencv-python |
| `README.md` | M4 | sections 1, 2, 5, 6, 8, 9 et 11 |
| `tests/test_config.py` | M4 | 11 tests ajoutés en fin de fichier |
| `tests/test_interface.py` | M4 | 3 tests ajoutés en fin de fichier ; `gc.collect()` dans la fixture (stabilité) |
| `tests/test_statistics.py` | M4 | 1 test ajouté en fin de fichier |
| `tests/test_congestion_zone.py` | M4 | nouveau, 9 tests |
| `tests/test_speed_display_and_directions.py` | M4 | nouveau, 13 tests |
| `AUDIT_FINAL.md` | M4 | audit indépendant (inchangé depuis sa rédaction) |
| `RAPPORT_CORRECTIONS.md` | M4 | ce rapport |

**Fichiers non modifiés** (contrôlé avec `git diff 37d0bec`, résultat vide) :
- code des autres membres : `src/detection.py`, `src/tracking_count.py`,
  `src/speed.py`, `src/pipeline.py`, `src/video_loader.py` ;
- point d'entrée et configurations : `main.py` (racine), `config.json`,
  `config.demo.json` ;
- tests existants des membres 1 à 3 ;
- modèle et dataset.

Les autres modules du membre 4 (`traffic_light.py`, `violations.py`,
`database.py`, `speed_estimation.py`) ne sont pas modifiés non plus. `RAPPORT_FINAL.md` est laissé tel quel : il décrit l'état du commit
`37d0bec`.

---

## 3. Tests exécutés et résultats

Tous les tests ont été lancés avec le `.venv` du projet (Python 3.12.3,
torch 2.8.0+cu128, ultralytics 8.4.197, RTX 4060).

| # | Vérification | Résultat |
|---|---|---|
| 1 | Suite pytest complète | **134 réussis, 0 échec, 0 ignoré** (5 exécutions de suite) |
| 2 | Comparaison avec les 97 tests de référence | les 97 tests du commit `37d0bec` sont toujours présents et réussis. Aucune assertion existante n'est modifiée ; 37 tests sont nouveaux. Il y en avait 130 au premier rapport, et 4 ont été ajoutés avec les vérifications de la section 1.8 |
| 2b | Copie du projet **sans la vidéo** (dans le scratchpad, rien n'est supprimé dans le projet) | **133 réussis, 1 ignoré** (`test_tracking_reel_ids_et_comptage`, « vidéo de démonstration absente »), 6 exécutions |
| 3 | Test de régression de l'onglet Statistiques | échoue avec l'ancienne logique, réussit avec la correction |
| 4 | Modèle YOLO sur GPU | `torch.cuda.is_available()` vaut True ; `predictor.device` vaut `cuda:0` (44 Mo alloués) |
| 5 | Comptage sur la vidéo de démonstration (`--headless --config config.demo.json`) | **identique à la référence** : 377 images, total 4, `car` 4, 2 vers le bas et 2 vers le haut. Les 3 mêmes alertes (vitesse id 7 à 16,80 s ; feu rouge simulé id 17 à 26,40 s ; vitesse id 17 à 26,56 s), avec la vitesse affichée « masquée (calibration non validée) » |
| 6 | Modules des membres 1, 2 et 3 | leurs tests (`test_detection`, `test_counting`, `test_vehicle_tracker`, `test_speed`, `test_pipeline`, `test_congestion_monitor`, `test_detection_model`) : **21 réussis**. `python main.py --video videos/input/car-detection.mp4` (point d'entrée d'origine de l'équipe, `config.json`) : total 4, 2 vers le bas et 2 vers le haut, comme avant |
| 7 | `python -m src.main --video videos/input/car-detection.mp4 --config config.demo.json` | l'interface démarre ; le processus est resté actif 12 s sans erreur sur stderr, puis je l'ai arrêté |
| 7b | Interface pilotée par script avec le **vrai modèle**, deux analyses de suite | analyse n°3 puis n°4 terminées (4 véhicules chacune). L'onglet Statistiques suit l'analyse n°3 puis n°4 ; vitesses « masquée » dans les alertes et les véhicules ; note « Calibration non validée : vitesses en km/h masquées… » |
| 7c | Contrôle visuel | sur une image annotée et sur une capture, aucun km/h n'apparaît et la mention de masquage est présente |

**Effet de bord local.** Ces exécutions ont créé les analyses n°2 à n°4 dans
`results/`, un dossier ignoré par Git : base `traffic_history.db` et dossiers
`analysis_0002` à `analysis_0004`.

---

## 4. Régressions

Aucune régression détectée.

**Changement de comportement voulu.** Avec une calibration non vérifiée, les
km/h ne s'affichent plus à l'écran. Cela concerne la démonstration. Pour
retrouver l'ancien affichage avec astérisque, il faut mettre
`"speed": {"show_unverified_kmh": true}` dans la configuration.

---

## 5. Points qui restent non validés

- **Feu HSV** : jamais évalué sur une vidéo réelle avec un feu visible. La règle
  du feu rouge n'a été démontrée sur une vraie vidéo qu'avec un feu **simulé**.
  C'est la réserve principale de l'audit, et elle reste entière.
- **Vitesse** : précision réelle en km/h non mesurée et calibration de la démo
  approximative. Le masquage évite de présenter ces valeurs comme fiables, mais
  ne les valide pas.
- **Congestion** : seuils et zone testés uniquement sur données synthétiques ;
  aucune vidéo dense n'est disponible.
- **Une seule vidéo réelle** (parking vu de dessus, 30 s, 4 voitures) : le
  comptage n'est validé que sur cette vidéo.
- **Cas limites de franchissement** : documentés, non corrigés. Ce sont des
  comportements prudents.
- **Autres points de l'audit, non traités ici** :
  - pas de visionneuse du journal dans l'interface ;
  - boutons de marquage confirmé/rejeté et d'ouverture du dossier non pilotés
    par un test automatique. Les boutons d'export, eux, sont maintenant testés ;
  - dataset et `best.pt` toujours suivis par Git ;
  - Pull Request à ouvrir.

---

## 6. Points à faire valider par les membres 2 et 3

**Membre 2 (`src/congestion.py`)**
- Ajout de la classe `CongestionZone` en fin de fichier (54 lignes). Les
  classes `CongestionEstimator` et `CongestionMonitor` ne sont pas modifiées.
- Dans `src/main.py`, quand `congestion.zone` est définie, `CongestionMonitor`
  reçoit le **nombre de véhicules dans la zone** et leur **vitesse moyenne**, au
  lieu de ceux de toute l'image. Le test d'appartenance porte sur le **point au
  sol**, et non sur le centroïde utilisé pour la ligne de comptage.
- À valider : ce choix de point, et le format de la zone en pixels.
- `allowed_directions` n'accepte que les sens produits par
  `VehicleTrackerCounter`, c'est-à-dire `"down"` et `"up"`. Si le membre 2
  ajoute un jour d'autres sens, il faudra élargir `TRACK_DIRECTIONS` dans
  `config.py`.

**Membre 3 (vitesse)**
- `speed.py` est inchangé et aucune vitesse n'est recalculée ;
  `SpeedLimitChecker` (dans `speed_estimation.py`) est inchangé.
- Nouvelle règle d'**affichage** : km/h masqués tant que
  `calibration_status != "verified"`, sauf si `show_unverified_kmh: true`.
- Indication ajoutée **à l'affichage seulement** : avec une calibration non
  vérifiée, les excès de vitesse sont signalés comme « fondés sur une
  estimation NON validée » (interface, capture, console). Les exports portent
  `calibration_status`.
- À valider :
  - que ce masquage correspond à son intention ;
  - qui déclare une calibration `verified`, et selon quel protocole (README §10) ;
  - **décision qui lui revient** : garder les alertes d'excès de vitesse quand
    la calibration n'est pas validée (comportement actuel, avec
    avertissement), ou les désactiver. Je n'ai rien changé en attendant son
    accord.
- Pour rappel, `SpeedLimitChecker` est déjà signalé comme « à relire par le
  membre 3 ».
