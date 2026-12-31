# Rapport de corrections après l'audit final

> **Portée.** Sections 1 à 6 : corrections du commit `f03f4a9` (après
> `AUDIT_FINAL.md`). Section 7 : corrections **postérieures à `f03f4a9`**, après
> l'audit de compatibilité entre modules (revue simulée des membres 2 et 3). Section 8
> (23/12/2026) : implémentation de I2 et m2, non commitée. Section 9
> (23/12/2026) : assistant documentaire (RAG) et explicabilité, non commités.
> Section 10 (23/12/2026) : excès de vitesse stabilisés et contresens, non commités.
> Section 11 (23/12/2026) : stabilisation finale avant présentation, non commitée.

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


---

## 7. Corrections postérieures à `f03f4a9` (audit de compatibilité entre modules)

L'audit de compatibilité a été fait en lecture seule sur `f03f4a9` ; ses
résultats ont été donnés dans la conversation et ne sont pas dans un fichier
séparé. Il simulait la revue des membres 2 et 3 et a relevé :
- I1 : sens et catégorie qui peuvent différer entre le tableau de bord et les
  statistiques ou les CSV (scénario P2) ;
- I2 : excès de vitesse générés sur des estimations non validées ;
- m1 : astérisque absent avec `show_unverified_kmh: true` ;
- m2 : `allowed_directions` fondé sur le sens du centre ;
- m5 : zones de congestion auto-intersectées ou à coordonnées booléennes
  acceptées ;
- m7 : rapports périmés.

I1, m1, m5 et m7 sont corrigés ici. I2 et m2 sont **analysés mais non
implémentés**, en attente de décision.

### 7.1 I1 : une seule source de vérité pour les comptages

- **Cause.**
  - Le tableau de bord et `analyses.by_*_json` viennent du tracker (membre 2) :
    classe et sens **au franchissement**.
  - `VehicleAggregator` (membre 4), qui alimente la table `vehicles`,
    `vehicules.csv`, `statistiques.csv` et l'onglet Statistiques, prenait la
    **classe majoritaire** et le **dernier sens non nul**.
- **Correction** (`src/statistics.py`, `VehicleAggregator` uniquement).
  - À l'image où le véhicule est compté, l'agrégateur fige `counted_class` et
    `counted_direction`, c'est-à-dire la classe et le sens que le tracker reçoit
    à cette image et ajoute à ses compteurs.
  - Pour un véhicule compté, `vehicle_class` et `direction` valent ces valeurs
    figées. Pour un véhicule non compté, la règle descriptive précédente est
    conservée.
  - `tracking_count.py` n'est pas modifié ; pas de changement de schéma SQLite.
- **Limite.** Les analyses déjà enregistrées gardent l'ancienne règle
  (documenté dans le README).
- **Tests** : `tests/test_counting_consistency.py` (4 tests).
  - Scénario P2 exact, au niveau unitaire et sur toute la chaîne :
    `AnalysisSession` → état du tableau de bord → `analyses` → `vehicles` →
    `vehicules.csv` → `statistiques.csv`.
  - Sens figé malgré un changement après le franchissement ; véhicule non
    compté inchangé.
  - Sur la copie de `f03f4a9`, 3 de ces tests **échouent**. Le 4ᵉ, qui vérifie
    le comportement inchangé, passe.

### 7.2 m1 : affichage cohérent des km/h non vérifiés

- **Règle unique** : `speed_display_mode(cfg)` dans `src/main.py` renvoie
  `masked`, `unverified` ou `verified`.
  - `speed_display_allowed` est conservée et repose maintenant sur cette règle.
  - Aucun calcul de vitesse n'est modifié.
- **Mode `unverified`** (`show_unverified_kmh: true` sans calibration vérifiée) :
  chaque km/h affiché porte « * ».
  - vidéo annotée : déjà le cas ;
  - capture : « 16* km/h » et la ligne « *vitesse estimee NON validee » ;
  - console : `console_speed_text`, « 15.9* (estimation non validée) » ;
  - interface : alertes, véhicules et historique via `fmt_speed` et
    `fmt_speed_mode`, mode d'une analyse enregistrée via `analysis_speed_mode` ;
  - onglet Statistiques : « ESTIMATIONS NON VALIDÉES », valeurs suivies de « * » ;
  - note de l'onglet Véhicules.
- **Comportement par défaut (masquage) et mode `verified`** : inchangés.
- **Tests.**
  - `test_speed_display_and_directions.py` : 14 tests (modes, console, capture
    d'un feu rouge, vidéo annotée, état de session).
  - `test_interface.py` : 2 tests (fenêtre réelle en modes `unverified` et
    `verified`).
  - Sur `f03f4a9`, le cas `unverified` **échoue** et le cas `verified` passe.

### 7.3 m5 : validation des zones de congestion

- **`CongestionZone.validate`.** Dans `src/congestion.py`, seule la classe
  `CongestionZone` (ajout du membre 4) change ; `CongestionEstimator` et
  `CongestionMonitor` sont inchangés.
- **Refus, avec un message qui nomme le point ou le côté en cause :**
  - coordonnées booléennes ;
  - points consécutifs identiques ;
  - points tous alignés ;
  - côtés non consécutifs qui se croisent ou se touchent (nœud papillon,
    contact en un sommet) ;
  - contour qui revient sur lui-même (pointe aplatie) ;
  - aire nulle.
- **Conservé :**
  - polygones concaves ;
  - sommets alignés sans retour en arrière ;
  - règle « point sur le bord = dans la zone ».
- **`config.py`.**
  - `_point` refuse désormais `true` et `false` pour **toutes** les coordonnées :
    zone, ligne d'arrêt, calibration. Aucune configuration existante n'est
    concernée.
  - La zone est validée par la même règle que la classe.
- **Tests** : `test_congestion_zone.py` (15 tests) et `test_config.py`
  (2 tests). Sur `f03f4a9`, 9 de ces tests échouent.

### 7.4 m7 : documentation

- **README.**
  - Nouvelle section « Documents du projet », qui indique quel document décrit
    quel commit.
  - Tableau des fonctionnalités : la colonne d'état renvoie aux limites
    actuelles, et non plus à `RAPPORT_FINAL.md`.
  - Nombre de tests (171, ou 170 + 1 ignoré), les 3 modes d'affichage, la règle
    de catégorie et de sens au franchissement, la validation des zones.
  - Section 11 : la liste explicite de ce qui n'est **pas** validé sur des
    données réelles, plus le suivi et les changements d'ID, `allowed_directions`
    et les alertes de vitesse.
- **`RAPPORT_FINAL.md` et `AUDIT_FINAL.md`** : **bandeau seulement**, qui indique
  le commit décrit et, pour l'audit, ce qui a été corrigé depuis. Le contenu
  historique n'est pas modifié.

### 7.5 Test instable corrigé (préexistant)

- **Test** : `test_controleur_lancement_et_arret`, présent depuis `37d0bec`. Il a
  échoué 2 fois sur 6 passages complets.
- **Cause** : il arrêtait la session factice dès la première image reçue, alors
  que l'événement attendu n'est émis qu'à l'image 2. C'est une course entre
  l'arrêt et l'émission, propre au test.
- **Correction** : attendre que l'image 3 soit publiée avant d'arrêter. Aucune
  assertion n'est modifiée. Ni `AnalysisController` ni la session factice n'ont
  changé.
- **Vérification** : 60 réussites sur 60 sous charge CPU.

### 7.6 Résultats

| Vérification | Résultat |
|---|---|
| Suite complète, `-W error` (avertissements traités comme des erreurs), 3 passages | **171 réussis, 0 échec, 0 ignoré** |
| Copie sans la vidéo, `-W error` | **170 réussis, 1 ignoré** (`test_tracking_reel_ids_et_comptage`, vidéo absente) |
| Copie avec la vidéo, `-W error` | 171 réussis |
| Vidéo de démo, vrai modèle sur GPU, `config.demo.json` | 377 images ; total 4, `car` 4, 2 vers le bas et 2 vers le haut ; identique dans le résumé, `analyses`, `vehicles`, `vehicules.csv` et `statistiques.csv` ; 3 alertes inchangées (vitesse id 7 à 16,80 s, feu rouge **simulé** id 17 à 26,40 s, vitesse id 17 à 26,56 s) ; km/h masqués |
| Vidéo de démo avec `show_unverified_kmh: true` | console « 12.5* (estimation non validée) » ; capture « 16* km/h » avec mention ; vidéo « 16km/h* » avec bandeau « *vitesse non validee » (contrôle visuel) |

La vidéo de démonstration ne contient pas le cas P2 (aucun véhicule ne tremble
après la ligne) : la cohérence obtenue sur cette vidéo ne prouve pas la
correction I1, qui n'est démontrée que par le test synthétique.

### 7.7 En attente de décision (non implémenté)

**I2 : excès de vitesse sans calibration vérifiée** (décision du membre 3).

| Option | Avantages | Risques | Interface / base / CSV |
|---|---|---|---|
| 1. Désactiver si non vérifiée | aucune fausse alerte due à la calibration ; conforme à l'esprit du §7.1 | plus aucune alerte de vitesse dans la démo ni dans aucune scène tant qu'aucune calibration n'est vérifiée ; absence silencieuse si elle n'est pas annoncée | message « alertes de vitesse désactivées (calibration non vérifiée) » ; aucun événement `speeding` ; rien dans les CSV |
| 2. Conserver avec un statut non vérifié (**actuel**) | démonstration complète ; aucune perte ; statut déjà présent dans les CSV (`calibration_status`), l'interface, les captures et la console | les graphiques « événements par type » mélangent alertes fiables et non fiables entre analyses ; risque qu'on ignore l'avertissement | rien à changer, sauf ajouter « (non vérifiés) » aux graphiques et filtres |
| 3. Type distinct `speeding_unverified` | séparation impossible à manquer dans les filtres, graphiques et exports ; l'historique reste juste si la calibration est vérifiée plus tard | changement le plus invasif (libellés, filtres, graphiques, index unique par type, tests, consommateurs des CSV) ; change la sémantique d'un type d'événement | nouveau `event_type` dans la base et les CSV, nouvelle catégorie dans l'interface |

**Recommandation** : garder l'option 2 pour le prototype et ajouter un réglage
explicite de l'option 1 (par exemple `speed.alerts_when_unverified`), dont le
membre 3 choisit la valeur par défaut. Le filtrage se ferait dans `src/main.py`
(création du `SpeedLimitChecker`) : `SpeedLimitChecker` ne change pas et le
contrat avec le membre 3 non plus. L'option 3 n'est utile que si les
historiques de plusieurs calibrations doivent être comparés dans les mêmes
graphiques.

**m2 : sens utilisé par `allowed_directions`** (décision du membre 2 pour le contrat).

- **Constat.** La règle compare `v["direction"]`, c'est-à-dire le sens du
  **centre** fourni par le tracker. Le franchissement, lui, est détecté sur le
  **point au sol**. La sonde P1 a montré un vrai franchissement vers le bas
  écarté (centre qui monte, point au sol qui descend).
- **Solution possible**, entièrement dans `src/violations.py` (membre 4),
  `RedLightViolationDetector.update` :
  - au franchissement, calculer le sens à partir du déplacement du point au sol,
    `point[1] - prev[1]` : `down` s'il est positif, `up` s'il est négatif ;
  - s'il est nul (ligne verticale, mouvement horizontal), revenir à
    `v["direction"]` ;
  - enregistrer les deux sens dans `details` (`direction_ground`,
    `direction_tracker`) pour la traçabilité.
- **Ce que cela ne change pas** : `tracking_count.py`, le format des véhicules
  et les compteurs du membre 2.
- **À ajouter éventuellement** : dans `config.py`, refuser les contradictions
  évidentes, par exemple `crossing_direction: down` avec
  `allowed_directions: ["up"]`.
- **Tests nécessaires :**
  - P1 : boîte qui grandit, alerte attendue avec `["down"]` ;
  - P1 inversé, avec `["up"]` : aucune alerte ;
  - tremblement sur la ligne : pas de double alerte ;
  - ligne verticale : retour au sens du tracker ;
  - intégration `AnalysisSession` avec un faux détecteur à boîte croissante ;
  - non-régression des 18 tests de `test_violations.py`.

### 7.8 Risques restants

- Validation réelle absente : feu HSV, règle du feu rouge sur un vrai feu,
  km/h, congestion (README, section 11).
- `calibration_status: verified` reste **déclaratif**. Il n'est lié ni à la
  vidéo ni à la résolution, et rien ne vérifie que les points de calibration
  sont dans l'image.
- Écart de 0,1 km/h au plus entre le pipeline du membre 3 (point au sol en
  entiers) et l'intégration (en flottants), mesuré sur la vraie vidéo. Le test
  de compatibilité ne le voit pas, car ses boîtes synthétiques sont entières.
  Le choix revient au membre 3.
- La condition « vitesse lente » de la congestion utilise des vitesses non
  validées (choix à faire avec les membres 2 et 3).
- Analyses enregistrées avant I1 : ancienne règle de catégorie et de sens.

---

## 8. Implémentation de I2 et m2 (23/12/2026, non commité)

Base : `f03f4a9` + les corrections de la section 7, toujours non commitées.
Aucun commit ni push. La section 7.7 (analyse avant décision) reste telle
quelle ; cette section décrit ce qui a été réellement fait.

### 8.1 I2 : alertes de vitesse quand la calibration n'est pas vérifiée

La solution retenue combine les options 1 et 3 du tableau 7.7 : un type
distinct par défaut, et une désactivation possible.

- **Nouveau paramètre `speed.unverified_alerts`** (`config.py`, validé) :
  - `"indicative"` (**défaut**) : les alertes du `SpeedLimitChecker` deviennent
    des événements `speeding_indicative`, « Vitesse indicative (calibration non
    validée) » ;
  - `"off"` : pas de `SpeedLimitChecker`, donc aucune alerte de vitesse.
    `SpeedEstimator` reste actif : les estimations restent dans `tracks.csv`,
    la table `vehicles` et les exports.
  - Toute autre valeur est refusée (`ConfigError`).
- **Calibration `verified`** : comportement inchangé, événements `speeding`.
- **Règle de prudence** : avec une calibration non vérifiée, aucun événement
  `speeding` n'est **jamais** produit, quel que soit `show_unverified_kmh`.
- **Membre 3 non modifié** : `SpeedEstimator` et `SpeedLimitChecker` sont
  intacts. Seuls changent la création du checker (`src/main.py`,
  `speed_alert_mode`) et le type passé à `SpeedViolationRecorder` (membre 4).
- **Traçabilité** : `details_json` contient `calibration_status` et
  `alert_basis` (`calibration_verifiee` ou `estimation_non_validee`).
- **Distinction visible partout** :
  - interface : type « Vitesse indicative » dans les alertes, l'historique et
    le filtre ; avertissement propre à chaque mode ;
  - vidéo : boîte orange (rouge = alerte) ;
  - capture : cadre orange et mention « VITESSE INDICATIVE … PAS une infraction » ;
  - console : texte équivalent ;
  - CSV : `event_type` et `calibration_status`.
- **Compatibilité** :
  - `SpeedViolationRecorder()` sans argument produit toujours `speeding` ;
  - la constante `SPEEDING` est inchangée ;
  - l'index unique `(analysis_id, event_type, track_id)` reste valable, car une
    analyse n'utilise qu'un seul type de vitesse ;
  - aucun changement de schéma SQLite.
- **À confirmer par le membre 3** : la valeur par défaut `"indicative"`
  (recommandation 7.7 : la valeur par défaut lui revient).

### 8.2 m2 : sens du franchissement de la ligne d'arrêt

- Nouvelle fonction `crossing_direction(p_prev, p_cur, tracker_direction)`
  dans `src/violations.py` :
  - le sens est celui du **déplacement du point au sol** entre la dernière
    position avant la ligne et la position au franchissement : `down` si y
    augmente, `up` s'il diminue, quand |dy| ≥ |dx| ;
  - sinon (déplacement surtout horizontal, ligne verticale), **repli** sur le
    sens du suivi.
- `RedLightViolationDetector.update` filtre `allowed_directions` sur ce sens. Un
  sens indéterminé avec un filtre actif donne **aucune** alerte (prudence).
- `details` contient `direction`, `direction_source`, `direction_ground` et
  `direction_tracker`.
- **Configuration contradictoire refusée** : une ligne d'arrêt plutôt
  horizontale, avec `crossing_direction` `up`/`down` exclu de
  `allowed_directions`, ne pourrait jamais produire d'alerte. Elle est rejetée
  avec un message « Configuration contradictoire ». Les lignes verticales et
  `after_point` ne sont pas concernées.
- **Inchangé** : `tracking_count.py`, le format des véhicules et les compteurs du
  membre 2. Sans `allowed_directions` (défaut `null`), la règle se comporte
  comme avant.

### 8.3 Tests existants modifiés (volontairement, avec la même exigence)

| Test | Avant | Après | Raison |
|---|---|---|---|
| `test_main_integration.py::test_chaine_complete_evenements_historique_exports` | `("speeding", 2)` | `("speeding_indicative", 2)` | scène synthétique en calibration `unverified` (I2) |
| `test_interface.py::test_interface_lancer_consulter_historique_statistiques` | « Excès de vitesse » | « Vitesse indicative » | idem |
| `test_interface.py::test_km_h_masques_si_calibration_non_validee` | note « NON validées », type « Excès de vitesse » | note « PAS des excès de vitesse », type « Vitesse indicative » | idem |
| `test_speed_display_and_directions.py::test_calibration_non_validee_km_h_masques_mais_calculs_conserves` | recherche `speeding` | recherche `speeding_indicative` | idem |
| `test_speed_display_and_directions.py::test_allowed_directions_depuis_la_configuration[up]` | 0 alerte | `ConfigError` « contradictoire » | config désormais refusée (m2) |
| `test_violations.py::test_filtre_de_direction` | `direction=None` → 0 alerte | `direction=None` → 1 alerte (le point au sol descend) ; ajouts : filtre opposé → 0, sens indéterminé → 0 | m2 |

Aucun test supprimé, aucun `skip` ni `xfail` ajouté. Les seuls `skip` ajoutés
sont la garde « pas d'affichage » déjà utilisée par les tests Tk existants.

**Nouveau fichier** `tests/test_speed_alerts_and_direction.py`, 30 tests sur
données synthétiques :
- politique I2 ;
- valeur par défaut et validation ;
- chaîne complète vérifiée / indicative / off (SQLite, `details_json`,
  `tracks.csv`, export CSV) ;
- console, capture (couleur du cadre), interface (libellés, avertissements,
  historique) ;
- m2 : boîte qui grandit avec `["down"]` et `["up"]`, tremblement sur la ligne,
  boîte presque immobile, ligne verticale et repli, intégration
  `AnalysisSession`, configuration contradictoire.

**Contre-épreuve**, sur copie de travail, sans toucher au projet :
- m2 annulé : 7 tests échouent ;
- I2 annulé : 5 tests échouent.

### 8.4 Test en échec dans les copies de vérification : cause et correction

- **Symptôme** : 201 réussis dans le projet, mais 1 échec dans les copies de
  vérification (avec et sans vidéo) :
  `test_detection_model.py::test_detection_sur_images_reelles_du_jeu_de_test`,
  `assert len(TEST_IMAGES) >= 20` → `assert 0 >= 20`.
- **Cause** : les copies avaient été créées avec `models/best.pt` mais **sans**
  `dataset/test/images`. Le test n'est ignoré que si le modèle est absent ; il a
  donc échoué sur une copie incomplète. Ce n'est **ni une régression**, ni un
  problème du code I2/m2 : c'est un défaut de la procédure de vérification.
- **Correction** : les 55 images de `dataset/test` ont été copiées dans les
  copies de vérification (données lues, non modifiées). Le test est inchangé,
  sans `skip` ajouté. Le README (section 9) signale cette dépendance.

### 8.5 Résultats

- **Projet**, `pytest -q -W error`, 3 exécutions : **201 réussis**.
- **Copie avec vidéo et modèle**, 2 exécutions : **201 réussis**.
- **Copie sans vidéo**, 2 exécutions : **200 réussis, 1 ignoré**
  (`test_tracking_reel_ids_et_comptage`, vidéo absente).
- **Exécution réelle** : vrai `best.pt`, GPU, vidéo de démo, `config.demo.json`,
  sur une copie de travail.
  - Configurations testées :
    - par défaut ;
    - `unverified_alerts: "off"` ;
    - `allowed_directions: ["down"]`.
  - Dans les 3 cas :
    - 377 images, **4 voitures, 2 vers le bas / 2 vers le haut**, comme avant ;
    - feu rouge **simulé** (mode `schedule`) : ID 17 à 26,40 s, sens `down`
      (point au sol, comme le suivi).
  - Défaut et `["down"]` : `speeding_indicative` pour l'ID 7 (16,80 s) et
    l'ID 17 (26,56 s) ; aucun `speeding`.
  - `off` : aucun événement de vitesse ; estimations présentes pour 5 véhicules
    sur 6 et dans 117 lignes sur 155 de `tracks.csv`.
  - Base, captures (cadre orange, mention), vidéo annotée (ID 7 en orange) et
    export CSV des événements sont cohérents.
- **Interface Tk réelle** (vrai modèle), modes `indicative` et `off` :
  - 4 véhicules comptés ;
  - alertes « Vitesse indicative » / « Feu rouge » ;
  - avertissement adapté ;
  - historique avec les libellés distincts ;
  - filtre proposant « Vitesse indicative (calibration non validée) ».
- **Intégrité** :
  - `git diff --check` sans erreur ;
  - modules des membres 1 à 3 identiques à `37d0bec` (`detection.py`,
    `tracking_count.py`, `speed.py`, `speed_estimation.py`, `pipeline.py`,
    `video_loader.py`) ;
  - dans `src/congestion.py`, seule `CongestionZone` (ajoutée par le membre 4)
    a changé (section 7.3) ;
  - pas de `.env`.

### 8.6 Limites restantes

- **Feu rouge** : jamais validé sur un vrai feu. La vidéo de démo n'en contient
  pas ; le feu est simulé. Le sens m2 n'a été observé sur une vraie vidéo que
  dans le cas où point au sol et suivi concordent. Le cas de la boîte qui
  grandit n'est vérifié que sur des données synthétiques.
- **Repli sur le suivi** : utilisé quand |dy| < |dx|. Pour une ligne d'arrêt
  très oblique, « up »/« down » restent une approximation.
- **Vitesses** : toujours non validées en km/h. Sur la démo, l'ID 7 donne
  probablement une fausse indication (12,5 km/h pour une médiane de 9,8). Elle
  est désormais marquée « indicative » et non « excès ».
- **Statut déclaratif** : `calibration_status: verified` reste déclaratif
  (section 7.8). Une calibration déclarée vérifiée à tort produirait des
  événements `speeding`.
- **Analyses enregistrées avant I2** : leurs alertes non vérifiées restent de
  type `speeding` dans la base (pas de migration).
- **Copies de vérification** : `test_detection_model.py` suppose que modèle et
  images de test sont présents ensemble (section 8.4).

---

## 9. Assistant documentaire (RAG) et explicabilité (23/12/2026, non commité)

Base : `f03f4a9`, plus les sections 7 et 8, toujours non commitées. Aucun
commit ni push. Les modules des membres 1, 2 et 3 ne sont pas modifiés.

### 9.1 Analyse préalable

- **Points d'intégration** :
  - l'historique SQLite (`events.details_json`, `analyses.config_json`) et
    `tracks.csv` contiennent déjà toutes les données nécessaires (classe,
    confiance, boîte, ID, sens, vitesse, origine du feu, direction et sa
    source, statut de calibration) ;
  - aucun changement de schéma ni du pipeline (`src/main.py` inchangé dans
    cette phase).
- **Dépendances** :
  - présentes : numpy, Pillow, torch, requests ;
  - aucune bibliothèque PDF, ni scipy, ni scikit-learn, ni
    sentence-transformers.
  - Seul `pypdf` 6.21.4 (pur Python) a été installé, dans `.venv`
    uniquement, et épinglé dans `requirements.txt`.
- **Sources documentaires** : aucun PDF dans le dossier du projet. Le cahier
  des charges, transmis dans la conversation, n'est pas dans le dépôt. Aucun
  texte réglementaire n'a été fourni : la catégorie « réglementaire » est
  **vide**, et aucune règle n'a été inventée.
- **LLM local** : un Ollama est installé sur la machine, avec les modèles déjà
  présents `bge-m3` (1,16 Go) et `qwen2.5:1.5b` (0,99 Go). Il sert de backend
  **optionnel**. Rien n'a été téléchargé. Par défaut, aucun modèle n'est
  nécessaire.

### 9.2 RAG (`src/rag.py`, `src/assistant.py`, `docs/RAG.md`)

- Manifeste `docs/rag/sources.json` en 3 catégories :
  - `technique` : `README.md`, `docs/RAG.md`, `docs/EXPLICABILITE.md` ;
  - `reglementaire` et `pedagogique` : dossiers vides avec une note `_A_LIRE.txt`.
- Les rapports datés sont exclus de l'index : affirmations périmées, par
  exemple « I2 non implémenté » en 7.7.
- **Chaîne** :
  - extraction PDF page par page (sections repérées par heuristique) ;
  - Markdown par section ;
  - découpage aux frontières de paragraphe, phrase ou mot, avec recouvrement ;
  - métadonnées : fichier, page, section, catégorie ;
  - embeddings TF-IDF (numpy) ou Ollama ;
  - base vectorielle locale (`results/rag_index/`) et recherche cosinus.
- **Réponse** :
  - recherche documentaire par défaut (passages cités, aucune réponse
    rédigée) ;
  - ou LLM local, dont la réponse est refusée si elle est vide, sans citation
    ou cite un passage inexistant.
- **Garde-fous** :
  - « pas d'information suffisante » sans aucune source ;
  - avertissement en l'absence de document réglementaire pour une question
    juridique ;
  - rappel « alerte potentielle ≠ infraction constatée ».
- **Questions sur un événement** : les faits viennent de SQLite et de
  `tracks.csv` (module d'explicabilité), les règles des documents. Pour un
  véhicule sans alerte ou inconnu, aucune règle n'est recherchée.
- **Vérification réelle du mode Ollama** (serveur lancé puis arrêté pour le
  test) :
  - `bge-m3` : questions pertinentes 0,53 à 0,62, hors sujet 0,29 à 0,30,
    d'où le seuil par défaut de 0,45 ;
  - `qwen2.5:1.5b` : sans consigne de format en fin de prompt, il ne citait pas
    ses sources. Une de ses réponses confondait `unverified_alerts` et
    `show_unverified_kmh` ; elle a été refusée par le contrôle des citations.
    Avec la consigne, il cite `[1]`. Une réponse réduite à « [1] » a conduit à
    ajouter le contrôle de réponse vide.

### 9.3 Explicabilité (`src/explainability.py`, `docs/EXPLICABILITE.md`)

- **Nature de chaque information** : observé (YOLO, suivi, feu HSV), calculé,
  paramètre (configuration) ou supposé (calibration non validée, feu simulé ou
  manuel). Une donnée absente est affichée « non enregistré ».
- **Détections et suivis** : classe, confiance, boîte, ID, point au sol, sens,
  déplacement, comptage, vitesse (même règle d'affichage des km/h que le reste
  de l'application). La confiance est explicitement présentée comme **non
  explicative**.
- **Alertes** :
  - vitesse indicative ou potentielle : valeurs, seuil limite + marge,
    mesures consécutives, calibration, conclusion « INDICATIVE, pas une
    infraction confirmée » ;
  - feu rouge : état et origine du feu, durée du rouge, direction et sa source,
    position du point au sol avant et après la ligne (même point de référence
    que le détecteur), paramètres, feu simulé signalé ;
  - congestion.
- **Visualisation** : image brute de la vidéo avec boîtes, IDs, confiance,
  trajectoire du point au sol, ligne d'arrêt et ligne de comptage.
- **Carte d'occlusion** : baisse de confiance d'une détection précise quand
  une case de la boîte est masquée (6 × 6, 37 passages du vrai modèle).
- **EigenCAM étudié puis écarté**, mesuré sur `best.pt` : P3/P4 dominés par
  l'activation globale (84 % et 54 % de variance), P5 trop grossier, carte
  indépendante de la détection. Grad-CAM n'a pas été retenu (gradient à
  travers la NMS).

### 9.4 Interface

- Nouveaux onglets « Assistant RAG » et « Explicabilité »
  (`src/interface_xai.py`), plus un bouton « Expliquer cet événement » dans
  l'Historique.
- Traitements longs (index, question, carte d'occlusion) dans un thread, avec
  une connexion SQLite propre à ce thread ; message explicite si l'assistant
  est occupé.
- Modifications de `src/interface.py` :
  - création des deux onglets ;
  - le bouton de l'Historique ;
  - `_open_path` (logique d'ouverture de fichier extraite de
    `open_output_dir`) ;
  - mise à jour des listes d'analyses ;
  - annulation des tâches à la fermeture ;
  - référence d'image conservée par zone d'affichage.
- Les fonctionnalités existantes sont inchangées : les 10 tests d'interface
  existants passent.

### 9.5 Fichiers

- **Nouveaux** :
  - code : `src/rag.py`, `src/explainability.py`, `src/assistant.py`,
    `src/interface_xai.py` ;
  - documentation : `docs/RAG.md`, `docs/EXPLICABILITE.md`,
    `docs/rag/sources.json` et les trois `docs/rag/*/_A_LIRE.txt` ;
  - tests : `tests/pdf_factory.py`, `tests/test_rag.py`,
    `tests/test_explainability.py`, `tests/test_assistant.py`,
    `tests/test_interface_xai.py`.
- **Modifiés** : `config.py` (section `rag` et sa validation),
  `src/interface.py`, `requirements.txt` (`pypdf==6.21.4`), `README.md`, ce
  rapport.
- Aucun test existant n'a été modifié dans cette phase.

### 9.6 Résultats

- **Projet** (`pytest -q -W error`) : **265 réussis**, dont 64 nouveaux (32 RAG,
  16 explicabilité, 12 assistant, 4 interface).
- **Copie avec vidéo et modèle** : 265 réussis. **Copie sans vidéo** :
  264 réussis, 1 ignoré (`test_tracking_reel_ids_et_comptage`).
- **Exécution réelle**, vrai `best.pt` sur GPU, vidéo de démo, sur une copie :
  - analyse inchangée : 4 voitures, 2 / 2, mêmes 3 alertes ;
  - dans l'interface : index construit (76 passages, technique uniquement) ;
  - la question « Pourquoi le véhicule ID 7 a-t-il reçu une alerte ? » donne
    les faits réels (image 210, confiance 0,891, limite 10 + 2 km/h,
    calibration non validée, conclusion indicative) ;
  - l'explication du feu rouge de l'ID 17 donne la position avant et après la
    ligne (images 329 et 330) et signale le feu **simulé** ;
  - carte d'occlusion réelle de l'ID 7 : base 0,891, baisse maximale 0,806.
- La détection de feu rouge n'est **pas** validée sur un vrai feu : la vidéo
  n'en contient pas, le feu est simulé.

### 9.7 Limites restantes

- **Embeddings TF-IDF** : recherche lexicale, les synonymes ne sont pas
  rapprochés. Le mode `bge-m3` est plus robuste, mais demande Ollama.
- **Corpus** : aucun document réglementaire ni pédagogique livré.
  L'assistant ne peut rien dire du droit tant que l'équipe n'en fournit pas.
- **Mode LLM** : optionnel et vérifié sur peu de questions. Le contrôle porte
  sur les citations, pas sur la fidélité de chaque phrase ; les réponses
  restent marquées « à vérifier ».
- **PDF** : texte uniquement (pas d'OCR) ; les sections sont repérées par
  heuristique.
- **Carte d'occlusion** : expérimentale. Une baisse peut venir d'un
  changement de forme de la boîte, et la carte n'explique pas le raisonnement
  interne du réseau.
- **Explications** : elles reprennent les données enregistrées et n'en
  valident pas l'exactitude. Les événements antérieurs à m2 n'ont pas de
  source de direction (« non enregistré »).

## 10. Excès de vitesse et circulation à contresens (23/12/2026, non commité)

Aucun commit, aucun push, aucun changement de branche. Les fichiers des membres
1 à 3 (`detection.py`, `tracking_count.py`, `speed.py`, `speed_estimation.py`,
`pipeline.py`, `video_loader.py`, `main.py` racine) sont identiques à `37d0bec`.
Aucun test existant n'a été supprimé ni affaibli.

### 10.1 Analyse préalable

- `SpeedEstimator` (membre 3) : vitesse = distance au sol (homographie) sur une
  fenêtre de 1 s ; `None` hors de la zone calibrée ou avant 0,5 s d'historique.
- `SpeedLimitChecker` : alerte après `min_consecutive` mesures consécutives
  au-dessus de limite + marge ; une valeur `None` remet à zéro ; une alerte par ID.
  Une suite de mesures aberrantes consécutives pouvait donc déclencher l'alerte
  (exemple vérifié : avec `min_consecutive = 1`, un seul pic suffit).
- `VehicleTrackerCounter` (membre 2) : `up`/`down` = signe du déplacement
  vertical **instantané du centre** de la boîte. Ce sens ne dit rien du sens
  autorisé d'une voie : il n'est pas utilisé par la nouvelle règle.

### 10.2 Vitesse : stabilisation temporelle (membre 4)

- `SpeedSmoother` (`src/violations.py`) : médiane glissante des
  `speed.smoothing_window` (défaut 5) dernières estimations brutes de chaque ID ;
  médiane produite à partir de `window // 2 + 1` valeurs ; `None` vide
  l'historique. Branché dans `AnalysisSession.run` entre `SpeedEstimator` et
  `SpeedLimitChecker`, **sans modifier** ces deux classes.
- `tracks.csv` garde la valeur brute (`speed_kmh`) et ajoute
  `speed_smoothed_kmh` (dernière colonne). La vidéo affiche la valeur
  stabilisée. Les statistiques par véhicule restent calculées sur les valeurs brutes.
- `SpeedViolationRecorder` ajoute aux `details` : `smoothing_window`,
  `speed_basis`, `raw_speeds_window_kmh` et `raw_speed_kmh`.
- La politique I2 est inchangée : `speeding` seulement avec une calibration
  `verified` ; `speeding_indicative` sinon (ou aucune alerte si
  `unverified_alerts = "off"`) ; aucune vitesse sans calibration.
- Validation : `speed.smoothing_window` doit être un entier ≥ 1 (booléens refusés).

### 10.3 Contresens (`WrongWayDetector`, membre 4)

- Nouvelle section `wrong_way` (défaut `null` = désactivée) : voies
  (`name`, `zone` en pixels, `allowed_direction` nommé ou vecteur) et paramètres
  `min_displacement_px` (20), `window` (5), `min_observations` (5),
  `max_angle_deg` (45), `max_gap_frames` (5) ; validation complète dans `config.py`.
  Les zones utilisent la même règle de polygone que `congestion.zone`, et une
  zone qui dépasse l'image est refusée au démarrage.
- La règle porte sur le point au sol, par ID et par voie :
  - déplacement mesuré sur `window` observations ;
  - en dessous de `min_displacement_px`, aucune conclusion ;
  - angle d'au plus `max_angle_deg` avec le sens interdit ;
  - `min_observations` observations consécutives ;
  - remise à zéro sur changement de voie, mouvement latéral ou dans le bon
    sens, ou absence de plus de `max_gap_frames` images ;
  - un événement par ID.
- Événement `wrong_way` (« Contresens (potentiel) », à vérifier), avec dans les
  `details` :
  - la voie, le sens observé et le sens autorisé (nom et vecteur) ;
  - le déplacement et l'angle ;
  - les observations, la première image à contresens et les paramètres ;
  - le sens du suivi, à titre d'information.
  Capture `wrong_way_<id>_<image>.jpg` : flèche rouge du déplacement, flèche
  cyan du sens autorisé, texte des deux sens.
- `tracking_count.py` n'a pas été modifié.

### 10.4 Interface, statistiques, explicabilité

- **Vidéo annotée :**
  - contresens : boîte rouge épaisse, étiquette « CONTRESENS » et bandeau rouge
    « VEHICULE A CONTRESENS » ;
  - excès vérifié : boîte magenta, étiquette « EXCES » et bandeau magenta ;
  - vitesse indicative : boîte orange, étiquette « indicatif », sans bandeau ;
  - les voies et le sens autorisé sont dessinés ;
  - les étiquettes ne sont plus masquées par les bandeaux.
- **Tableau de bord :**
  - bandeaux rouge (contresens) et magenta (excès) au-dessus de la vidéo ;
  - colonne « Détail » : vitesse et seuil, ou sens observé et autorisé ;
  - lignes colorées par type.
  - Historique : colonne « Détail », type « Contresens (potentiel) » filtrable,
    captures consultables.
- **Statistiques :**
  - rubriques séparées dans l'onglet et dans l'export (`dimension = alertes`) :
    excès vérifiés, vitesses indicatives, contresens, feux rouges, congestions ;
  - l'export CSV des événements ajoute `details_json` (avant
    `calibration_status`, qui reste la dernière colonne).
- **Explicabilité :**
  - `explain_wrong_way_event` : faits observés et calculés, contrôle du
    déplacement à partir de `tracks.csv`, paramètres, hypothèse (« sens autorisé
    saisi par l'opérateur »), règle, conclusion « potentiel » et limites ;
  - l'image explicative montre les voies et les flèches ;
  - l'explication de vitesse indique la fenêtre de lissage et les estimations
    brutes (masquées si la calibration n'est pas validée) ;
  - assistant : requête de règle `wrong_way`.
- **RAG :** l'index est reconstruit avec les nouveaux passages du README et de
  `docs/EXPLICABILITE.md`. Aucune règle réglementaire n'a été ajoutée ni
  inventée : le corpus reste technique.

### 10.5 Fichiers

- Modifiés : `config.py`, `src/violations.py`, `src/main.py`,
  `src/interface.py`, `src/statistics.py`, `src/explainability.py`,
  `src/assistant.py`, `README.md`, `docs/EXPLICABILITE.md`, ce rapport.
- Ajouté : `tests/test_wrong_way_and_speeding.py` (55 tests).

### 10.6 Résultats (exécutés)

- **Tests (`pytest -q -W error`) :**
  - projet : **320 réussis** ;
  - copie neuve avec vidéo : 320 réussis ;
  - copie sans vidéo : 319 réussis, 1 ignoré (`test_tracking_reel_ids_et_comptage`).
- **Tests unitaires et synthétiques :**
  - un pic isolé déclenche une alerte sans lissage, aucune avec (avec le vrai
    `SpeedLimitChecker`) ;
  - un dépassement durable est détecté 2 mesures plus tard ;
  - contresens : cas listés dans le README (section 9).
- **Vidéo de démo (vrai `best.pt`, GPU, sorties dans un dossier temporaire) :**
  - sans voies configurées : 4 voitures, 2 / 2 ; mêmes alertes qu'avant, mais
    décalées de 2 mesures par le lissage :
    - vitesse indicative ID 7 à 16,96 s ;
    - feu rouge ID 17 à 26,40 s (feu **simulé**) ;
    - vitesse indicative ID 17 à 26,72 s.
  - L'ID 7 reste signalé, avec des estimations brutes 12,7 ; 13,3 ; 12,5 ;
    11,7 ; 10,7 km/h : ce n'est pas un pic isolé.
- **Contresens, avec voies définies pour le test** (gauche x < 300 descendante,
  droite montante) :
  - ce découpage a été choisi parce que, dans cette vidéo, les véhicules qui
    descendent restent à x ≈ 126–251 et ceux qui montent à x ≈ 340–428 ;
  - c'est un parking, **sans règle de circulation réelle**.
  - Vidéo d'origine : **0 alerte de contresens**.
  - Même vidéo **inversée dans le temps** (séquence contrôlée, fichier
    temporaire hors du projet) : **4 alertes**, IDs 1, 2, 6 et 13. Ce sont les
    4 véhicules comptés, chacun avec la bonne voie et le bon sens observé et
    autorisé. Les suivis courts, au bord de l'image, ne sont pas signalés.
  - Interface réelle sur cette séquence : bandeaux, détails, historique,
    explication et statistiques vérifiés (captures d'écran).
- **Vitesse avec calibration « verified » :** exécutée seulement pour exercer
  le chemin `speeding`, en forçant le statut dans une configuration
  temporaire. La calibration de la démo reste **approximative** : les km/h
  (8 à 18 km/h environ) ne sont pas validés.

### 10.7 Limites restantes

- **Contresens jamais validé sur une vraie scène de contresens** : aucune vidéo
  disponible. Les vérifications portent sur des trajectoires synthétiques et
  sur une vidéo réelle inversée, avec des voies fictives.
- Le sens autorisé et les zones sont saisis à la main. Le déplacement est en
  pixels, sans correction de perspective, et le seuil dépend de la résolution.
- Une marche arrière prolongée ressemble à un contresens.
- Un changement d'ID remet la confirmation à zéro ; un même véhicule peut être
  signalé deux fois si son ID change après l'alerte.
- La médiane glissante n'élimine pas une erreur durable de calibration ou de
  boîte, et retarde l'alerte de 2 mesures.
- La précision réelle des km/h reste non mesurée : aucune référence (radar,
  GPS, chronométrage).

## 11. Stabilisation finale avant présentation (23/12/2026, non commitée)

Aucun commit, aucun push, aucun changement de branche (`feature/violations-ui`),
aucun reset, rebase ou amend. Les fichiers des membres 1 à 3 sont identiques à
`37d0bec`. Aucune fonctionnalité ni aucun test supprimé ou affaibli. Pas de
nouvelle fonctionnalité : seulement des corrections et des supports de
démonstration.

### 11.1 Vérifications effectuées

- **Git** : 17 fichiers suivis modifiés et 15 fichiers ou dossiers non suivis
  avant cette section (tous issus des sections 7 à 10). Aucun fichier non suivi
  volumineux : le plus gros fait 40 Ko (`src/explainability.py`). Vidéos,
  `results/`, `data/`, `.venv/`, `*.db` et `*.pt` sont ignorés. `models/best.pt`
  (5,5 Mo) et le dataset étaient déjà suivis avant ce travail ; ils ne sont pas
  modifiés.
- **Analyses réelles** (`best.pt`, GPU), lancées deux fois de suite sur la même
  base, comme après une fermeture et un redémarrage :
  - résultats identiques : 377 images, 4 voitures comptées (2 vers le bas,
    2 vers le haut), 3 événements (2 vitesses indicatives, ID 7 et ID 17 ;
    1 feu rouge simulé, ID 17) ;
  - base SQLite : `integrity_check` = ok, analyses n° 1 et n° 2 conservées,
    chaque capture existe.
- **Contresens, séquence contrôlée** (vidéo inversée, voies de test) :
  4 alertes `wrong_way` (ID 1 à 3,76 s, ID 2 à 12,00 s, ID 6 à 13,84 s, ID 13 à
  22,56 s), avec la bonne voie et les bons sens.
- **Explicabilité** : explication texte et image produites pour un événement
  réel de chaque type. Le type `speeding` a été obtenu avec un statut
  `verified` forcé dans une configuration temporaire. Les types couverts :
  - `wrong_way` ;
  - `speeding_indicative` ;
  - `speeding` ;
  - `red_light`.
- **Exports CSV** :
  - événements, véhicules et statistiques exportés pour chaque analyse et
    relus ;
  - `alert_counts` sépare correctement excès vérifiés, vitesses indicatives,
    contresens et feux rouges.
- **Interface réelle**, session pilotée de bout en bout :
  - analyse lancée depuis l'interface ;
  - les 6 onglets ;
  - captures ;
  - revue ;
  - explications des 3 types présents ;
  - explication d'un suivi ;
  - statistiques ;
  - les 3 exports CSV ;
  - « Ouvrir le dossier de sortie » ;
  - question au RAG.

  Puis **nouveau processus** (redémarrage) : les 4 analyses et la revue
  « confirmé » sont retrouvées. `python -m src.main` lancé deux fois : la
  fenêtre « Surveillance intelligente du trafic routier » s'ouvre et répond ;
  aucun processus ne reste après la fermeture.
- **RAG sans Ollama** (TF-IDF, aucun LLM) :
  - index de 93 passages ;
  - réponses extractives citées ;
  - question sur une amende : aucun montant inventé, avertissement « aucun
    document réglementaire indexé ».
- **RAG avec Ollama** (serveur local démarré pour l'essai puis arrêté) :
  - `bge-m3` : passage pertinent en tête pour 10 questions de démonstration
    sur 10. TF-IDF ne place la bonne section en tête que pour une partie
    d'entre elles : par exemple, « Comment fonctionne la détection de
    contresens ? » ramène l'introduction de `docs/RAG.md`.
  - `qwen2.5:1.5b` (LLM par défaut) : réponses souvent sans citation ou avec
    des erreurs de lecture, donc **rejetées par la garde** (passages affichés
    seuls). C'est le comportement prévu.
  - `qwen3:14b` : réponse correctement citée ; « information insuffisante »
    pour l'amende ; 50 à 85 s par question.
  - Le code du RAG n'a pas été modifié. Un essai de racinisation plus large
    n'apportait qu'un gain marginal : il a été écarté.
- **Dépendances** :
  - `pip check` : aucune incompatibilité ;
  - résolution `--dry-run` sur PyPI des 46 paquets du fichier de verrouillage :
    réussie ;
  - torch n'a pas pu être vérifié en ligne (délai réseau dépassé), mais il est
    installé et fonctionne dans le `.venv`.

### 11.2 Problèmes confirmés et corrigés

1. **Revue qui perdait la sélection** (`src/interface.py`, `set_review`) :
   - **symptôme** : après « Marquer confirmé », la liste rechargée n'avait plus
     de sélection ; « Expliquer cet événement » répondait « Sélectionnez
     d'abord un événement » (constaté en session réelle) ;
   - **correction** : la sélection est restaurée après le rechargement ;
   - **test** : `test_revue_conserve_la_selection_pour_expliquer`. Il échoue
     sans la correction (`assert () == ('1',)`) et réussit avec.
2. **Exemples CSV périmés** (`docs/exemples_csv/`) :
   - **symptôme** : `evenements.csv` montrait un `speeding` avec une
     calibration `unverified`, ce qui contredit la règle I2, et n'avait pas la
     colonne `details_json` ;
   - **correction** : les 3 fichiers sont régénérés depuis l'analyse de démo du
     23/12/2026, avec des chemins de capture relatifs et aucun chemin
     personnel.
3. **Captures d'écran périmées** (`docs/captures/`) :
   - **symptôme** : 4 onglets au lieu de 6, et « Excès de vitesse » affiché avec
     une calibration non validée ;
   - **correction** : nouvelles captures prises depuis une copie propre du
     dépôt (chemins relatifs) : tableau de bord, véhicules, historique,
     statistiques. S'y ajoutent contresens, explicabilité et RAG (1 Mo au
     total).
4. **Dépendances non reproductibles** (`requirements.txt`) :
   - **symptôme** : 5 paquets sans version (PyYAML, pytest, lap, pillow,
     matplotlib) ; `requests`, importé par `src/rag.py`, n'était pas déclaré ;
   - **correction** : versions du `.venv` testé épinglées, `requests==2.34.2`
     ajouté, et nouveau `requirements-lock.txt` (instantané complet, torch
     excepté : il s'installe depuis l'index CUDA).
5. **Message Tcl dans la sortie des tests** (« can't invoke "event" command:
   application has been destroyed ») :
   - **cause** : un événement `ttk::ThemeChanged` resté en attente d'une
     fenêtre détruite, exécuté au test suivant. Ce n'est pas un échec de test ;
     c'est un artefact des tests, qui créent plusieurs fenêtres dans un même
     processus ;
   - **correction** : `update_idletasks()` avant `destroy()` dans la fixture de
     `tests/test_interface_xai.py`.

### 11.3 Ajouts pour la démonstration

- `docs/GUIDE_DEMO.md` : le déroulé (détection, suivi, vitesse, vitesse
  indicative, contresens, feu simulé, RAG, explicabilité, historique et
  export), les résultats attendus mesurés et, pour chaque étape, ce qui est
  validé et ce qui reste expérimental.
- `config.demo_contresens.json` : `config.demo.json` plus deux voies **de test**
  (le parking n'a aucun sens réglementaire).
- `tools/inverser_video.py` : crée la séquence contrôlée, c'est-à-dire la vidéo
  lue à l'envers. Elle n'est pas versionnée, car les vidéos sont ignorées par
  Git.
- README : documents, arborescence, installation (fichier de verrouillage),
  commandes, procédure courte qui renvoie au guide, nombre de tests, limites du
  RAG mesurées, et catégorie enregistrée dans une alerte (l'alerte de l'ID 7
  indique « truck » alors que le véhicule est compté « car »). Bandeaux de
  `RAPPORT_FINAL.md` et `AUDIT_FINAL.md` complétés (contenu historique
  inchangé).

### 11.4 Résultats des tests

- Projet : `pytest -q -W error` → **321 réussis** (320 + le test de régression
  11.2-1).
- Copie propre du dépôt (fichiers suivis et non ignorés, sans vidéo) :
  **320 réussis, 1 ignoré** (vidéo de démonstration absente).
- Copie propre avec la vidéo : **321 réussis**.

### 11.5 Limites restantes (inchangées)

Voir `README.md`, section 11, et `docs/GUIDE_DEMO.md` (synthèse) :
- km/h jamais mesurés contre une référence, aucune calibration réelle validée ;
- contresens jamais validé sur une vraie scène ;
- feu HSV seulement sur données synthétiques ;
- congestion non évaluée sur une vidéo dense ;
- suivi et comptage validés sur une seule vidéo ;
- RAG sans document réglementaire, recherche TF-IDF lexicale.

## 12. Vitesse par véhicule, scènes réelles et sélection de scène (24/12/2026, non commité)

Branche `feature/violations-ui`, HEAD `f03f4a9` (aucun commit). Modules des
membres 1 à 3 inchangés depuis `37d0bec` (`detection.py`, `tracking_count.py`,
`speed.py`, `speed_estimation.py`, `pipeline.py`, `video_loader.py`, `main.py`
racine). `best.pt` inchangé, aucun réentraînement. Mesures sur RTX 4060, vrai
modèle `best.pt`.

### 12.1 Vitesse individuelle et alertes de vitesse

- **Constat** : sur la vidéo de démonstration, aucune vitesse n'était visible.
  `config.demo.json` masque les km/h non vérifiés (`show_unverified_kmh` faux,
  conservé tel quel : la démo initiale ne change pas), et l'étiquette ne portait
  ni statut ni limite. Par ailleurs, `SpeedEstimator` ne mesure qu'à l'intérieur
  du quadrilatère de calibration : hors de cette zone, la vitesse est absente.
- **Corrections (membre 4)** :
  - `src/main.py` : 2e ligne d'étiquette par véhicule (`speed_label`,
    `speed_status`) : vitesse stabilisée suivie de `*` si la calibration n'est
    pas vérifiée, et statut « vitesse normale / vitesse indicative / dépassement
    potentiel » ; « vitesse n/d » sans mesure (aucune valeur inventée). Bandeau :
    `Limite[ DEMO]:L km/h(+M)`.
  - `speed.demo_limit` (`config.py`, booléen validé) : la limite est un réglage
    de démonstration ; recopié dans l'événement (`details.demo_limit`).
  - Capture d'une alerte de vitesse : ligne « Limite DEMO 100 km/h + marge 10 =
    seuil 110 km/h ; 5 mesures consécutives au-dessus » (`speed_limit_text`).
  - Interface : bandeau orange « Dépassement potentiel INDICATIF … calibration
    non vérifiée, PAS un excès confirmé » ; détail de l'alerte complété par
    « (limite DEMO L + marge M) ».
  - Explicabilité : « Nature de la limite : limite de DÉMONSTRATION », limite
    correspondante ; la « vitesse estimée au déclenchement » est précisée comme
    la **médiane des mesures consécutives au-dessus du seuil**, et la vitesse
    stabilisée de l'image de l'alerte est ajoutée (lue dans `tracks.csv`).
- **Vérification A40, ID 42** (`configs/autoroute_a40.json`) : alerte
  `speeding_indicative` à 8,93 s (image 268). Le critère exact est le suivant :
  vitesse stabilisée (médiane glissante de 5 estimations brutes, `SpeedSmoother`)
  > 100 + 10 = 110 km/h pendant 5 mesures consécutives (`SpeedLimitChecker`,
  membre 3). La valeur enregistrée, **113,9 km/h**, est la médiane de ces
  5 valeurs stabilisées (code du membre 3). La vitesse stabilisée de la seule
  image 268 vaut **111,9 km/h** (médiane de 113,9 ; 110,7 ; 111,9 ; 111,9 ;
  114,0). Ce n'est pas une incohérence : les deux sont au-dessus du seuil. La
  limite 100 km/h est une valeur de démonstration (panneau illisible) et la
  calibration n'est **pas validée** : l'alerte est indicative. Cohérence
  vérifiée entre la vidéo annotée, la capture, SQLite, l'export CSV et
  l'explication (même ID, image, vitesse, limite et marge, `demo_limit`). Temps
  = image / fps (temps vidéo, 30 fps), pas le temps de traitement. Le lissage
  est tenu par ID ; une seule alerte par ID.
- **Accélération brusque** : absente du cahier des charges (sections 7.1 à 7.4)
  et du README ; non ajoutée.

### 12.2 Contresens : saut de boîte et doubles détections

- **Saut isolé** (fausse alerte réelle sur l'A40, ID 83, avec 5/5) : une boîte
  qui passe d'un véhicule à un autre fausse exactement `window` comparaisons.
  Les configurations de scène utilisent `min_observations` > `window`
  (A40 : 8/5 ; parking inversé : 6/5) ; règle documentée dans `config.py`.
  Les valeurs par défaut (5/5) ne changent pas.
- **Doubles détections (bug confirmé, corrigé)** : sur l'A40 inversée,
  23 alertes pour 23 IDs, mais l'ID 19 est une deuxième boîte sur le camion de
  l'ID 5 (IoU 0,99) et l'ID 94 une deuxième boîte sur l'ID 78 (IoU 1,0), les
  deux étant étiquetés tantôt « car », tantôt « truck ». Il y avait donc
  2 alertes en trop pour le même véhicule. Correction dans `WrongWayDetector`
  (membre 4) : pas de seconde alerte si, à l'image de l'alerte, la boîte
  recouvre celle d'un ID déjà signalé avec IoU ≥ `wrong_way.duplicate_iou`
  (0,8 par défaut, `null` = désactivé) ; l'ID est noté dans `duplicates`.
  Rejeu sur les vraies traces puis pipeline complet : **21 alertes** (19 et 94
  écartés) ; vidéo d'origine : toujours **0**. La paire 163/164 (IoU 0,70) est
  conservée : il s'agit de deux voitures distinctes, vérifié sur l'image.
- **Écart alertes / comptage** (A40 inversée, 24 comptés, 21 alertes) :
  20 véhicules à la fois comptés et signalés. ID 186 : signalé, non compté (la
  vidéo se termine avant la ligne). IDs 32 et 34 : comptés, non signalés ; il
  s'agit d'un même camion détecté deux fois (**double comptage**), point au sol
  au bord bas de l'image, hors de la zone de voie. IDs 95 et 126 : fragments de
  2 images comptés, trop courts pour la règle (5 + 8 observations).
- **Doubles détections ailleurs** : des paires semblables existent sur l'A40
  (comptées deux fois : 12/19 et 173/174), sur Gau et sur Shanghai. Leur cause
  est la suppression des doublons classe par classe du détecteur (membre 1),
  non modifié sans autorisation. Recommandation au membre 1 : suppression des
  doublons toutes classes confondues (`agnostic_nms`), à valider sur le jeu de test.

### 12.3 Scènes réelles et configurations

- **Vidéos** : 5 vidéos Wikimedia Commons et 2 séquences **contrôlées**
  (inversées), décrites dans `docs/VIDEOS_TEST.md`. Licences, auteurs et SHA-1
  ont été relus dans l'API Commons ; les SHA-1 locaux sont identiques. Les
  vidéos ne sont pas versionnées.
- **Configurations** : `configs/autoroute_a40.json`,
  `configs/feu_gau_bischofsheim.json`, `configs/feu_shanghai.json`,
  `configs/rue_munich_sendling.json`, `configs/trafic_dense_cuttack.json`,
  `configs/parking_vitesses.json`. Aucune n'a le statut de calibration
  `verified` ; toute limite associée à une calibration non vérifiée porte
  `demo_limit`.
- **Résultats mesurés** (analyses complètes, sans interruption) :

| Vidéo | Images | IDs | Comptés | Alertes | Remarques |
|---|---|---|---|---|---|
| A40 | 735 | 77 | 25 (17 vers le bas, 8 vers le haut ; 23 car, 2 truck) | 1 vitesse indicative (ID 42) | comptage manuel ≈ 26 à 28 ; véhicules lointains manqués, doubles détections |
| A40 inversée (contrôlée) | 735 | 70 | 24 | 21 contresens, 2 vitesses indicatives (ID 21, ID 143) | 23 contresens avant la correction 12.2 |
| Parking (`config.demo.json`) | 377 | 6 | 4 | 2 vitesses indicatives, 1 feu rouge (simulé) | non-régression : identique à la section 11 |
| Parking (`parking_vitesses`) | 377 | 6 | 4 | les mêmes, avec `demo_limit` | km/h affichés avec `*` |
| Parking inversé (contrôlé) | 377 | 7 | 4 | 4 contresens (3,84 s ; 12,08 s ; 13,92 s ; 22,64 s), 2 vitesses indicatives, 2 feux rouges | |
| Gau-Bischofsheim | 531 | 8 | 2 | aucune | feu : inconnu, jaune à 8,60 s, rouge à 11,57 s ; 3 franchissements pendant l'état inconnu ; aucun au rouge |
| Shanghai | 234 | 18 | 4 | aucune | feu : rouge de 0,16 à 2,28 s, inconnu (caméra mobile), vert à 8,84 s |
| Munich | 751 | 14 | 4 | aucune | caméra à la main (dérive ≈ 270 px) : comptage indicatif |
| Cuttack | 3342 | 120 | 0 | aucune | **échec du détecteur** : 1 à 4 détections sur ≈ 30 véhicules ; congestion **non validée** |

  Pour l'A40 inversée, les IDs et les alertes de vitesse sont ceux de l'analyse
  relancée après la correction 12.2. Cohérence vérifiée sur cette analyse :
  23 événements SQLite, 23 captures existantes, 23 lignes CSV, et une
  explication complète.

### 12.4 Interface : choix de la scène

- **Constat** : le filtre « Parcourir… » ne proposait pas les fichiers `.webm`.
  Aucune association vidéo ↔ configuration n'existait : on pouvait appliquer
  la configuration du parking à une autre scène sans aucun avertissement.
- **Ajouts** : `configs/scenes.json` (8 scènes) et `src/scenes.py` ; liste
  « Scène » qui renseigne la vidéo et la configuration ; vidéo et configuration
  affichées avant le lancement ; scène marquée « [vidéo absente] » avec un
  message explicite ; une vidéo du catalogue choisie à la main reçoit sa
  configuration, avec un message ; configuration non prévue pour la vidéo :
  avertissement et demande de confirmation au lancement ; sélection manuelle
  conservée.
- **Essai réel** (vrai modèle, base temporaire) : scène A40, lancement, bandeau
  indicatif de l'ID 42, puis arrêt (1,4 s). L'historique est rafraîchi. Scène
  Shanghai : analyse complète en 13 s avec `feu_shanghai.json`
  (feu HSV), puis historique et statistiques. Aucune boîte de dialogue.

### 12.5 Lenteur de fin d'analyse (bug confirmé, corrigé)

- **Symptôme** : le test « lancer, arrêter, autre scène » prenait 110 s seul et
  624 s dans son fichier ; on avait mesuré environ 46 s dans `_finish`.
- **Mesures séparées** (copies de bases réelles : `traffic_history.db` du projet,
  6 analyses ; A40 inversée, 25 événements, 70 véhicules ; Cuttack,
  120 véhicules) :
  - requêtes SQLite : moins de 1 ms ;
  - calcul des statistiques : moins de 15 ms ;
  - préparation et insertion des tableaux Tk : moins de 25 ms ;
  - graphiques matplotlib : 0,2 à 0,8 s (le premier appel du processus ajoute
    environ 0,7 s de chargement) ;
  - `_finish` complet : 0,2 à 0,74 s.

  Aucune lenteur dans le cas réel.
- **Cause** : `_finish` appelait `refresh_stats()`, qui ouvre une boîte
  **modale** « Aucune analyse enregistrée » quand la base de la configuration
  courante ne contient aucune analyse. La fenêtre étant masquée dans le test,
  la boîte bloquait sans être visible. Avec cette boîte interceptée, la fin
  d'analyse prend 0,33 s.
- **Correction** : rafraîchissement automatique sans boîte modale
  (`refresh_stats(interactive=False)`, message dans l'onglet Statistiques) et
  seulement si l'analyse a un identifiant ; le bouton « Afficher » informe
  toujours. Après correction, le test complet prend moins d'une seconde. Le test
  de régression (`test_gui_fin_d_analyse_sans_boite_modale`) vérifie l'absence
  de boîte modale et ne comporte aucun seuil de temps.

### 12.6 Tests

- Nouveau fichier `tests/test_speed_overlay_and_scenes.py` (46 tests) :
  - statuts et étiquettes de vitesse, bandeau `DEMO`, `demo_limit`, capture et
    explication ;
  - saut isolé (5/5 contre 6 et 8), doubles détections ;
  - les six configurations (validité, prudence, géométrie dans l'image,
    paramètres clés) et le catalogue des scènes ;
  - interface : liste, fichiers manquants, configuration non prévue,
    paramètres réellement transmis au pipeline, lancement, arrêt puis autre
    scène, fin d'analyse sans boîte modale.
- `pytest -q -W error` (dossier du projet) : **367 réussis** en 1 min 46 s.
- `git diff --check` : aucune erreur (seulement les avertissements LF/CRLF de
  Git). Fichiers non suivis : aucun espace en fin de ligne.
- Non réexécuté dans cette section : la suite dans une copie propre du dépôt
  sans vidéo.

### 12.7 Limites restantes

- km/h jamais mesurés contre une référence ; aucune calibration validée.
- Contresens démontré uniquement sur des séquences **contrôlées** (vidéos
  inversées).
- Lecture du feu démontrée sur 2 vraies vidéos, avec des plages HSV réglées par
  scène et sans taux d'accord image par image ; aucun franchissement au rouge
  réel observé.
- Congestion : échec sur la seule vraie vidéo dense (détecteur).
- Doubles détections du modèle : double comptage possible (membre 1/membre 2).
- Munich et Shanghai filmés caméra à la main.

## 13. Affichage des vitesses et interface finale (24/12/2026, non commité)

État de départ : section 12 (367 tests). Fichiers des membres 1, 2 et 3
(`detection.py`, `tracking_count.py`, `speed.py`, `speed_estimation.py`,
`pipeline.py`, `video_loader.py`, `main.py` racine), `best.pt`, données et
vidéos : **non modifiés**.

### 13.1 Cause exacte du problème d'affichage des vitesses

Reproduit sur les vidéos du parking et de l'A40 avant toute correction :

1. **km/h masqués par configuration** : `config.json` et `config.demo.json`
   ont `speed.calibration_status = "unverified"` et
   `show_unverified_kmh = false` ; l'interface affichait donc « vitesse
   masquee » pour tous les véhicules, y compris aux vitesses normales.
2. **Ligne de vitesse sous la boîte** : elle sortait de l'image pour les
   véhicules du bas (parking), donc invisible.
3. **Texte de taille fixe** (échelle 0,45) : illisible une fois l'image
   1080p réduite à la taille de la fenêtre.
4. « vitesse n/d » confondait deux cas : début de suivi (moins de 3
   estimations stabilisées) et véhicule hors du quadrilatère de calibration.
5. La calibration de `config.json` correspond à une autre scène : appliquée à
   une nouvelle vidéo, elle ne mesure rien d'utile.

### 13.2 Corrections (`src/main.py`, membre 4)

- Étiquette **au-dessus** de la boîte (`#ID catégorie`, puis vitesse), taille
  proportionnelle à la résolution (`text_scale` : 0,5 à 1,4).
- États explicites : « calcul en cours... », « hors zone de mesure »,
  « mesure instable » (> 250 km/h), « vitesse masquee ».
- Valeurs distinguées : `87 km/h` (calibration vérifiée) /
  `~87 km/h est.` (estimation) ; `> seuil` au-dessus de limite + marge.
- `SpeedDisplay` : valeur affichée tenue 0,5 s (lisibilité) ; les valeurs
  enregistrées (`tracks.csv`, SQLite) ne changent pas.
- Zone de mesure (quadrilatère de calibration) tracée en pointillés.
- Préférence d'interface « Afficher les vitesses estimées » (active par
  défaut, `results/app_settings.json`, `src/app_settings.py`) : force
  `show_unverified_kmh` pour la session de l'interface seulement ; le mode
  console suit la configuration.
- Calibration d'une nouvelle vidéo depuis la page Paramètres
  (`src/ui_settings.py`) : 4 coins et ligne à la souris, validation par
  `config.py`, enregistrement dans `configs/local/` (ignoré par Git) ; les
  configurations partagées ne sont pas écrasées.

### 13.3 Fiabilité

- `DuplicateMonitor` : signale les paires d'IDs simultanés dont les boîtes se
  recouvrent (IoU ≥ 0,6, au moins 3 images) et si les deux ont été comptés ;
  écrit `quality.json` et l'affiche (Historique, Tableau de bord). **Les
  comptages ne sont pas modifiés** (aucune dégradation silencieuse ; la
  correction de fond relève du détecteur, membre 1).
- **21 contre 23 sur l'A40 inversée** (une seule exécution, interface réelle) :
  23 alertes = 21 contresens + 2 vitesses indicatives. Les deux chiffres
  étaient justes et ne comptaient pas la même chose. Les 21 contresens portent
  la nature « Séquence contrôlée ».
- Nature affichée de chaque événement (Séquence contrôlée, Simulation,
  Estimation, Mesure calibrée, Détection) ; « Mesure calibrée » exige une
  calibration vérifiée (un ancien événement `speeding` d'une analyse non
  vérifiée s'affiche « Estimation »).
- Exports CSV (filtres appliqués), rapport PDF, captures et base utilisent les
  mêmes requêtes SQLite.

### 13.4 Interface

Refonte complète de `src/interface.py` (Tkinter conservé, moteur d'analyse
inchangé) : thème sombre (`src/ui_theme.py`), barre latérale, pages Tableau de
bord, Supervision vidéo, Infractions et événements, Historique, Assistant RAG,
Explicabilité, Paramètres. Fonctions réelles ajoutées : pause / reprise de
l'analyse, plein écran (F11 / Échap), calques affichables, relecture d'une
analyse et de la séquence d'un événement (`src/ui_player.py`), rapport PDF
(`statistics.export_report_pdf`), recherche et filtres. Aucune fonction
factice : chaque bouton est couvert par un test ou a été exercé dans
l'interface réelle.

Autres fichiers : `src/interface_xai.py` (pages au thème), `src/scenes.py`
(scènes locales), `.gitignore` (`configs/local/`), `configs/scenes.json`
(texte d'usage du parking), `tests/conftest.py` (préférences et scènes locales
isolées dans un dossier temporaire).

Tests existants du membre 4 adaptés (aucun supprimé ni affaibli) :
- `test_speed_overlay_and_scenes.py` : nouveaux textes et position de
  l'étiquette (au-dessus de la boîte) ;
- `test_wrong_way_and_speeding.py`, `test_interface.py` : les tests de km/h
  masqués désactivent explicitement la préférence (sinon les estimations
  s'affichent par défaut) ; recherche du bandeau indépendante de la largeur ;
- `test_interface_xai.py` : nouvelle liste de pages.

### 13.5 Mesures (interface réelle, `best.pt`, RTX 4060)

- A40 : 735 images, 25 véhicules comptés ; pause vérifiée (image inchangée) ;
  alerte indicative ID 42 à 00:08.93 (113,9* > 110* km/h) ; qualité : 13 paires
  suspectes, 2 doubles comptages possibles.
- Parking (démo) : 4 comptés, vitesses « ~11 km/h est. » affichées.
- A40 inversée : 24 comptés, 21 contresens + 2 indicatives ; doublons de
  contresens supprimés 19→5 et 94→78 ; 14 paires suspectes dont 1 comptée deux
  fois (163/164, vérifiés auparavant comme deux voitures réelles : suspicion
  seulement).
- Relecture de séquence, RAG (question sur l'ID 42, sources citées),
  explicabilité, paramètres et calibration : fonctionnels, sans boîte d'erreur.
- Calibration A40 cohérente (bords convergents vers (864, 367)) ; les véhicules
  lents du bas de l'image (16 à 35 km/h, contrôle en pixels) ne révèlent pas
  d'erreur de calibration.
- Captures : `docs/captures/` (`gui_dashboard`, `gui_supervision_vitesses`,
  `gui_parking_vitesses`, `gui_contresens`, `gui_evenements`,
  `gui_relecture`, `gui_history`, `gui_parametres`, `gui_calibration`,
  `gui_rag`, `gui_explicabilite`, `gui_vehicles`, `gui_stats`).

### 13.6 Tests

- Nouveaux : `tests/test_speed_display_final.py` (9),
  `tests/test_interface_final.py` (17).
- `pytest -q -W error` : **393 réussis** (voir la validation finale ci-dessous).

### 13.7 Limites restantes

- km/h affichés « est. » : estimations, jamais mesurées contre une référence.
- A40 : véhicules lointains et bas de l'image hors zone de mesure.
- Doublons : signalés, non corrigés (détecteur du membre 1).
- Débit variable (5 à 48 images/s) selon la charge de la machine.
- Feu rouge : simulé sur le parking ; lecture HSV de Gau et Shanghai inchangée.
- Congestion : échec du détecteur sur Cuttack.
- Contresens : séquences contrôlées uniquement.

## 14. Nouvelles vidéos réelles et diagnostic « vélo affiché comme moto » (24/12/2026, non commité)

Travaux postérieurs au commit `f1e2485`, conservé tel quel. Aucun commit ni
push. `best.pt` est inchangé (SHA-256 `e523a0a4…4bc1f`). Aucun réentraînement
n'a été lancé.

### 14.1 Huit nouvelles vidéos

Les huit vidéos viennent de Wikimedia Commons (CC0, domaine public, CC BY,
CC BY-SA) :
- 2 autoroutes ;
- 2 intersections urbaines ;
- 1 avec feux de circulation ;
- 1 rond-point ;
- 1 en trafic dense ;
- 1 multi-catégories.

Elles sont converties en MP4 dans `videos/input/nouvelles/`, dossier ignoré par
Git. Chaque vidéo a sa configuration `configs/nouv_*.json` et son entrée
« Nouvelle - … » dans `configs/scenes.json`. Une catégorie de scène est ajoutée
à toutes les scènes du catalogue.

Sources, licences, caractéristiques, configurations et résultats :
`docs/NOUVELLES_VIDEOS.md`.

### 14.2 Interface (membre 4)

- `src/scenes.py` : `video_info`, `calibration_state`, `describe_selection`,
  `draw_preview_overlay`.
- La page Supervision vidéo affiche la fiche de la sélection : catégorie,
  résolution, img/s, durée et indicateur de calibration. L'aperçu montre la
  ligne et les zones de la configuration choisie.
- **Défaut réel corrigé** : après une analyse, l'aperçu d'une autre scène
  restait affiché à côté des KPI, de la progression et du tableau de l'analyse
  précédente. `_clear_live_panel()` remet désormais ce panneau à zéro au
  lancement et à chaque aperçu.
- `src/main.py`, `SpeedDisplay` : nouvel état d'affichage « dernière mesure »,
  pour un véhicule mesuré puis sorti de la zone. Les alertes et les
  enregistrements sont inchangés. Sur l'E18, le nombre d'images où une valeur
  est affichée passe de 192 à 384.

### 14.3 Résultats réels

Tableau complet : `docs/NOUVELLES_VIDEOS.md`, § 7.

| Scène | Comptés (app) | Référence |
|---|---|---|
| E18 Ramsum | 35 | 36 |
| Lysaker | 46 | ≈ 48 |
| Tioumen | 15 | ≈ 13 à 16 |
| Gaithersburg | 12 | ≈ 20 |
| E63 Tampere | 8 | ≈ 12 à 13 |
| Montréal | 7 | ≈ 9 à 10 |
| San Francisco | 7 | ≈ 12 |
| La Crosse (drone) | 0 | ≈ 9 (échec du détecteur) |

Les anciennes scènes sont identiques à la section 13 :
- parking : 4 comptés ;
- A40 : 25 comptés, 77 IDs ;
- Cuttack : 0 compté.

### 14.4 Vélo affiché comme moto

- *Reproduction.* Le problème apparaît sur San Francisco (ID 354, images 739
  à 747), sur Montréal (6 cyclistes) et sur Tioumen (1 cycliste, 5 IDs).
- *Cause.* C'est le **modèle**. `best.pt` et `data.yaml` n'ont aucune classe
  vélo, et le réseau donne le score « motorbike » au deux-roues (bus, car et
  truck ≤ 0,009). La prédiction brute sans suivi est identique à la classe
  affichée (102 images sur 103). Il n'y a aucune table de correspondance dans
  `detection.py`, `tracking_count.py` ou l'étiquette affichée.
- *Choix.* Aucune modification de classe dans le code : un renommage global
  serait faux pour les vraies motos (Cuttack, Lysaker ID 23).
- *Effet sur les comptages.* Aucun vélo compté dans ces vidéos.
- *Contrôle.* Un modèle COCO a servi de contrôle indépendant, vérifié à l'œil.
- *Outil.* `tools/diagnostic_velo_moto.py`.
- *Proposition.* Ajouter une classe vélo annotée et réentraîner, avec l'accord
  de l'équipe.
- *Détail.* `docs/NOUVELLES_VIDEOS.md`, § 8.

### 14.5 Tests

Nouveaux fichiers :
- `tests/test_nouvelles_videos.py` (31) ;
- `tests/test_classes_modele.py` (5).

Tests ajoutés aux fichiers existants :
- 2 dans `tests/test_speed_display_final.py` ;
- `tests/test_speed_overlay_and_scenes.py` étendu aux 16 scènes, sans
  affaiblissement.

`pytest -q -W error` : **447 réussis**.

### 14.6 Limites restantes

- Vélos classés « motorbike » ; « motorbike » sert aussi de classe fourre-tout
  sur les scènes denses (piétons, objets).
- Vues de drone et bus articulés non détectés.
- Caméras à main levée : comptage seulement indicatif.
- E18 : calibration approximative, km/h estimés.
- Aucune infraction affirmée sur les nouvelles vidéos.

## 15. Finalisation pour la présentation (24/12/2026, non commité)

Synthèse complète, résultats par vidéo et scénario de démonstration :
**`RAPPORT_FINAL_PROJET.md`**. Cette section ne liste que les corrections.

### 15.1 Corrections (membre 4)

- **RAG : questions sur les résultats d'une analyse** (« combien de véhicules
  ? », « quelles catégories ? », « quelles alertes ? »). Les chiffres sont lus
  dans SQLite (`explainability.explain_analysis`), avec leurs sources. Les
  questions de règle restent documentaires (`assistant.analysis_topics`). Une
  absence de données reçoit une réponse explicite.
- **Explicabilité** : raison d'une vitesse indisponible
  (`speed_unavailable_reason`), changement de classe présenté comme une
  incertitude, rappel des 4 classes de `best.pt`.
- **Vélo / moto** : vérification **optionnelle** par un modèle externe COCO
  (`src/two_wheelers.py`, configuration `two_wheeler_check`). Elle ne change
  ni la classe ni le comptage de `best.pt`. L'avis n'apparaît que sur une
  boîte « motorbike ». Le modèle est téléchargé dans `models/externe/`, ignoré
  par Git.
- **Fin d'analyse après une erreur d'écriture** (disque plein, constaté) :
  la fermeture de `tracks.csv` et l'enregistrement des véhicules sont
  protégés ; l'analyse est close « error » avec son message (elle restait
  « running »).
- **Interface** :
  - note des classes du modèle placée avant le tableau des catégories (elle
    était coupée) ;
  - `event_nature` partagée (`src/scenes.py`).

### 15.2 Vérifications

- `pytest -q -W error` complet ;
- 16 vidéos réelles analysées : non-régression identique au § 12 ;
- cohérence base / CSV / exports : 0 écart sur 12 scènes ;
- parcours réel de l'interface (captures `docs/captures/final/`) ;
- RAG avec un LLM local (Ollama démarré puis arrêté) et sans LLM.

Modules des membres 1 à 3 et `best.pt` : inchangés.

### 15.3 Propositions non appliquées

- `agnostic_nms=True` (membre 1) : moins de paires de doubles boîtes, sans
  réduire les doubles comptages observés.
- Relever le seuil de confiance : rejeté (erreur de comptage plus forte).

## 16. Vraies infractions, vitesse dans la supervision et catégories (24/12/2026, non commité)

Détails, tableaux et chiffres : `RAPPORT_FINAL_PROJET.md`, § 11 et § 12.

### 16.1 Vraies infractions et vitesse

- **Recherche de vidéos libres** (Wikimedia Commons) : aucune infraction réelle
  exploitable. Deux scènes réelles sont ajoutées comme **témoins** :
  - `infra_contresens_jiangsu_s238` : caméra de trafic, 3 voies à sens vérifié,
    0 contresens ;
  - `infra_feu_chantier_ottawa` : voiture arrêtée au rouge ; résultat non
    probant (caméra à la main).
  Sources : `docs/NOUVELLES_VIDEOS.md`, § 11.
- **Supervision de la vitesse** :
  - colonne « Statut vitesse » avec la raison quand la vitesse est indisponible ;
  - en-têtes « Vitesse affichée (lissée) », « Max (brute) », « Médiane (brute) » ;
  - ligne « Limite » avec la source (`speed.limit_source`) et la nature
    (DÉMONSTRATION, ESTIMÉ / VÉRIFIÉ) ; « non applicable » sans calibration.
- **Correction d'interface** : le tableau des véhicules était masqué par les
  notes ; il est de nouveau visible (test dédié).

### 16.2 Catégories

- **Diagnostic** sur 135 véhicules comptés et étiquetés à la main :
  - erreurs du **modèle** : 5 camions → car, 2 camions → bus, 1 bus → car ;
  - 4 doubles comptages (boîtes géantes, double boîte car/truck, changement
    d'ID) ;
  - les 119 voitures sont bien classées.
- **Correction** (`src/categories.py`, `src/main.py`) : une catégorie par ID,
  la même dans la vidéo, le tableau, la base, les alertes, le CSV, le PDF et le
  RAG :
  - après le comptage : la classe du comptage, figée ;
  - avant : la classe majoritaire, avec hystérésis ;
  - la classe brute de chaque image reste dans `tracks.csv`.
- **Effet** :
  - changements d'étiquette d'un même ID : 730 → 75 sur 7 vidéos ;
  - alertes dont la catégorie diffère de la base : 1 → 0 ;
  - comptages, IDs, vitesses et alertes inchangés.
- **Évalués, non appliqués** :
  - vote pondéré : 0 correction et 1 erreur ajoutée ;
  - `agnostic_nms` : catégories inchangées et 1 double comptage de plus ;
    décision laissée au membre 1.
- **Vélos** : mode optionnel `two_wheeler_check.count_bicycles_separately`
  (modèle externe COCO, AGPL-3.0), sans double comptage. Il est désactivé par
  défaut.
- **Réentraînement** : plan dans `docs/PLAN_REENTRAINEMENT_CATEGORIES.md`.
  Aucun entraînement n'a été lancé ; `best.pt` est inchangé.

### 16.3 Tests

`pytest -q -W error` : 516 réussis. Nouveaux fichiers de test :
`test_vitesse_supervision.py`, `test_scenes_infractions.py`,
`test_categories.py`. Aucun test supprimé ni affaibli, aucun `skip` ni `xfail`.

## 17. Modèle 5 classes, garde anti-double comptage et erreur Tkinter (24/12/2026, non commité)

Détails, tableaux et chiffres : `RAPPORT_FINAL_PROJET.md`, § 13.

### 17.1 Modèle de détection

- **Jeu de données v2** (`tools/preparer_dataset_v2.py`, `data/dataset_v2/`,
  non versionné) : Roboflow (CC BY 4.0), COCO val2017 et images de 12 vidéos
  du projet aux classes vérifiées. Le découpage est fait par vidéo : les
  6 vidéos de test sont exclues de l'entraînement.
- **Entraînement réel** : YOLO11n initialisé depuis COCO, 80 époques, avec une
  interruption et une reprise pendant l'alerte disque. Il produit
  `models/best_5classes_v1.pt` (métadonnées dans `models/best_5classes_v1.json`).
  `best.pt` est inchangé.
- **Évaluation** (`tools/evaluer_modeles.py`) sur 66 images indépendantes :
  mAP50 0,090 (`best.pt`) contre 0,395 (5 classes). Le rappel « car » passe de
  0,195 à 0,653.
- **En comptage**, le résultat est mitigé : plus de doubles sur les véhicules
  longs et de faux « motorbike ». `best.pt` reste donc le modèle par défaut.
- **Choix du modèle dans l'interface** (`src/app_settings.py`,
  `src/ui_settings.py`, `src/interface.py`) : sélection dans Paramètres, et
  note des classes du modèle utilisé affichée dans la Supervision.

### 17.2 Doubles comptages

`src/count_guard.py` définit `GuardedTrackerCounter`, une sous-classe : le
module du membre 2 n'est pas modifié. Elle applique deux règles (R1 boîte
éphémère englobante, R2 recouvrement persistant avec un ID déjà compté).

Chaque franchissement écarté est tracé dans `quality.json`, l'historique, le
tableau de bord, l'explication et le RAG (`src/main.py`, `src/interface.py`,
`src/explainability.py`, `src/interface_xai.py`, `src/assistant.py`).

Résultat : 3 doubles réels évités, sans retirer de vrai véhicule voisin.
SF #351 n'est pas corrigé.

### 17.3 Erreur Tkinter

La cause était la destruction d'objets Tk par le ramasse-miettes dans le
thread d'analyse, et un `join()` bloquant à la fermeture. Correction :
`release_tk_garbage()` dans le thread principal, et une fermeture non
bloquante par `after()`. Vérifié par un test qui reproduit l'erreur et par un
parcours réel, avec fermeture pendant une analyse : 0 exception.

### 17.4 Tests

`pytest -q -W error` : 544 réussis. Nouveaux fichiers : `test_count_guard.py`,
`test_tk_thread_gc.py`, `test_choix_modele.py`, `test_analyses_orphelines.py`.

Ajustements, sans affaiblissement :
- `test_speed_overlay_and_scenes.py` : la configuration de test
  `test_velo_tioumen_ligne740` est déclarée ;
- `test_tk_thread_gc.py` : la marge du test de fermeture était trop serrée
  face au `gc.collect()` ; le test est rendu plus discriminant (fin d'analyse
  de 2 s, seuil de 1 s).

Aucun test supprimé, aucun `skip` ni `xfail`.

## 18. Fiabilité du comptage : diagnostic, règles R3 et E1 (25/12/2026, non commité)

*Ajout du 25/12/2026 ; détail et chiffres : `RAPPORT_FINAL_PROJET.md`, § 14.*

| Problème constaté | Correction | Vérification |
|---|---|---|
| San Francisco #351 compté deux fois : boîte partielle du SUV #250 déjà compté, reprise en grande boîte (R2 inopérante, recouvrement trop tardif) | règle **R3** dans `src/count_guard.py` (boîte contenue ≥ 3 images dans un véhicule compté avant son apparition, puis IoU ≥ 0,5 au franchissement) | rejeu + exécution réelle des 36 analyses : seul #351 retiré ; tests `test_r3_*` |
| Véhicule détecté pour la première fois juste après la ligne jamais compté (le compteur du membre 2 compte le passage prev_y → curr_y) | règle **E1** « entrée tardive », réglée sur les vidéos de validation seulement ; refus si reprise d'un véhicule compté | 5 ajouts sur 36 analyses, tous contrôlés à l'image ; aucun double ajouté ; tests `test_e1_*` |
| Comptage ajouté par E1 attribué au compteur du membre 2 dans l'explication | `quality.json` : `late_entry_counts`, `late_entries_refused` ; explication et historique indiquent la règle E1 (`src/explainability.py`, `src/interface.py`, `src/main.py`) | interface réelle (captures `docs/captures/fiabilite_comptage/`) ; `test_explication_d_un_comptage_par_e1` |
| Pas de mesure des erreurs par origine | `tools/diagnostic_comptage.py` (balayage de ligne, référence, évaluation par origine : détecteur, perdu avant la ligne, apparu après, suivi, fusion, garde ; rejeu des règles) | `tests/test_diagnostic_comptage.py` |

Non corrigé, faute de cas de validation : doubles sur véhicules longs du modèle
5 classes (6 en test) et camion articulé de Jiangsu (`best.pt`). Modules des
membres 1 à 3 inchangés. Tests : 564 réussis.


## 19. Audit de fiabilité complet (25/12/2026, non commité)

Détail : `docs/audit_fiabilite_25122026/AUDIT.md` ; chiffres : `RAPPORT_FINAL_PROJET.md`, § 15.

| Défaut reproduit | Exemple avant correction | Correction | Vérification |
|---|---|---|---|
| D1 — question sur la marque, la couleur, la plaque ou le conducteur : faits génériques, sans dire que l'information n'est pas enregistrée | `docs/audit_fiabilite_25122026/avant_correction/reponses_assistant_avant.txt` | `src/assistant.py` : `unrecorded_attributes`, mention en tête de `AssistantReply.render()` | `tests/test_assistant_analyse.py` (7 cas) ; interface réelle (`images/apres_run3_a08_rag_q3.jpg`) |
| D2 — règle de comptage introuvable par le RAG (« Sources : aucune ») | `images/avant_run1_a08_rag_q1.jpg` | `README.md` : paragraphe « Règle de comptage » | `tests/test_rag_documentation.py` (index temporaire construit à partir du vrai README) ; interface réelle |

Les mêmes scènes ont été relancées dans l'interface après correction : chiffres identiques.

Contrôles : `pytest -q -W error` donne 573 tests réussis et `git diff --check` est propre. Modules des membres 1 à 3 inchangés.

L'index RAG du projet n'a pas été reconstruit : utiliser le bouton « Construire / mettre à jour l'index ».

Non corrigés, faute de données de validation (pas de réglage sur le test) :
- voiture + remorque comptée deux fois ;
- doubles du modèle 5 classes sur Lysaker ;
- boîtes fusionnées ;
- contresens fragmenté ;
- D3 (passage RAG hors sujet).

## 20. Finalisation du 26/12/2026 : RAG hors sujet, vitesses masquées, exports, explicabilité (non commité)

- **RAG, défaut D3** : en recherche TF-IDF, un passage n'est retenu que s'il partage au moins
  2 termes racinisés avec la question (`MIN_SHARED_TERMS`) ; racinisation « -ion » ajoutée
  (`INDEX_FORMAT = 2`). Avant : 8 questions hors sujet sur 10 recevaient des passages ;
  après : 0 sur 10, et les 17 questions documentées en reçoivent toutes
  (`tests/test_rag_pertinence.py`). Un index de format 1 est refusé (« reconstruisez-le ») ;
  l'index du projet n'a **pas** encore été reconstruit. Une copie est faite dans
  `results/rag_index_sauvegarde_format1_20261226`.
- **Vitesses** : la préférence « Afficher les vitesses estimées » est désactivée par défaut
  (`src/app_settings.py`). Trois tests de `tests/test_interface_final.py` vérifiaient l'ancien
  défaut ; ils ont été adaptés à la nouvelle exigence (masquées par défaut, « * » seulement
  sur demande).
- **Exports CSV** : nouvelle colonne `speed_nature` (avant `calibration_status`) : « mesure
  (calibration verifiee) », « estimation NON validee - pas une mesure », ou vide sans vitesse.
- **Explicabilité** : un véhicule compté est expliqué par sa classe, son sens et la règle
  (« le centre de la boîte franchit la ligne y = N px ») ; chaque explication rappelle qu'elle
  décrit des règles du système et non le raisonnement interne de YOLO.
- **Non fait** (travail interrompu à la demande) : reconstruction de l'index RAG, parcours
  complet de l'interface (seul le parking a été parcouru), test du LLM Ollama (installé avec
  `qwen2.5:1.5b`, serveur non démarré).

## 21. Authentification et rôles (29/12/2026, non commité)

Demande du professeur : page de connexion, deux rôles, gestion des comptes.

- **Nouveaux fichiers** :
  - `src/auth.py` : stockage SQLite `results/auth.db`, hash Argon2id, sessions, permissions,
    gestion des comptes, comptes de démo ;
  - `src/ui_login.py` : page de connexion ;
  - `src/ui_users.py` : page Utilisateurs ;
  - `tools/comptes_demo.py` : création et réinitialisation des comptes de démo ;
  - `docs/AUTHENTIFICATION.md`, `tests/test_auth.py`, `tests/test_auth_interface.py`.
- **Fichiers modifiés** :
  - `src/interface.py` : session, menu selon le rôle, contrôle `require` avant chaque action
    sensible, déconnexion, expiration, `launch()` connexion → application → retour à la
    connexion ;
  - `src/interface_xai.py`, `src/ui_settings.py` : contrôles d'accès ;
  - `src/ui_theme.py` : 3 icônes ;
  - `tests/conftest.py` : base des comptes isolée pendant les tests ;
  - `requirements*.txt` : `argon2-cffi` installé dans le `.venv`.
- **Modules des membres 1 à 3** : non modifiés.
- **Compatibilité** : sans session (construction directe de `TrafficApp`, comme dans les tests
  existants), l'application garde tous les droits. Les outils en ligne de commande ne demandent
  pas de mot de passe. Ces deux limites sont documentées dans `docs/AUTHENTIFICATION.md` § 6.
- **Mots de passe de démo** : aléatoires, écrits seulement dans `results/COMPTES_DEMO.txt`
  (ignoré par Git) ; ni dans le code, ni en clair dans la base.

- **Tests** (29/12/2026) : `.venv\Scripts\python.exe -m pytest -q -W error` → **638 réussis**,
  0 échec, 0 ignoré (5 min 53). Dont 23 dans `tests/test_auth.py` et 10 dans
  `tests/test_auth_interface.py`, qui utilisent la vraie fenêtre Tk, masquée.
- **Parcours réel** : script qui pilote les vraies fenêtres (connexion, puis application), sur
  une copie de `results/auth.db` et un historique temporaire. Résultats :
  - mauvais mot de passe : refusé ;
  - opérateur : 6 pages au menu, accès directs refusés (3 messages « Accès refusé »),
    analyse du parking menée à terme (4 véhicules), déconnexion ;
  - administrateur : 8 pages, compte créé puis désactivé, refus de se désactiver soi-même ;
  - compte désactivé : connexion refusée.

## 22. Vérification finale après l'authentification (29/12/2026, non commité)

Résultats détaillés : `RAPPORT_FINAL_PROJET.md` § 16 ; captures et journal :
`docs/captures/verification_finale_29122026/`.

- **Corrigés pendant la vérification** :
  - arrêt de Tcl (« main thread is not in main loop », puis « Tcl_AsyncDelete ») à la
    reconstruction de l'index RAG après une déconnexion puis une reconnexion : `gc.collect()`
    dans le thread principal avant le thread de travail (`src/interface_xai.py`), plus un
    test ;
  - km/h estimés affichés sur l'A40 alors que la préférence était décochée :
    `app_settings.session_config` les masque dans l'interface tant que la calibration n'est
    pas validée, sauf préférence cochée ; plus un test.
- **Test adapté à cette exigence** :
  `tests/test_interface.py::test_km_h_affiches_marques_selon_la_calibration[speed0-True]`
  activait le mode « estimations affichées » par la seule configuration. Il coche
  maintenant la préférence ; ses assertions sont inchangées.
- **Non modifié** : le message « Index documentaire non construit » s'affiche aussi pour
  un index à reconstruire. Le texte est imprécis, mais un test existant le vérifie et la
  conséquence est mineure.
- **Fichiers de démonstration** : `docs/DEMO_SOUTENANCE.md` réécrit pour 7 minutes avec les
  deux comptes ; `docs/QUESTIONS_PROFESSEUR.md` complété (authentification, chiffres
  observés).
- **Tests** : 640 réussis, 0 échec, 0 ignoré (`-W error`, 4 min 23).

## 23. Refonte de la page de connexion et de la gestion des utilisateurs (29/12/2026, non commité)

Détails : `docs/AUTHENTIFICATION.md` § 7 ; captures :
`docs/captures/refonte_auth_29122026/`.

- **Page de connexion** (`src/ui_login.py`, réécrite ; même API `LoginWindow` / `ask_login`) :
  - arrière-plan local `assets/login/background.jpg`. C'est une vraie image de la vidéo
    E18 Lysaker (domaine public), annotée par le système. Origine et limites :
    `assets/login/CREDITS.md` ; générateur : `tools/generer_fond_connexion.py` ;
  - deux zones : présentation à gauche, carte translucide à droite ;
  - erreur dans la carte, indicateur « Connexion en cours… », bouton œil ;
  - mise en page recalculée au redimensionnement ; fond uni si l'image manque.
- **Page « User Management »** (`src/ui_users.py`, réécrite) :
  - compteurs, puis tableau Nom complet | Identifiant | Rôle | Statut | Actions, avec
    badges et boutons Modifier et Désactiver / Réactiver ;
  - formulaire **+ Ajouter un utilisateur** : Nom complet, Identifiant, Mot de passe,
    Confirmer, Rôle Administrateur ou Opérateur ;
  - tableau, compteurs et journal rafraîchis après chaque opération.
- **Logique métier** : `src/auth.py` n'est pas modifié. Les permissions et la protection
  du dernier administrateur restent vérifiées dans `AuthService`. La page ajoute
  seulement deux contrôles de formulaire : nom complet obligatoire (80 caractères au
  plus) et confirmation identique.
- **Données** : la base réelle `results/auth.db` n'a pas été réinitialisée. Son SHA-256 est
  identique avant et après. Elle n'a été lue que sous forme de copie temporaire, pour
  vérifier les comptes de démonstration.
- **Exigence modifiée, test réécrit** : `test_administrateur_gere_les_comptes_depuis_la_page`
  pilotait l'ancien formulaire latéral (`tree`, `create()`, `save()`). Il est remplacé par
  `test_page_user_management_tableau`, `test_ajout_utilisateur_par_la_fenetre` et
  `test_modification_et_desactivation_depuis_le_tableau`, qui couvrent les mêmes cas,
  plus d'autres.
- **Tests ajoutés** (`tests/test_auth_interface.py`) :
  - connexion Opérateur par Entrée ;
  - éléments de la page et bouton œil ;
  - fond chargé sans réseau (socket interdit) ;
  - fond absent ;
  - disposition à 6 tailles ;
  - carte lisible sur fond blanc ;
  - protection du dernier administrateur ;
  - refus pour l'opérateur, même avec la page construite de force.
- **Limite** : avec le service, la règle « dernier administrateur actif » ne peut pas
  être déclenchée. L'acteur doit être un administrateur actif et ne peut pas agir sur
  son propre compte. Le test vérifie donc les refus réellement atteints (« propre
  compte », « propre rôle ») et que le nombre d'administrateurs actifs ne descend
  jamais sous 1.
- **Tests** : 655 réussis, 0 échec, 0 ignoré (`-W error`, 3 min 38).

## 24. Préparation de la publication : fichiers exclus, verrouillage, nom complet (29/12/2026, non commité)

- **Fichiers exclus du prochain commit** (vérifié avec `git check-ignore` et `git ls-files`) :
  - ignorés : `results/COMPTES_DEMO.txt`, `results/auth.db` (règles `results/*` et `*.db`),
    `.env` (règle de la racine du dépôt), `__pycache__/`, `*.pyc`, `.pytest_cache/`, `.venv/`,
    `results/rag_index`, `configs/local/`, les vidéos et les poids autres que `best.pt` ;
  - aucun de ces fichiers n'est suivi par Git ; l'index Git est vide ;
  - aucun mot de passe de démonstration réel, aucune clé d'API et aucun hash Argon2 réel dans
    les 1549 fichiers suivis ou à ajouter.
- **Fichiers suivis malgré une règle d'ignore** (ajoutés avant la règle ; non retirés) :
  - `models/best.pt` : modèle de l'équipe, voulu dans le dépôt ;
  - `dataset/` : 1188 fichiers (images et étiquettes Roboflow), suivis depuis le commit
    `489d7ef`.
  Les retirer du suivi (`git rm --cached`) est une décision de l'équipe, qui n'a pas été prise.
- **Statut « Verrouillé »** : tests ajoutés, sans changement du code de verrouillage :
  - 4 échecs, puis 5 échecs ;
  - expiration à LOCK_SECONDS ± 1 s ;
  - levée par réactivation ;
  - identifiant inconnu ;
  - badge dans le tableau.
  `ui_users.user_status` utilise maintenant l'horloge du service (`AuthService.wall`).
- **Nom complet dans `AuthService`** : nouvelle fonction `auth.check_full_name`.
  - Toujours appliqué : espaces normalisés, 80 caractères au plus, pas de caractère de contrôle.
  - Nom obligatoire seulement avec `require_full_name=True` (nouvel argument facultatif de
    `create_user` et `update_user`, utilisé par la page User Management). Les anciens appels
    avec un nom vide restent acceptés.
  - La page n'a plus sa propre copie de la règle.
- **Inchangés** : fichiers des membres 1 à 3 (aucune différence avec `HEAD`), `models/best.pt`
  (SHA-256 `e523a0a4…`), vidéos (aucune modifiée depuis le 24/12/2026).
- **Tests** : 662 réussis, 0 échec, 0 ignoré (`-W error`, 4 min 46).

## 25. Tableau de bord, lenteur, assistant et fiche du véhicule (30/12/2026, non commité)

- **« Alertes potentielles par type » vide** : ce n'était pas une panne. Les analyses 7 et 8
  (`feu_shanghai`) n'ont aucun événement, car cette scène n'a pas de ligne d'arrêt (choix
  voulu). Le graphique affichait seulement « aucune donnée ».
  - Il montre désormais toujours les 5 types, avec leur nombre et le total.
  - Pour une règle impossible sur la scène, il affiche « 0 — règle inactive : raison » (pas de
    ligne d'arrêt, scène non calibrée, aucun sens configuré…).
  - Nouvelle fonction `statistics.alert_availability`.
- **Lenteur** :
  - Connexion : environ 0,5 s mesurée, pas de changement.
  - Premier lancement d'une analyse : environ 16 s à froid (import de torch, première
    inférence CUDA). La détection est maintenant préchauffée en arrière-plan dès l'ouverture
    de la page de connexion (`DetectionWarmup` dans `src/main.py`).
  - L'analyse attend la fin du préchauffage (180 s au plus) au lieu de charger le modèle une
    deuxième fois. Un échec du préchauffage est noté dans le journal et ne bloque rien.
  - Page de connexion : l'erreur « invalid command name …render » après fermeture est corrigée.
- **Assistant** : page refaite en conversation.
  - Bulles question/réponse et 4 questions suggérées.
  - Zone de saisie avec « Envoyer » et bouton « Nouvelle conversation ».
  - Panneau « Base de connaissances » avec le nombre de documents par catégorie.
  - Réponses mises en forme : sections, titres, puces, sources en petit, limites ; `**` et
    soulignements retirés.
  - Le moteur RAG et les permissions sont inchangés.
- **Fiche du véhicule d'une alerte** (page Infractions, « Voir la capture ») :
  - Contenu : ID et catégorie, moment (image, image de confirmation), sens, vitesse, état du
    feu avec sa durée et sa source (simulé / HSV / manuel), revue, nature et chemin de la
    capture.
  - Les km/h suivent le mode d'affichage : masqués si la calibration n'est pas validée.
- **Inchangés et à rappeler** :
  - Les vitesses ne sont calculées que sur une scène calibrée (distance réelle connue).
  - Les motos (`motorbike`) étaient déjà détectées et comptées par `best.pt`.
  - Le feu rouge exige une ligne d'arrêt. Il reste simulé ou contrôlé, non validé sur une
    vraie vidéo.
  - Fichiers des membres 1 à 3, `SpeedEstimator`, `SpeedLimitChecker`, modèles et vidéos
    non modifiés.
- **Vitesses estimées affichées par défaut** (demande de l'équipe, 30/12/2026) : la
  préférence « Afficher les vitesses estimées » est maintenant cochée par défaut
  (`app_settings.DEFAULTS`). Elle était décochée depuis le 26/12/2026.
  - La vitesse de chaque véhicule d'une scène calibrée s'affiche, toujours marquée
    « ~N km/h est. » sur la vidéo et « * » dans les tableaux, captures et PDF.
  - La colonne `speed_nature` des exports reste « estimation NON validee ».
  - Une préférence déjà enregistrée dans `results/app_settings.json` est respectée.
  - Le mode console (`--headless`) suit toujours la configuration de la scène.
  - `tests/test_interface_final.py` suit la nouvelle exigence : le défaut est affiché, le
    tableau de bord montre « ~N km/h », et le masquage reste vérifié une fois l'option
    décochée (`test_vitesses_masquees_si_option_decochee`). README, démo et
    questions du professeur sont mis à jour ; § 16 du rapport final (historique) non réécrit.
- **Indexation réservée à l'administrateur** (demande du professeur, 30/12/2026) :
  - Nouvelle page « Indexation RAG » dans le menu (`IndexPage`, `src/interface_xai.py`) :
    documents indexés, passages par catégorie, **Construire / mettre à jour l'index**,
    ouverture d'un document.
  - Comme « Utilisateurs », la page n'est construite que pour une session qui a la
    permission `RAG_REBUILD`, c'est-à-dire l'administrateur.
  - L'Assistant RAG garde seulement la conversation et une ligne d'état en lecture
    seule. Si l'index manque, l'opérateur lit « demandez à un administrateur ».
  - `AssistantTab.build_index` vérifie toujours la permission : un appel direct par un
    opérateur est refusé et journalisé (`access_denied`).
  - Tests adaptés : `tests/test_interface_xai.py`, `tests/test_auth_interface.py`
    (l'opérateur n'a ni la page ni le bouton).
  - Docs mises à jour : README, `docs/AUTHENTIFICATION.md`, `docs/DEMO_SOUTENANCE.md`.
- **Tests** : 672 réussis, 0 échec, 0 ignoré (`-W error`, 5 min 09 après l'indexation réservée à l'administrateur), dont 10 nouveaux dans
  `tests/test_ameliorations_30122026.py`.

## 26. Vérification des notions des TP et parcours réel (30/12/2026, non commité)

Docker Desktop, WSL et Ollama sont arrêtés ce jour-là pour un entraînement GPU d'un autre projet.
Tout ce qui suit a donc tourné sans Docker, sans Ollama et sans carte graphique : tests et analyse
sur le processeur seul (`CUDA_VISIBLE_DEVICES=-1`).

- **Paquets ajoutés au `.venv`** (aucune version existante remplacée ; torch 2.8.0, ultralytics
  8.4.197 et numpy 2.5.5 inchangés) :
  - extras `api` et `dev` : fastapi 0.141.1, uvicorn 0.54.0, python-multipart, httpx 0.28.1,
    ruff 0.17.8 ;
  - extra `ui` : streamlit 1.66.1.
  `tests/test_api.py` n'est plus ignoré : ses 8 tests passent.
- **Lint** : la commande `ruff check` de la CI passe. `ruff check src api ui tools tests` passe
  aussi, après trois corrections de style sans effet sur le comportement :
  - imports inutilisés retirés (`tests/test_rag_pertinence.py`,
    `tests/test_speed_overlay_and_scenes.py`) ;
  - imports séparés (`tools/tester_lignes.py`) ;
  - instructions séparées (`tools/diagnostic_comptage.py`).
  Les scripts d'audit de `docs/audit_fiabilite_25122026/` gardent des avertissements de style :
  ce sont des archives.
- **Notions des TP, une par une** (d'après les comptes rendus de `Tp/` ; TP10 suivi par les noms
  de fichiers seulement) :

  | TP | Notion | Dans le projet | Test |
  |---|---|---|---|
  | 1 | API FastAPI, schémas Pydantic | `api/main.py`, `api/schemas.py` | `tests/test_api.py` |
  | 2 | Clé API, rôles, page web, ruff | `api/security.py`, `web/index.html`, CI | `tests/test_api.py` |
  | 3 | Interface Streamlit | `ui/app.py` | **nouveau** : `tests/test_notions_tp.py` |
  | 4 | Package Python (`pyproject.toml`, commande, extras) | `pyproject.toml`, `src/__init__.py` | **nouveau** : `tests/test_notions_tp.py` |
  | 5 | MLflow (`data_md5`), DVC | `tools/entrainer_mlflow.py`, `*.dvc` | `tests/test_web_mlflow.py`, **nouveau** : reçus DVC |
  | 6 | Image Docker, Compose | `Dockerfile`, `compose.yaml`, `deploy/` | ports locaux : `tests/test_web_mlflow.py` ; image : voir plus bas |
  | 7 | CI, `/health`, `/stats`, journal, dérive | `.github/workflows/ci.yml`, `src/monitoring.py`, `src/drift.py` | `tests/test_api.py`, `tests/test_drift.py` |
  | 8 | LLM à sortie vérifiée (faux LLM en test), recherche par le sens, taille des morceaux | `src/llm.py`, `src/rag.py` | `tests/test_api.py` ; **nouveau** : ADR 002 |
  | 9-10 | Sécurité et évaluation du RAG | `src/rag.py` (`neutraliser`), `rag_eval/`, `tools/evaluer_rag.py` | `tests/test_securite_rag.py` |

  - `tests/test_notions_tp.py` (4 tests) :
    - l'interface Streamlit s'affiche sans lancer d'analyse (`streamlit.testing`) ;
    - le package déclare sa version, sa commande et ses extras ;
    - les données suivies par DVC sont hors de Git ;
    - le md5 du reçu DVC est bien celui de `models/best_5classes_v1.pt`.
  - La CI installe aussi l'extra `ui` pour que le test Streamlit y tourne, et lint ce fichier.
  - `docs/adr/002-taille-des-morceaux.md` : mesure de 5 découpages sur 17 questions couvertes et
    10 hors sujet. On garde 900/150 : à partir de 1400, une question couverte est perdue.
    Défaut noté : la consigne du LLM coupe 68 % des passages à 700 caractères. À régler après un
    essai Ollama.
- **Parcours réel de l'interface** (captures dans `docs/captures/verification_30122026/`) :
  - Conditions :
    - comptes de test créés dans une base d'authentification temporaire, aucun mot de passe réel
      utilisé ;
    - copie de l'historique et de l'index, sorties en dossier temporaire ;
    - `results/traffic_history.db`, `results/auth.db` et `models/best.pt` inchangés (empreintes
      vérifiées).
  - Opérateur :
    - menu sans Paramètres, Indexation RAG ni Utilisateurs ;
    - l'assistant affiche « 148 passages… Mise à jour réservée à l'administrateur » ;
    - analyse réelle YOLO de la scène `parking_vitesses` sur CPU : 377 images, 4 voitures comptées,
      98 s ;
    - vidéo annotée : « ~11 km/h est. », « ~17 km/h est. > seuil », feu ROUGE (simulé) ;
    - tableau de bord : les 5 types d'alerte, dont « 0 — règle inactive : aucun sens de
      circulation configuré » ;
    - fiche feu rouge de l'analyse : ID 17, image 330 confirmée 332, vers le bas, 15.9* km/h, feu
      SIMULÉ depuis 3,4 s ;
    - l'assistant répond sur l'analyse n° 11 avec ses sources.
  - Administrateur : la page Indexation RAG reconstruit l'index (148 passages).
  - Le feu reste simulé et les vitesses sont des estimations (calibration non vérifiée).
  - Délai jusqu'à la première image sur CPU, sans préchauffage : 17,2 s. Le gain du préchauffage
    sur la carte graphique n'est pas mesuré (carte réservée).
- **Constat dans l'historique réel** (rien supprimé) :
  - l'analyse n° 9 (`/app/videos/...`, 12:00) vient de l'image Docker, lancée par l'autre session
    juste avant l'arrêt de Docker ;
  - l'analyse n° 10 (vidéo temporaire, 12:12) vient d'un essai manuel de l'API ;
  - les tests n'écrivent pas dans cette base : elle n'a pas changé depuis 12:12.
- **Non fait, en attente d'accord** (Docker, Ollama et carte graphique réservés) :
  - reconstruire l'image Docker après ces ajouts et la tester depuis un clone neuf ;
  - essai du LLM Ollama ;
  - vrai fine-tuning suivi par MLflow ;
  - mesure du préchauffage sur la carte graphique ;
  - la CI GitHub ne tournera qu'après le push.
- **Décision humaine** : la référence de comptage (`docs/verification_comptage/`) et la vérité du
  jeu de test v2 ont été relues par un assistant d'IA : elles restent à valider par un humain.
- **Tests** : 697 réussis, 0 échec, 0 ignoré (`-W error`, 6 min 35, CPU seul) ; `ruff check` de la CI : aucune erreur.


## 27. Notions des TP manquantes : ajouts et vérification (31/12/2026, non commité)

Branche `feature/violations-ui` réalignée sur `origin/feature/violations-ui` (`4ff3ef9`) avant le
travail ; l'ancienne branche locale est gardée sous `backup-feature-local-3672a5e`. Comme au § 26 :
ni Docker, ni Ollama, ni entraînement, ni carte graphique (`CUDA_VISIBLE_DEVICES=-1`).

- **Vérifié d'abord** (ce qui existait) : API avec `/health`, `/docs`, `/stats`, clé `X-API-Key` et
  rôles, `/v1/question`, `/v1/signalement`, `/v1/reindex` ; Streamlit qui lançait l'analyse
  directement (sans API, sans onglets) ; `pyproject.toml` et commande ; reçus DVC ; ADR 001 et 002 ;
  fiche du modèle. Manquaient les points ci-dessous.
- **Ajouté** :

  | TP | Ajout | Fichiers | Tests |
  |---|---|---|---|
  | 2 | CORS limité à l'interface Streamlit (`VEHICULES_CORS_ORIGINS`) | `api/main.py` | `tests/test_api_notions_tp.py` |
  | 3 | Client de l'API ; Streamlit en 4 onglets : Prédiction (par l'API, ou « Locale »), Données (historique, alertes, explication), Assistant (question), Signalement | `ui/client.py`, `ui/app.py`, `compose.yaml` (`VEHICULES_API_URL` du service web) | `tests/test_streamlit_api.py`, `tests/test_notions_tp.py` (adapté : l'analyse locale est passée dans l'onglet) |
  | 4 | Roue construite, contenu vérifié, installée dans un dossier à part, `comptage-vehicules --help` lancé ; `ui` ajouté au package ; roue publiée comme artefact par la CI | `pyproject.toml`, `.github/workflows/ci.yml` | `tests/test_roue_et_simulateur.py` |
  | 7 | Simulateur de requêtes (santé, historique, questions, clé fausse, question invalide) et contrôle de `/stats` | `tools/simulateur_requetes.py` | `tests/test_roue_et_simulateur.py` |
  | 7 | Comparaison MLflow + Docker + GitHub Actions / Kubeflow / Azure ML (documentaire, rien installé) | `docs/adr/003-mlflow-docker-actions-ou-plateforme.md` | — |
  | 8 | hit@1 et hit@3 : 5/6 et 6/6 ; refus hors corpus 3/3 | `tools/evaluer_rag.py` | `tests/test_roue_et_simulateur.py` |
  | 9 | Route `/v1/incident` (même traitement que `/v1/signalement`) | `api/main.py` | `tests/test_api_notions_tp.py` |
  | 9 | Audit de sécurité écrit ; 4 attaques reformulées : le filtre en retire 0/4 (4/4 pour les attaques connues), la citation obligatoire refuse 8/8 réponses obéissantes | `docs/AUDIT_SECURITE.md`, `rag_eval/attaques_variantes.txt` | `tests/test_securite_rag.py` |
  | 10 | Route d'explication d'une alerte : `GET /v1/analyses/{id}/events/{event_id}/explication` | `api/main.py` | `tests/test_api_notions_tp.py` |
  | 10 | Tests de comportement de `best.pt` (CPU, 20 images, 293 véhicules) : image vide 0, même résultat, retournement 91 % / 98 %, lumière ±15 % 98-99 %, masquage 18/20 | `docs/model_card.md` | `tests/test_comportement_modele.py` |

- **Tests** : 728 réussis, 0 échec, 0 ignoré (`-W error`, 3 min 29, CPU seul) ;
  `ruff check src api ui tools tests` : aucune erreur (la CI lint maintenant tout ce périmètre).
  Un premier passage avait 1 échec : `tests/test_notions_tp.py` fixait la liste des paquets à
  `src*`, `api*` ; mis à jour pour `ui*`, ajouté volontairement.
- **Inchangés** (empreintes vérifiées) : `models/best.pt`, `results/traffic_history.db`,
  `results/auth.db`. Modules des autres membres non modifiés. Les tests utilisent des bases
  temporaires.
- **Limites** :
  - le filtre d'injection ne reconnaît que des mots-clés ;
  - la roue installée cherche modèles et scènes à côté de son `config.py` ;
  - l'interface Streamlit n'a été vérifiée que par `streamlit.testing`, sans navigateur ;
  - l'API et Streamlit n'ont pas été lancés ensemble pour de vrai.
- **Toujours en attente d'accord** (après la fin de l'entraînement MedicIA) :
  - image Docker reconstruite et testée ;
  - essai Ollama, y compris les attaques avec le vrai LLM ;
  - vrai fine-tuning MLflow ;
  - mesure du préchauffage sur la carte graphique.
  Restent aussi la validation humaine de la référence de comptage et de la vérité du jeu v2, et la
  fusion de la branche dans `main`.
