# Rapport final — Système intelligent de surveillance du trafic routier

*État du 24/12/2026, branche `feature/violations-ui`, dernier commit `f1e2485` ;
travaux décrits ci-dessous **non commités**. Rédigé par le membre 4 (intégration,
infractions, interface, RAG, explicabilité). Les rapports précédents
(`RAPPORT_FINAL.md`, `AUDIT_FINAL.md`, `RAPPORT_CORRECTIONS.md`) restent des
documents datés et ne sont pas réécrits.*

Les chiffres de ce rapport ont été **mesurés** (commande et date indiquées).
Ce qui n'a pas pu être vérifié est dit explicitement (§ 8).

**Mise à jour du 24/12/2026 (nuit)** : modèle 5 classes entraîné et comparé,
garde anti-double comptage, correctif Tkinter, validation sur les 18 scènes :
**§ 13, qui décrit l'état final**.

**Mise à jour du 24/12/2026 (soir)** : recherche de vraies infractions et
affichage de la vitesse (§ 11), correction des catégories voiture / camion et
moto / vélo (§ 12). Les sections 3.1, 7, 8, 9 et 10 sont mises à jour en
conséquence.

---

## 1. Architecture et flux de données

| Membre | Modules | Rôle |
|---|---|---|
| 1 | `src/detection.py`, `models/best.pt` | YOLO11n entraîné par l'équipe (4 classes : bus, car, motorbike, truck) + ByteTrack (`model.track`, confiance 0,1) |
| 2 | `src/tracking_count.py`, `src/congestion.py` | IDs, sens, comptage sur une ligne horizontale, congestion |
| 3 | `src/speed.py`, `src/speed_estimation.py`, `src/video_loader.py`, `src/pipeline.py` | vitesse par homographie, `SpeedLimitChecker`, lecture vidéo |
| 4 | `src/main.py`, `violations.py`, `traffic_light.py`, `database.py`, `statistics.py`, `interface*.py`, `ui_*.py`, `rag.py`, `explainability.py`, `assistant.py`, `scenes.py`, `two_wheelers.py`, `config.py` | intégration, infractions, feu, historique, interface, RAG, explicabilité |

Flux d'une image (`AnalysisSession.run`, `src/main.py`) :

```
vidéo ─► VehicleDetector.track_frame (M1 : YOLO best.pt + ByteTrack)
      ─► VehicleTrackerCounter.update (M2 : IDs, sens, comptage au franchissement du CENTRE de la boîte)
      ─► SpeedEstimator (M3 : point au sol, homographie) ─► SpeedSmoother (médiane) ─► SpeedDisplay
      ─► feu (HSV réel / simulé / manuel, stabilisé) ─► feu rouge, vitesse, contresens, congestion
      ─► [option] TwoWheelerCheck : avis d'un modèle EXTERNE COCO sur les boîtes « motorbike »
      ─► SQLite (analyses, vehicles, events + captures) ─► tracks.csv, quality.json, two_wheelers.json
      ─► interface Tk (thread principal, file + verrou) ─► RAG / explicabilité (lecture de la base)
```

L'interface ne touche jamais au thread d'analyse : celui-ci dépose la dernière
image et les alertes, et Tk les lit toutes les 40 ms. Mesuré pendant les
analyses réelles : 958 à 1 690 tours de boucle Tk, l'interface reste
utilisable.

## 2. Fonctionnalités terminées et validées

**Détection et classification.**
- `best.pt` (inchangé, SHA-256 `e523a0a4…bc1f`), modèle **de l'équipe**.
- Nouveauté : vérification **optionnelle** des boîtes « motorbike » par un
  modèle **externe pré-entraîné** COCO (`yolo11n.pt`, Ultralytics, AGPL-3.0) :
  `src/two_wheelers.py`.
  - Avis possibles : « vélo probable », « moto confirmée » ou « non confirmé »,
    après au moins 2 vérifications concordantes.
  - L'avis **ne change ni la classe ni le comptage** de `best.pt`. Il est
    affiché « ext. » sur la vidéo et dans le tableau (seulement sur une boîte
    « motorbike »), et repris dans l'explication et dans `two_wheelers.json`.
  - Les motos ne sont **jamais** renommées en vélos.

**Comptage et suivi.**
- Un véhicule est compté une fois, quand le centre de sa boîte franchit la
  ligne. Sa catégorie et son sens sont ceux de l'image du franchissement.
- Les doublons suspects (deux IDs sur le même véhicule) sont mesurés et
  signalés (`quality.json`, Historique, statut de fin d'analyse).

**Vitesse.**
- États affichés : mesure, calcul en cours, hors zone, instable, **dernière
  mesure** (valeur conservée, marquée « dernière mesure »).
- Pas de km/h sans calibration. Une calibration non vérifiée donne des km/h
  marqués « * » / « ~ … est. » (estimations).
- Une vitesse indisponible est **expliquée** : scène non calibrée, jamais
  entré dans la zone, moins de 0,5 s dans la zone.

**Infractions** (toujours « potentielles », à vérifier par un humain) :
- feu rouge : ligne d'arrêt et état stabilisé ;
- vitesse indicative ou calibrée ;
- contresens par voie, sans doublon d'alerte ;
- congestion prolongée.

Chaque événement porte sa **nature** : Détection, Mesure calibrée, Estimation,
Simulation, Séquence contrôlée.

**Historique et exports.** SQLite persistant, CSV véhicules et événements,
rapport PDF, relecture de la vidéo et de la séquence d'un événement.

**RAG** (§ 4) et **explicabilité** (§ 5), accessibles dans l'interface.

**Interface**, 7 pages : tableau de bord, supervision vidéo (scène, fiche,
aperçu), infractions et événements, historique, assistant RAG, explicabilité,
paramètres.

### Corrections et ajouts de cette dernière phase

| # | Constat (sur données réelles) | Correction | Preuve |
|---|---|---|---|
| 1 | Le RAG ne savait pas répondre à « combien de véhicules ? », « quelles alertes ? » | questions sur les résultats : chiffres lus dans la base (`explain_analysis`), sources citées, règles RAG ajoutées seulement si utiles | `tests/test_assistant_analyse.py` (16) ; parcours réel § 3.3 |
| 2 | Vélos comptés « motorbike » sans aucune indication | limite affichée dans l'onglet Catégories et dans les explications ; avis optionnel du modèle externe | `tests/test_two_wheelers.py` (12), `tests/test_classes_modele.py` |
| 3 | Vitesse absente sans explication | `speed_unavailable_reason` dans l'explication du suivi | `tests/test_assistant_analyse.py` |
| 4 | Disque plein pendant une analyse : `tracks.csv` impossible à fermer, analyse restée **« running » pour toujours** (analyses 15 et 20 de la base de test) | fermeture protégée ; l'analyse est close « error » avec son message | `tests/test_fin_analyse_erreur_disque.py` (4 ; 3 échouent sans la correction) |
| 5 | Note des classes du modèle **coupée** sous le tableau des catégories | note placée avant le tableau | `test_note_des_classes_du_modele_visible_dans_l_onglet_categories` (géométrie réelle Tk) ; capture `docs/captures/final/02_*` |
| 6 | Avis externe affiché sur une boîte devenue « car » (Lysaker ID 341) | avis seulement sur une boîte « motorbike » | `test_pas_de_mention_externe_sur_une_boite_car` |
| 7 | Nature des événements dupliquée entre interface et assistant | `event_nature` déplacée dans `src/scenes.py`, partagée | tests existants de nature |

Modules des membres 1 à 3 : **aucune modification** (diff vide par rapport à
`f1e2485`). Le seul changement qui leur serait utile, `agnostic_nms` (§ 6),
est **proposé**, pas appliqué.

## 3. Résultats des tests et des vidéos

### 3.1 Tests automatiques

`.venv\Scripts\python.exe -m pytest -q -W error` (24/12/2026, après les § 11
et 12) : **516 réussis** en 2 min 01, aucun ignoré, aucun échec.
`git diff --check` : aucune erreur d'espace (avertissements de fins de ligne
seulement). Avant ces deux sections : 480 réussis.

Nouveaux tests de cette phase (non-régression) :
- `test_assistant_analyse.py` (16) ;
- `test_two_wheelers.py` (12) ;
- `test_fin_analyse_erreur_disque.py` (4) ;
- `test_nouvelles_videos.py` (31) ;
- `test_classes_modele.py` (5) ;
- et des ajouts dans `test_interface_final.py` et `test_speed_display_final.py` ;
- § 11 et 12 : `test_vitesse_supervision.py` (18), `test_scenes_infractions.py` (3),
  `test_categories.py` (10), `test_interface_final.py` (+1 : tableau des
  véhicules visible). `test_speed_overlay_and_scenes.py` : les deux nouvelles
  configurations ajoutées aux listes attendues (configurations, résolutions,
  catalogue de 18 scènes) ; les vérifications restent aussi strictes.

Aucun test existant n'a été supprimé, affaibli, ignoré (`skip`) ou marqué
`xfail`.

### 3.2 Analyses réelles (toutes les vidéos de `videos/input/`)

Commande : `python tools\tester_nouvelles_videos.py <scènes> --sans-video`
(même `AnalysisSession` que l'interface ; base
`results/tests_nouvelles_videos/historique.db`).

Les références sont des **comptages manuels** sur un balayage de la ligne.
Il n'existe **aucune annotation image par image** : la précision de la
détection n'est pas mesurée sur ces vidéos.

| Scène | Comptés (app) | Référence manuelle | Écart | Suivi (IDs ; < 1 s ; changements de classe) | Erreurs de classification observées | Alertes réelles | Calibration |
|---|---|---|---|---|---|---|---|
| Parking (démo) | 4 (2 ↓, 2 ↑) | 4 | 0 | 6 ; 1 ; 1 | ID 7 « truck » (voiture) | 2 vitesses indicatives (Estimation), 1 feu rouge (**Simulation**) | approximative (non vérifiée) |
| Parking vitesses | 4 | 4 | 0 | idem | idem | idem | approximative |
| A40 | 25 (17 ↓, 8 ↑) | ≈ 26 à 28 | −1 à −3 | 77 ; 50 ; 14 | doubles boîtes car/truck sur camions | 1 vitesse indicative | approximative (marquage) |
| A40 inversée (**séquence contrôlée**) | 24 (6 ↓, 18 ↑) | — | — | 70 ; 45 ; 19 | idem | 21 contresens (21 IDs distincts, **0 doublon**), 2 vitesses indicatives | approximative |
| Feu Gau-Bischofsheim | 2 | 2 franchissements visibles après l'entrée | 0 | 8 ; — ; 2 | — | **aucune** : feu réel lu en HSV (inconnu, jaune, rouge) ; aucun franchissement au rouge dans la vidéo | absente |
| Feu Shanghai | 4 | — | — | 18 ; — ; 10 | — | aucune (feu HSV rouge puis vert ; pas de ligne d'arrêt) | absente |
| Rue Munich | 4 | non établie (caméra à main) | — | 14 ; 8 ; 2 | — | aucune | absente |
| Cuttack (dense) | 0 | ≈ 30 véhicules visibles | **échec** | 120 ; 73 ; 8 | 1 à 4 détections par image | aucune | absente |
| E18 Ramsum | 35 (23 ↓, 12 ↑) | 36 | −1 | 54 ; 29 ; 17 | poids lourds en partie « car » | aucune | approximative : km/h estimés 70 à 118 |
| E63 Tampere | 8 | ≈ 12 à 13 | −4 à −5 | 33 ; 16 ; 3 | véhicules éloignés manqués | aucune | absente |
| Gaithersburg (feux) | 12 | ≈ 20 (pelotons) | ≈ −8 | 30 ; 9 ; 1 | occultations dans les pelotons | aucune (feu HSV : rouge 1923 images, vert 47) | absente |
| Montréal Pie-IX | 7 | ≈ 9 à 10 | −2 à −3 | 79 ; 39 ; 16 | arbre « car », cyclistes « motorbike » | aucune | absente |
| Tioumen | 15 | ≈ 13 à 16 | ≈ 0 | 54 ; 28 ; 18 | poubelle et cycliste « motorbike » | aucune | absente |
| La Crosse (drone) | 0 | ≈ 9 | **échec** | 4 ; 0 ; 0 | vue de drone hors domaine | aucune | absente |
| Lysaker (dense) | 46 (24 ↓, 22 ↑) | ≈ 48 | −2 | 128 ; 56 ; 20 | bus articulés non détectés, bus/camion « car » | aucune | absente |
| San Francisco | 7 | ≈ 12 (incertain) | ≈ −5 | 125 ; 78 ; 54 | bus « truck », vélo « motorbike » | aucune | absente |

**Non-régression.** Les 8 anciennes scènes donnent exactement les résultats
de `RAPPORT_CORRECTIONS.md` § 12 (comptages, IDs, événements).

**Cohérence des chiffres** (script de contrôle, 12 scènes) : 0 écart entre
- le résumé de l'analyse ;
- `analyses.total_count` ;
- les IDs comptés de `tracks.csv` ;
- la table `vehicles` ;
- les exports CSV ;
- les événements SQLite.

Les totaux par catégorie et par sens concordent aussi.

**Doublons de comptage** (8 cas signalés, revus à l'image) :
- 4 vrais doublons : SF image 109 (car + truck sur un camion), SF image 754,
  Lysaker image 360 (voiture + remorque), A40 image 655 ;
- 2 faux (deux vrais véhicules sous une boîte fusionnée) ;
- 2 indécis.

**Seuil de confiance.** Un rejeu de `tracks.csv` à 0,1 / 0,2 / 0,25 / 0,3 /
0,35 donne une erreur cumulée de 34,5 / 36,5 / 37,5 / 37,5 / 38,5 véhicules :
le seuil 0,1 actuel est **conservé** (le relever supprime de vrais véhicules).

**Vérification des deux-roues** (modèle externe, comptages inchangés) :

| Scène | Vélo probable | Moto confirmée | Non confirmé | Commentaire |
|---|---|---|---|---|
| San Francisco | #354 | — | #13, #426 | le cycliste #354 est bien un vélo (vérifié à l'image) |
| Montréal | #10, #304 | — | 3 | 3 cyclistes avec moins de 2 vérifications |
| Tioumen | #51, #54, #81, #109 | — | 4 (poubelle) | |
| Lysaker | — | #23 | — | vraie moto |
| Cuttack | — | 14 | 23 | **aucun faux « vélo » sur une vraie moto** |
| Munich | — | — | 1 | |

### 3.3 Parcours réel de l'interface

Vraie fenêtre Tk, vraies vidéos, `best.pt`, modèle externe, base temporaire
(script de parcours, 24/12/2026). Captures dans `docs/captures/final/` (chemins
locaux masqués).

| Étape | Résultat |
|---|---|
| Vidéo manquante | boîte « Vidéo manquante » |
| SF, lancement, vidéo, boîtes, IDs, classes | analyse terminée : 1050 images, 7 comptés, avertissement « 2 doubles comptages possibles » ; tableau : `motorbike (vélo probable, ext.)` pour #354 |
| Onglet Catégories | note des classes du modèle + statut du modèle externe visibles (capture 02) |
| Feu Gau (HSV réel) | état « INCONNU » puis jaune et rouge ; 2 comptés ; 0 alerte |
| Parking | feu « simulé », 4 comptés, 3 alertes |
| Événements | colonne Nature : Estimation, Simulation ; capture et « Expliquer » fonctionnent |
| Explicabilité, cycliste #354 | classe best.pt, confiance 0,36 / 0,49 / 0,68, avis externe, vitesse « non disponible — scène NON calibrée » |
| Historique, export CSV véhicules et événements, rapport PDF | fichiers créés (510 o, 1 649 o, PDF) |
| RAG « Combien… ? » (SF) | 7 ; car 5, bus 1, truck 1 ; 6 ↓ 1 ↑ (= base) |
| RAG « Quelles alertes… ? » (parking) | 3 alertes avec natures + règles citées |
| Changement de scène après une analyse | compteurs remis à « — » (aucune donnée de l'analyse précédente affichée) |

Le premier parcours a échoué **à cause du disque plein** (0 octet libre, voir
§ 8). C'est ce qui a révélé la correction n° 4. Le second parcours est complet.

## 4. Fonctionnement du RAG

- **Sources** : `docs/rag/sources.json`.
  - Technique : README, `docs/RAG.md`, `docs/EXPLICABILITE.md`.
  - Réglementaire et pédagogique : dossiers **vides**, car aucun texte officiel
    n'a été fourni.
- **Indexation** : découpage par section, TF-IDF local (numpy), base vectorielle
  dans `results/rag_index` (124 passages après la mise à jour de la
  documentation du 24/12/2026).
- **Recherche** : cosinus, seuil de pertinence.
- **Génération** :
  - par défaut, aucun LLM : mode « recherche documentaire » (passages cités) ;
  - en option, `llm_backend: "ollama"` (`qwen2.5:1.5b` local) ;
  - une réponse du LLM sans citation valide **n'est pas affichée** (retour au
    mode extractif avec un avertissement) ;
  - LLM injoignable : mode extractif et avertissement.
- **Questions sur une analyse** (« combien ? », « quelles catégories ? »,
  « quelles alertes ? ») :
  - les chiffres viennent de SQLite (`explain_analysis`), jamais d'un modèle ;
  - les questions de règle (« comment ? », « quelle règle ? ») restent
    documentaires ;
  - sans analyse : « Aucune analyse n'est enregistrée ».
- **Vérifié le 24/12/2026** : Ollama démarré temporairement puis arrêté.
  - « Quelle est la règle du feu rouge ? » : réponse rédigée par le LLM, citant
    [1] (README § 6).
  - « Comment fonctionne le comptage ? » : réponse du LLM rejetée (citation
    invalide), passages affichés.
  - URL injoignable : mode extractif et avertissement.
  - Question hors sujet (capitale de l'Australie) : « information
    insuffisante », aucune source.
- **Clés** : aucune clé API ; aucun service payant.

## 5. Fonctionnement de l'explicabilité

**Explications fondées sur les données et les règles** (`src/explainability.py`).
Chaque ligne indique sa source : YOLO best.pt, ByteTrack, tracks.csv, table
events, configuration. Elles couvrent :
- pourquoi une catégorie (classe et confiance par image, changements de classe
  présentés comme une incertitude du modèle, limite des 4 classes) ;
- pourquoi une alerte (règle, seuil, zone, ligne, nombre de mesures, nature,
  « potentielle ») ;
- pourquoi une vitesse est estimée ou indisponible ;
- l'avis du modèle externe, présenté comme tel.

**Explication du réseau de neurones.** La carte d'occlusion est **expérimentale**
et séparée (baisse de confiance quand on masque une zone). Grad-CAM et EigenCAM
ne sont **pas** utilisés dans l'interface (EigenCAM étudié et écarté, voir
`docs/EXPLICABILITE.md`).

Une donnée absente est affichée « non enregistrée » : aucune justification
n'est inventée.

## 6. Limites et améliorations futures

| Limite | Cause | Ce qu'il faudrait | Dépend de |
|---|---|---|---|
| Vélo compté « motorbike » | `best.pt` n'a pas de classe vélo | annoter des vélos (≈ 300 à 500 boîtes), réentraîner une **nouvelle** version (sans écraser `best.pt`), évaluer sur un jeu de test annoté | **annotations + décision d'équipe** (entraînement non lancé, sur instruction) |
| km/h non validés | aucune calibration physique (mesure terrain, radar, GPS) | mesurer 4 points au sol et une distance connue, puis contrôler avec un véhicule de vitesse connue | **calibration physique** |
| Feu rouge réel | aucun franchissement au rouge réel filmé | vidéo d'un carrefour réel avec franchissements | **données** ; la règle est validée sur simulation, et la lecture du feu sur 3 vraies vidéos |
| Contresens réel | seulement la séquence **contrôlée** (A40 inversée) | vidéo réelle avec un contresens | **données** |
| Doublons car/truck sur les camions | NMS par classe de YOLO | `agnostic_nms=True` dans `detection.py` : paires suspectes 13 → 4 (A40), 38 → 12 (SF), 11 → 4 (Tioumen), comptages inchangés sauf SF (+1 truck) | **membre 1** (proposition, non appliquée) |
| Vues de drone, scènes très denses (La Crosse, Cuttack) | hors du domaine d'entraînement | données d'entraînement de ce type | **annotations** |
| Bus articulés manqués, bus « truck » | dataset | plus d'exemples annotés | **annotations** |
| Précision de détection non mesurée sur les vidéos | pas d'annotation image par image | annoter quelques centaines d'images | **annotations** |
| RAG sans texte réglementaire | aucun document officiel fourni | ajouter le Code de la route (PDF) dans `docs/rag/reglementaire/` | **décision d'équipe** |
| Retrouvage TF-IDF lexical | aucun modèle d'embeddings par défaut | `embedding_backend: "ollama"` (`bge-m3`), déjà prévu | choix de configuration |

## 7. Fichiers modifiés depuis `f1e2485` (non commités)

**Code (membre 4) :**
- `config.py` (+ `speed.limit_source`, `two_wheeler_check.count_bicycles_separately`)
- `src/main.py`, `src/interface.py`, `src/interface_xai.py`, `src/statistics.py`
  (`VehicleAggregator.class_counts`)
- `src/assistant.py`, `src/explainability.py`, `src/scenes.py`
- `src/two_wheelers.py` et **`src/categories.py`** (nouveaux)

**Configurations :**
- `configs/scenes.json` (18 scènes)
- `configs/nouv_*.json` (8) et **`configs/infra_contresens_jiangsu_s238.json`,
  `configs/infra_feu_chantier_ottawa.json`** (nouveaux)
- `configs/autoroute_a40.json`, `configs/parking_vitesses.json`,
  `configs/nouv_autoroute_e18_ramsum.json`, `config.demo.json` : `limit_source`
  (et `demo_limit` pour `config.demo.json`)
- `configs/rue_munich_sendling.json`, `configs/trafic_dense_cuttack.json` :
  `two_wheeler_check` ajouté

**Tests :**
- nouveaux : `test_assistant_analyse.py`, `test_two_wheelers.py`,
  `test_fin_analyse_erreur_disque.py`, `test_nouvelles_videos.py`,
  `test_classes_modele.py`, **`test_vitesse_supervision.py`,
  `test_scenes_infractions.py`, `test_categories.py`** ;
- complétés : `test_interface_final.py`, `test_speed_display_final.py`,
  `test_speed_overlay_and_scenes.py`.

**Outils :** `tools/tester_nouvelles_videos.py` (+ option `--dossier`, mesures
de catégorie), `tools/diagnostic_velo_moto.py`, **`tools/diagnostic_categories.py`**.

**Documentation :**
- `README.md`, `RAPPORT_FINAL_PROJET.md` ;
- `RAPPORT_CORRECTIONS.md` (sections 14, 15 et 16 ajoutées) ;
- `docs/RAG.md`, `docs/EXPLICABILITE.md`, `docs/NOUVELLES_VIDEOS.md` (§ 11 ajouté) ;
- **`docs/PLAN_REENTRAINEMENT_CATEGORIES.md`**,
  **`docs/verification_categories/etiquettes_manuelles.json`** (nouveaux) ;
- `docs/captures/final/` (captures 12 à 18 ajoutées), `docs/captures/nouvelles/`,
  `docs/captures/diagnostic_velo_moto/` (JPEG, chemins masqués).

**Git :** `.gitignore` (ajout de `models/externe/`).

**Non modifiés :** modules des membres 1 à 3 (`git diff f1e2485` vide sur
`detection.py`, `tracking_count.py`, `speed.py`, `speed_estimation.py`,
`pipeline.py`, `congestion.py`, `video_loader.py`, `violations.py`,
`traffic_light.py`) ; `models/best.pt` (SHA-256 `e523a0a4…bc1f` vérifié) ;
`.env` ; vidéos et datasets existants.

Les vidéos (`videos/input/`, dont `nouvelles/infractions/`), les résultats
(`results/`) et le modèle externe (`models/externe/`) sont ignorés par Git.

## 8. Ce qui n'a pas pu être vérifié

- **Précision de la détection** sur les vidéos réelles : pas d'annotation image
  par image. Les références sont des comptages manuels approximatifs ;
  l'étiquetage du § 12 ne porte que sur les véhicules **comptés** (les
  véhicules manqués n'y figurent pas).
- **km/h réels** : aucune référence physique (radar, GPS, distance mesurée).
- **Feu rouge, contresens et excès de vitesse sur une scène réelle** : aucune
  vidéo libre trouvée montrant une vraie infraction exploitable (§ 11). Ils sont
  démontrés sur une simulation et une séquence contrôlée, **présentées comme
  telles** ; les scènes réelles servent de témoins sans infraction.
- **Clone neuf** (sans vidéos ni modèle externe) : non réexécuté.
- **Disque** : plein pendant une partie des essais du 24/12 (voir § 3.3) ;
  l'espace libre a ensuite varié de 260 à 151 Go sans lien avec ce projet
  (quelques Mo écrits). Aucun résultat existant n'a été supprimé.
- **Exception Tk ignorée** observée une fois pendant un parcours réel
  (« main thread is not in main loop » à la libération d'images d'aperçu) :
  non reproduite par les tests ni par les autres parcours, cause non
  identifiée, sans effet visible.

## 9. Scénario de démonstration (8 minutes)

| Temps | Action | Ce qu'on montre | Message clé |
|---|---|---|---|
| 0:00 | `python -m src.main`, scène « Parking (démo) », **Lancer** | boîtes, IDs, catégories stables, feu **simulé**, compteurs | feu simulé, annoncé |
| 1:00 | onglet **Véhicules et vitesses** | « Vitesse affichée (lissée) », Max / Médiane (brutes), « Statut vitesse », ligne « Limite DÉMONSTRATION … source … dépassement ESTIMÉ » | pas de km/h inventés |
| 1:45 | page **Infractions**, alerte, **Voir la séquence**, **Expliquer** | ID, temps vidéo, règle, mesures, capture, nature (Estimation / Simulation) | une alerte est potentielle |
| 2:45 | scène « Nouvelle - Autoroute E18 » (laisser tourner 20 s) | `~N km/h est.`, statuts « calcul en cours », « hors zone », « dernière mesure » | calibration approximative documentée (§ 11.3) |
| 3:30 | scène « Infraction ? - Pont de Yongli (Jiangsu) » | vraie caméra de trafic, 3 voies à sens vérifié, **0 alerte contresens** | témoin réel sans infraction ; le contresens annoncé n'est pas dans la vidéo |
| 4:15 | scène « A40 inversée (séquence contrôlée) » | 21 alertes contresens, 0 doublon | séquence **contrôlée**, pas un cas réel |
| 5:00 | scène « Nouvelle - Multi-catégories (San Francisco) », onglet **Catégories** | catégorie unique par véhicule (plus d'alternance car/truck), note des 4 classes ; avis externe sur le cycliste | limites du modèle assumées |
| 6:00 | **Assistant RAG** : « Combien de véhicules ont été comptés ? », « Y a-t-il eu des contresens ? » (Jiangsu) | chiffres de la base + sources citées | aucune donnée inventée |
| 7:00 | **Historique**, export CSV, rapport PDF ; limites (§ 6, § 11, § 12) | persistance ; ce qui demande données réelles et réentraînement | traçabilité et honnêteté |

### Commandes pour reproduire

```powershell
cd C:\Projet_Comptage_de_vehicule_avec_yolo\Projet\vehicle-monitoring
.venv\Scripts\activate
python -m pytest -q -W error                      # 516 tests attendus
git diff --check
python -m src.rag build                           # (re)construire l'index RAG
python -m src.main                                # interface
python -m src.main --headless --video videos\input\car-detection.mp4 --config config.demo.json
python tools\tester_nouvelles_videos.py --sans-video                     # 8 nouvelles scènes
python tools\tester_nouvelles_videos.py infra_contresens_jiangsu_s238 infra_feu_chantier_ottawa --sans-video
python tools\tester_nouvelles_videos.py autoroute_a40 nouv_autoroute_e18_ramsum nouv_trafic_dense_e18_lysaker nouv_intersection_montreal_pie_ix nouv_multi_categories_san_francisco nouv_intersection_tioumen trafic_dense_cuttack --sans-video --dossier results\tests_categories
python tools\diagnostic_categories.py autoroute_a40 results\tests_nouvelles_videos\autoroute_a40\analysis_0013\tracks.csv
python -m src.rag ask "Quelle est la règle du feu rouge ?"
```

Les vidéos d'infractions se placent dans `videos/input/nouvelles/infractions/`
(sources et licences : `docs/NOUVELLES_VIDEOS.md`, § 11). Modèle externe
optionnel : README, section 3.

## 10. Bilan

| Fonctionnalité | Validé sur vidéo réelle | Validé en simulation | Fonctionne avec limites | Non validé |
|---|---|---|---|---|
| Détection (best.pt, 4 classes) | ✅ 18 scènes ; 131 véhicules comptés distincts étiquetés : 123 bien classés | — | camions → car/bus (7 sur 9), bus → car (1 sur 2) ; drone et scènes très denses en échec | précision image par image |
| Catégorie unique par véhicule | ✅ 9 analyses : comptages identiques, étiquettes qui changent 730 → 75 (7 vidéos), 0 alerte de catégorie différente de la base | ✅ `test_categories.py` | ne corrige pas l'erreur du modèle | — |
| Vélos comptés à part (modèle externe, optionnel) | ✅ 5 scènes : 6 IDs passés en « bicycle », moto de Lysaker conservée, aucun double compte | ✅ | 7/7 avis vélo corrects mais 1 vélo déclaré moto, avis sensible aux images vérifiées ; aucun vélo ne franchit la ligne dans ces vidéos ; désactivé par défaut | comptage réel d'un vélo |
| Suivi et comptage | ✅ écarts −1 à −5 sur 8 scènes avec référence | ✅ | 4 doubles comptages sur 135 (boîtes géantes, changement d'ID) ; fragmentation des IDs | — |
| Vitesse (affichage, statuts, limite et source) | ✅ E18, A40, parking : statut par véhicule, valeur = étiquette vidéo, Max/Médiane = base et CSV | ✅ | calibrations **approximatives** : km/h estimés | km/h exacts (aucune référence) |
| Feu (HSV / simulé / manuel) | ✅ lecture réelle : Gau, Shanghai, Gaithersburg | ✅ | caméra mobile (Ottawa, Shanghai) : ROI fixe perdue | accord image par image |
| Feu rouge (infraction) | témoin réel : véhicule arrêté au rouge (Ottawa), **non probant** (caméra mobile) ; Gau : 0 alerte | ✅ parking (Simulation) | — | **aucun franchissement réel au rouge** |
| Contresens | témoins réels sans infraction : Jiangsu, A40 (0 fausse alerte) | ✅ A40 inversée (séquence contrôlée) : 21 alertes, 0 doublon | — | **aucun contresens réel** |
| Excès de vitesse | — | ✅ | alertes « indicatives » sur E18/A40/parking (calibration non vérifiée, limite DEMO) | **excès vérifié** |
| Historique, exports CSV, PDF | ✅ parcours Tk réels ; vitesses et catégories identiques base / CSV / tableau | ✅ | — | — |
| RAG (documents + résultats) | ✅ réponses sur Jiangsu, Ottawa, E18, SF depuis la base, sources citées | ✅ | aucun texte réglementaire ; TF-IDF lexical | — |
| Explicabilité | ✅ alerte, cycliste, catégorie (règle et mode vélo attribué au modèle externe) | ✅ | occlusion expérimentale | Grad-CAM (écarté) |
| Interface | ✅ 7 pages, arrêt en cours d'analyse, tableau des véhicules visible (corrigé) | ✅ | — | — |

**Prêt à présenter : oui**, en présentant les limites comme telles : aucune
infraction réelle filmée, km/h estimés, erreurs camion/bus du modèle, vélo
seulement par un avis externe optionnel.

Il reste, hors de mon périmètre :
- **données** : une vidéo libre à caméra fixe montrant un vrai franchissement
  au rouge, un vrai contresens, ou un véhicule de vitesse connue (§ 11.4) ;
- **décision et annotations d'équipe** pour un modèle à 5 classes et une
  meilleure séparation car / truck / bus
  (`docs/PLAN_REENTRAINEMENT_CATEGORIES.md`) ;
- **calibration physique** pour des km/h vérifiés ;
- **membre 1** : `agnostic_nms` évalué (§ 12.3), **non recommandé** en l'état ;
- **équipe** : relire puis commiter (aucun commit ni push n'a été fait).

## 11. Recherche de vraies infractions et affichage de la vitesse (24/12/2026)

### 11.1 Sources

Recherche sur Wikimedia Commons seulement (licence et auteur sur la page de
chaque fichier), par catégories (« Wrong-way driving », « Traffic violations »,
« Dashcam videos ») et par mots-clés ; la recherche plein texte a souvent été
refusée (« too busy ») et n'a pas été contournée. Détails, empreintes et
formats : `docs/NOUVELLES_VIDEOS.md`, § 11.

### 11.2 Par vidéo : observation manuelle et résultat de l'application

| Vidéo (licence) | Infraction observée à la main | Alerte produite / manquée | Fausses alertes | Vitesse affichée | Calibration | Limites |
|---|---|---|---|---|---|---|
| Jiangsu S238, caméra de trafic (domaine public) | **aucune** : le contresens et la collision annoncés par le titre ne sont pas dans les 84,8 s | aucune attendue, aucune produite ; 22 comptés | **0** contresens ; 0 double comptage | « indisponible : scène non calibrée » | absente | une boîte « bus » fixe sur le séparateur béton (78 s, non comptée) |
| Ottawa, feu de chantier (CC0) | **aucune** : voiture **arrêtée au rouge** (feu rouge 20 s, panneau « STOP HERE ON RED SIGNAL ») | aucune attendue, aucune produite ; 8 comptés | 0 alerte, mais **non probant** : feu lu « rouge » seulement au début (caméra à la main, zoom) ; voiture arrêtée comptée par effet de zoom, cônes pris pour un camion | indisponible (non calibrée) | absente | caméra mobile ; ligne d'arrêt matérielle non visible |
| Tirana (CC BY 4.0) | aucune (passages au jaune, aucun après le rouge) | non analysée | — | — | — | caméra à la main, ligne d'arrêt hors champ |
| Police israélienne, drone (CC BY-SA 3.0) | oui, mais ligne continue, bande d'arrêt d'urgence, téléphone : hors des 3 règles | non exploitable | — | — | — | caméra mobile |
| Gaithersburg (déjà au catalogue) | non vérifiable (ligne d'arrêt de l'approche au rouge invisible ; tourne-à-droite au rouge autorisé dans le Maryland sauf panneau) | 0 | 0 | indisponible | absente | — |
| E18 Ramsum | aucun excès vérifiable (pas de panneau) | 0 alerte | 0 | 71,7 à 118,2 km/h **estimés** (médianes par véhicule) | approximative (§ 11.3) | limite 110 = valeur usuelle, DEMO |
| A40 Dortmund | aucun excès vérifiable | 1 alerte **indicative** (ID 42, image 268, 113,9* km/h) | indicative, non confirmée | estimée | approximative (§ 11.3) | panneau lu « probablement 100 », non confirmé |

### 11.3 Vitesse : méthode, points de référence, incertitude

- **Temps** : temps **vidéo** = index de l'image / fps du fichier (pas le temps
  de traitement) ; fps lu dans chaque vidéo (`quality.json : time_basis`).
- **Point au sol** : milieu du bas de la boîte ; homographie image → mètres
  **propre à chaque scène** (aucune calibration réutilisée d'une autre vidéo ;
  `parking_vitesses` et `config.demo.json` portent sur la même vidéo).
- **E18 Ramsum** : coins (467,380), (687,380), (613,820), (0,820) ; largeur 7 m
  = 2 voies × 3,5 m (**hypothèse**) ; longueur 44,5 m déduite des tirets
  (période 3 m + 9 m = 12 m, **hypothèse** non confirmée par la norme
  norvégienne N302 consultée en ligne, qui ne donnait pas ces dimensions).
- **A40** : marquage allemand normalisé (tirets 6 m + 12 m, voies de 3,5 m),
  contrôlé sur deux tirets non utilisés (écart 0,2 m), étendu à 20 m × 65 m.
- **Incertitude** : non mesurée faute de référence. Une erreur de x % sur une
  dimension supposée donne x % d'erreur **systématique** sur toutes les
  vitesses de la scène ; s'y ajoute le tremblement de la boîte (médiane
  glissante sur 5 mesures, valeur tenue 0,5 s, valeurs > 250 km/h rejetées).
  Les km/h restent donc marqués « estimés » (`*`, « ~ … est. »).
- **Limite** : affichée avec sa **source** (`speed.limit_source`) et la mention
  « DÉMONSTRATION » ; un dépassement est dit « ESTIMÉ (indicatif) » tant que la
  calibration n'est pas vérifiée, « non applicable » sans calibration.
- **Cohérence** : « Vitesse affichée (lissée) » = valeur de l'étiquette vidéo
  (même `SpeedDisplay`) ; « Max (brute) », « Médiane (brute) », « Mesures » =
  agrégats des vitesses brutes, **identiques** à la table `vehicles` et à
  l'export CSV (contrôle E18 : 20 véhicules, 0 écart).

### 11.4 Ce qui manque pour une validation sur le terrain

- **Feu rouge** : vidéo à caméra fixe montrant le feu qui commande la voie, la
  ligne d'arrêt et un véhicule qui la franchit au rouge.
- **Contresens** : vidéo réelle (non inversée) d'un véhicule contre un sens
  autorisé vérifiable.
- **Excès de vitesse** : panneau lisible **et** référence de vitesse (radar,
  GPS d'un véhicule témoin, distances au sol mesurées sur place).

### 11.5 Corrections de l'application (constatées au parcours réel)

| Constat | Correction | Preuve |
|---|---|---|
| Vitesse sans statut par véhicule dans la supervision | colonne « Statut vitesse » (calibrée / estimée / dernière mesure / indisponible + raison) ; valeur affichée = étiquette vidéo | `test_vitesse_supervision.py` |
| Limite affichée sans source ni nature | `speed.limit_source`, ligne « Limite » (DÉMONSTRATION, source, dépassement ESTIMÉ ou VÉRIFIÉ) | idem ; configurations livrées |
| « Limite 50 km/h … dépassement estimé » sur une scène **sans calibration** | « non applicable : scène non calibrée » | `test_ligne_limite_source_et_nature` |
| Max / Médiane (brutes) et valeur affichée (lissée) indiscernables | en-têtes « (lissée) » / « (brute) » | test sur la vraie fenêtre Tk |
| **Tableau des véhicules invisible** (notes trop longues : 228 px sur 259) | textes raccourcis, police réduite | `test_tableau_des_vehicules_reste_visible_avec_les_notes_de_vitesse` ; capture 12 |

Parcours réel de l'interface (base temporaire) : E18, Ottawa (dont **arrêt**
en cours d'analyse : statut « arrêtée », 201 images), Jiangsu, parking ;
événements (ID, temps vidéo, règle, observations, capture), explication,
tableau de bord, historique, export CSV (510 o et 1 690 o), PDF, RAG
(« Y a-t-il eu des contresens ? » sur Jiangsu : « aucune alerte n'a été
enregistrée », sources citées). Captures 12 à 16.

## 12. Catégories : voiture / camion et moto / vélo (24/12/2026)

### 12.1 Diagnostic sur les vidéos réelles

Étiquetage **manuel** des 135 véhicules comptés de 6 vidéos à partir de
l'image du franchissement (`docs/verification_categories/etiquettes_manuelles.json`,
outil `tools/diagnostic_categories.py`). Ce n'est pas une vérité terrain
complète : les véhicules jamais comptés n'y figurent pas.

| Scène | Image | ID | Classe comptée (score) | Observé | Origine de l'erreur |
|---|---|---|---|---|---|
| A40 | 477 | 52 | car (0,88) | camion | **modèle** (car majoritaire : 201 images sur 257) ; la boîte « truck » du même camion (IDs 109, 115) est fragmentée par le **suivi** |
| A40 | 592 | 83 | car (0,93) | camion | modèle (+ boîte truck #119, #145) |
| A40 | 711 | 141 | car (0,93) | camion | modèle (+ boîtes truck #155, #168, #177, #190) |
| A40 | 652 / 667 | 173 / 174 | truck / truck | **un seul** camion | **comptage** : deux boîtes géantes sur un camion proche → double comptage |
| E18 | 299 | 26 | bus (0,70) | camion | modèle |
| E18 | 417 | 63 | bus (0,89) | camion | modèle |
| E18 | 1293 | 155 | car (0,48) | camion-citerne | modèle |
| Lysaker | 907 | 436 | car (0,18) | bus | modèle |
| Lysaker | 895 | 463 | car | même bus | boîte géante de 3 images → double comptage |
| San Francisco | 95 / 124 | 4 / 26 | car (0,70) / truck | **un seul** camion | modèle (car) + double boîte car/truck → double comptage |
| San Francisco | 665 / 753 | 250 / 351 | car / car | même SUV | **suivi** : changement d'ID derrière un cycliste → double comptage |
| Cuttack | — | 15 | motorbike | **vélo** | modèle (aucune classe vélo) ; avis externe « moto confirmée » (faux) |
| Cuttack | — | 49, 185, 192… | motorbike | piétons | modèle (hors domaine) ; boîtes « truck » géantes sur la foule |

Aucune erreur d'**annotation** n'a pu être établie : le jeu d'entraînement n'a
pas été réexaminé dans cette phase (seule la chaîne des classes l'a été au
§ 14 de `RAPPORT_CORRECTIONS.md`).

**Erreurs par catégorie** (131 véhicules distincts, doubles retirés) :

| Observé → compté | car | truck | bus | motorbike |
|---|---|---|---|---|
| car (119) | **119** | 0 | 0 | 0 |
| truck (9) | 5 | **2** | 2 | 0 |
| bus (2) | 1 | 0 | **1** | 0 |
| motorbike (1) | 0 | 0 | 0 | **1** |

Doubles comptages : 4 sur 135 (A40 #174, Lysaker #463, San Francisco #26 et #351).
Doubles boîtes (deux IDs, IoU ≥ 0,6, même image) : A40 24 paires dont 15 car/truck,
E18 11 (6), San Francisco 45 (25), Tioumen 14 (9 — dont des boîtes « truck » sur de
**vraies voitures** #165 et #181).

### 12.2 Décision de classe sur plusieurs images

- **Pour la catégorie comptée** : un vote pondéré par la confiance sur toutes
  les images de l'ID a été évalué sur les 135 véhicules. Il change 4 catégories
  (E18 #26 et #63 : bus → car, toujours faux ; San Francisco #26, un doublon :
  truck → bus ; #168 : bus → car, **devient faux**) : **0 correction**. Il n'est
  donc pas appliqué ; la catégorie comptée reste celle du franchissement
  (règle du membre 2, inchangée).
- **Pour l'affichage et la cohérence** (corrigé, `src/categories.py`) : avant,
  la vidéo montrait la classe de l'image courante (étiquette qui alterne car /
  truck) et les alertes enregistraient la classe de l'image de l'alerte. Désormais
  une seule catégorie par ID, partout : celle du comptage, figée, ou, avant le
  comptage, la classe la plus fréquente avec hystérésis (en cas d'égalité, la
  catégorie déjà affichée est gardée). La classe brute de chaque image reste
  dans `tracks.csv`.

Avant / après, mêmes vidéos, même `best.pt`
(`results/tests_nouvelles_videos` → `results/tests_categories`) :

| Scène | Comptés (avant = après) | Changements d'étiquette d'un même ID (IDs concernés) | Alertes dont la catégorie ≠ base |
|---|---|---|---|
| A40 | 25 (car 23, truck 2) | 109 → 10 (14 → 7) | 0 → 0 |
| E18 Ramsum | 35 (car 32, bus 2, truck 1) | 62 → 12 (17 → 9) | — |
| Lysaker | 46 (car 45, motorbike 1) | 55 → 1 (20 → 1) | — |
| Montréal | 7 | 97 → 6 (16 → 3) | — |
| San Francisco | 7 | 319 → 28 (54 → 20) | — |
| Tioumen | 15 | 58 → 8 (18 → 5) | — |
| Cuttack | 0 | 30 → 10 (8 → 4) | — |
| Parking (démo) | 4 | 2 → 0 (1 → 0) | **1 → 0** (ID 7 : alerte « truck », base « car » ; c'est une voiture) |
| A40 inversée | 24 | 125 → 8 (19 → 5) | 0 → 0 (23 alertes) |

Comptages, sens, IDs, vitesses par ID et alertes (type, ID, image, km/h) :
**identiques** avant et après. Une catégorie d'un ID **non compté** change :
A40 #115 (boîte doublon d'un camion, égalité car/truck) passe de truck à car.
Les erreurs de catégorie des véhicules comptés sont **les mêmes** : cette
correction rend la catégorie cohérente et stable, elle ne corrige pas le modèle.

### 12.3 `agnostic_nms` (évalué, non activé)

Évalué sans modifier `src/detection.py` (membre 1), sur les 6 vidéos étiquetées :

| Mesure | Résultat |
|---|---|
| Erreurs de catégorie des véhicules comptés | **inchangées** (mêmes camions mal classés) |
| Doubles boîtes car/truck | A40 15 → 0, E18 6 → 0, SF 25 → 2, Tioumen 9 → 0 |
| IDs dont la classe change | A40 14 → 5, E18 17 → 9, SF 54 → 31, Tioumen 18 → 10 ; Lysaker, Montréal ≈ |
| Doubles comptages | inchangés, sauf San Francisco **+1** (le trolleybus compté une 2e fois, en « truck ») |
| Véhicules fusionnés | aucun véhicule de référence perdu ; détection seule (1 image sur 10, 4 vidéos) : les 72 boîtes supprimées (7 + 6 + 48 + 11) recouvraient toutes (IoU ≥ 0,7) une boîte gardée sur le même objet |
| Classe gardée | celle de plus forte confiance, parfois **fausse** : voiture blanche → « motorbike » (Cuttack, 2 fois), camion → « car » (Lysaker) |

Conclusion : pas de fusion de véhicules proches observée, mais aucun gain sur
les catégories et un double comptage de plus. **Non recommandé** en l'état ;
décision laissée au membre 1.

### 12.4 Vélo / moto : mode complémentaire explicite

- **Provenance** : `models/externe/yolo11n.pt`, modèle Ultralytics pré-entraîné
  sur COCO (licence **AGPL-3.0**), **pas** entraîné par l'équipe ; SHA-256 dans
  le README (section 3).
- **Fiabilité vérifiée à l'image** (6 scènes) : 7 avis « vélo probable », **7
  corrects** (5 cyclistes distincts : un cycliste de Tioumen a 4 IDs) ; 14
  « moto confirmée » vérifiées, toutes de vraies motos. Erreurs : un vélo de
  Cuttack (#15) déclaré « moto confirmée », un cycliste de Montréal (#67)
  « non confirmé ». L'avis dépend des images vérifiées (Tioumen #109 :
  « vélo probable » puis « non confirmé » d'une exécution à l'autre).
- **Mode** `two_wheeler_check.count_bicycles_separately: true` (exige
  `enabled`) : un véhicule dont la catégorie est « motorbike » et l'avis
  « vélo probable » est rangé dans `bicycle` (vidéo, tableau, comptage, base,
  CSV, PDF, RAG), **retiré** de `motorbike` : même ID, jamais compté deux
  fois ; une voiture ne devient jamais un vélo. Sans modèle externe, le mode est
  inactif et le statut le dit. L'explication et le RAG attribuent « bicycle » au
  modèle externe.
- **Essai réel** (5 scènes) : San Francisco #354, Montréal #10 et #304,
  Tioumen #51, #54 et #81 passent en `bicycle` ; la moto de Lysaker (#23,
  comptée) reste `motorbike` ; comptages **inchangés**, car aucun de ces vélos
  ne franchit la ligne de comptage. Aucun comptage réel de vélo n'a donc pu être
  validé.
- **Décision** : mode implémenté et testé, **désactivé par défaut** et dans
  toutes les configurations (échantillon trop petit, un vélo pris pour une moto,
  avis instable). Une vraie classe vélo demande un réentraînement :
  `docs/PLAN_REENTRAINEMENT_CATEGORIES.md` (aucun entraînement lancé).

---

## 13. Modèle 5 classes, doubles comptages et erreur Tkinter (24/12/2026, nuit, non commité)

Cette section complète les précédentes sans les réécrire. Pour l'état final,
elle prime sur les § 3.1, 9 et 10 (nombre de tests, commandes, bilan).

### 13.1 Ce qui fonctionne réellement, ce qui est simulé, ce qui reste limité

| Élément | Fonctionne réellement (mesuré sur vraie vidéo / vraie interface) | Simulé ou contrôlé | Limites restantes |
|---|---|---|---|
| Détection `best.pt` (4 classes, **défaut**) | oui, 18 scènes | — | rappel faible sur le jeu de test indépendant (mAP50 0,090) ; camions et bus souvent manqués ; aucune classe vélo |
| Détection `best_5classes_v1.pt` (**expérimental**, sélectionnable) | oui : jeu de test indépendant + 7 analyses complètes + parcours de l'interface | — | meilleur sur les images de test (mAP50 0,395), mais pas meilleur partout en comptage (doubles sur le bus articulé de Lysaker, faux « motorbike » à Cuttack) ; vélo appris sur 207 boîtes seulement |
| Comptage d'un vélo qui franchit la ligne | oui, **un** cycliste réel (Tioumen, image 318) compté une fois en `bicycle` avec les deux modèles | — | configuration de test (ligne à y=740) ; avec la ligne d'origine (y=700), ce cycliste n'est pas compté (IDs fragmentés) ; un seul vélo observé |
| Comptage d'une moto qui franchit la ligne | oui, Lysaker #23 avec `best.pt` | — | le modèle 5 classes ne compte pas cette moto |
| Garde anti-double comptage | oui : 3 doubles réels évités (A40 #173, SF #26, Lysaker #463), vérifiés à l'image ; aucun vrai véhicule voisin retiré sur 28 analyses rejouées | tests synthétiques (11) | SF #351 (changement d'ID derrière un cycliste) **non corrigé** ; doubles du modèle 5 classes à Lysaker et Cuttack non couverts |
| Erreur Tkinter « main thread is not in main loop » | cause reproduite puis supprimée ; parcours réel avec fermeture pendant une analyse : **0** exception | — | — |
| Feu rouge, contresens | lecture HSV réelle ; témoins réels sans infraction | infractions : **simulation** (parking) et **séquence contrôlée** (A40 inversée) | aucune infraction réelle filmée |
| Vitesse | statuts et valeurs par véhicule, aucune vitesse sans calibration | limites marquées DÉMONSTRATION | km/h **estimés** (calibrations approximatives), aucun excès confirmé |

### 13.2 Jeu de données v2 et entraînement

- **Données** (`data/dataset_v2/`, non versionné, 1 628 images, 324 Mo,
  provenance image par image dans `data/dataset_v2/provenance.csv`) :
  - Roboflow « Vehicle Detection v2 » (CC BY 4.0), découpé **par caméra** ;
  - COCO val2017 (annotations humaines d'origine ; licences Flickr BY, BY-SA,
    BY-NC, BY-NC-SA, sans restriction connue, US Gov ; ND exclues) ;
  - images de 12 vidéos du projet (CC0, CC BY, CC BY-SA, domaine public) :
    boîtes proposées par deux modèles, **classes vérifiées à l'œil** sur
    planches.
- **Découpage par vidéo** : les 6 vidéos de test (A40, E18 Ramsum, E18
  Lysaker, San Francisco, Tioumen, Cuttack) ne fournissent **aucune** image
  d'entraînement ni de validation.
- **Boîtes** : entraînement bus 361, car 4 108, motorbike 3 813, truck 1 080,
  bicycle 207 ; validation bus 38, car 1 314, motorbike 328, truck 184,
  bicycle 21.
- **Entraînement réellement effectué et vérifié** : YOLO11n initialisé depuis
  `models/externe/yolo11n.pt` (COCO, AGPL-3.0), 80 époques, imgsz 640,
  batch 16, seed 0, déterministe, RTX 4060 Laptop. Il a été arrêté à l'époque 41
  par précaution pendant l'alerte disque (§ 13.7), puis repris avec
  `resume=True`. Validation finale (262 images) : P 0,705, R 0,474,
  mAP50 0,544, mAP50-95 0,401.
- **Fichiers** : `models/best_5classes_v1.pt` (SHA-256 `6a440ac7…7356929`),
  métadonnées versionnables dans `models/best_5classes_v1.json`, dossier
  d'entraînement `C:\Projet_Comptage_de_vehicule_avec_yolo\runs\detect\runs\v2\yolo11n_5classes`
  (hors dépôt, ignoré par Git). `models/best.pt` est **inchangé**
  (SHA-256 `e523a0a4…bc1f`, vérifié).
- **Licence** : certaines images COCO sont NC. Le modèle 5 classes est donc
  réservé à un usage non commercial (projet universitaire).

### 13.3 Comparaison sur le même jeu de test indépendant

Le jeu de test compte 66 images tirées des 6 vidéos de test. Il contient
850 boîtes, dont 846 objets ≥ 16 px évalués : bus 130, car 590,
motorbike 15, truck 104, bicycle 7. Les 181 zones de véhicules trop lointains
ou ambigus sont ignorées.

Ces boîtes viennent d'une **revue visuelle faite par un assistant d'IA** à partir de
propositions de modèles (`docs/verification_categories/verite_test_v2.json`).
Elles doivent être relues par un humain avant toute conclusion définitive.

Commande : `python tools\evaluer_modeles.py evaluer models\best.pt models\best_5classes_v1.pt`
(résultats dans `results/eval/eval_test_v2.json`).

**Global, seuil de confiance 0,25 :**

| Modèle | mAP50 | mAP50-95 | Vrais positifs | Véhicules manqués | Faux positifs |
|---|---|---|---|---|---|
| `best.pt` | 0,090 | 0,057 | 126 | 720 | 76 |
| `best_5classes_v1.pt` | **0,395** | **0,265** | 438 | 408 | 133 |

**Par catégorie, seuil 0,25 :**

| Classe (n) | `best.pt` P / R / AP50 | `best_5classes_v1.pt` P / R / AP50 |
|---|---|---|
| car (590) | 0,737 / 0,195 / 0,269 | 0,787 / 0,653 / 0,751 |
| bus (130) | 0,500 / 0,023 / 0,023 | 0,579 / 0,169 / 0,312 |
| truck (104) | 0,200 / 0,058 / 0,084 | 0,692 / 0,260 / 0,355 |
| motorbike (15) | 0,200 / 0,133 / 0,072 | 1,000 / 0,133 / 0,216 |
| bicycle (7) | — / 0 / 0 (classe absente) | 0,667 / 0,286 / 0,340 |

**Confusions principales (vérité → prédiction) :**

| Confusion | `best.pt` | `best_5classes_v1.pt` |
|---|---|---|
| truck → car | 16 | 13 |
| bus → car / truck | 11 / 8 | 2 / 3 |
| bicycle → motorbike | 3 | 0 |

**Rappel par vidéo, seuil 0,25 :**

| Vidéo | `best.pt` | `best_5classes_v1.pt` |
|---|---|---|
| A40 Dortmund | 0,14 | 0,66 |
| E18 Ramsum | 0,12 | 0,39 |
| E18 Lysaker | 0,22 | 0,69 |
| San Francisco | 0,12 | 0,41 |
| Tioumen | 0,36 | 0,73 |
| Cuttack | 0,02 | 0,18 |

**Au seuil 0,1 de l'application**, le modèle 5 classes obtient pour car
P 0,613 et R 0,739. Il a cependant plus de faux positifs (249 « car » sur le
fond, dont une partie sont probablement des véhicules lointains non annotés)
et plus de boîtes en double. Le modèle COCO d'origine (mAP50 0,524) n'est pas
comparable : la vérité de terrain a été construite à partir de ses
propositions, ce qui le favorise.

### 13.4 Comparaison au niveau du comptage (pipeline complet, garde active)

Commande : `python tools\tester_nouvelles_videos.py <scènes> --sans-video --modele <modèle> --dossier results\comparaison_v2\<nom>`.

| Vidéo | `best.pt` | `best_5classes_v1.pt` | Vérification à l'image du modèle 5 classes |
|---|---|---|---|
| A40 | 24 | 27 | camions mieux reconnus (2 truck + 2 en bus) |
| E18 Ramsum | 35 | 34 | camionnette jaune #15 comptée truck (faux) |
| E18 Lysaker | 45 | 53 | 2 vrais bus rouges comptés bus (car avec `best.pt`), mais des doubles (#346/#372, bus articulé #780/#677, #16/#119), une remorque #208 comptée car, et la moto #23 non comptée |
| San Francisco | 6 | 3 | trolleybus et véhicules lents non comptés |
| Tioumen | 15 | 16 | — |
| Cuttack | 0 | 14 | #51 « motorbike » faux ; doubles probables ; un bus #1496 compté truck |

**Décision** : le modèle 5 classes est nettement meilleur image par image, mais
**pas uniformément meilleur en comptage**. `best.pt` reste le modèle par défaut.
Le nouveau modèle est sélectionnable dans **Paramètres → Modèle de détection**
(« à valider »). L'ancien n'est pas retiré, et la page Supervision affiche la
note des classes du modèle utilisé.

### 13.5 Doubles comptages : garde anti-double (`src/count_guard.py`)

- **Principe** : `GuardedTrackerCounter` hérite de `VehicleTrackerCounter`
  (membre 2), qui n'est **pas modifié**. Au moment d'un franchissement, deux
  règles peuvent écarter l'ID :
  - **R1** : boîte éphémère (moins de 5 images) qui recouvre au moins 90 % d'un
    véhicule suivi depuis au moins 10 images ;
  - **R2** : recouvrement IoU ≥ 0,5 avec un ID déjà compté vu dans les
    5 dernières images, la paire s'étant déjà recouverte (IoU ≥ 0,6) sur au
    moins 3 images.
- **Traçabilité** : chaque franchissement écarté est écrit dans `quality.json`
  (`suppressed_double_counts`). Il est affiché dans l'historique
  (« N évité(s) »), au tableau de bord, dans l'explication du véhicule (« NON
  compté : franchissement à l'image N écarté comme double de l'ID X ») et dans
  le RAG.
- **Effet mesuré** :
  - 28 analyses existantes rejouées : 3 doubles réels retirés (A40 #173,
    SF #26, Lysaker #463) plus une boîte géante de Cuttack ; aucun autre
    retrait. Les voitures côte à côte, en partie masquées par un camion, ou
    devant un bus restent comptées (tests dédiés).
  - Pipeline `best.pt` : A40 25 → 24, Lysaker 46 → 45, SF 7 → 6.
- **Non corrigé** : SF #351 (le suivi change d'ID derrière un cycliste ; les
  deux boîtes ne se recouvrent jamais en même temps).

### 13.6 Erreur Tkinter « main thread is not in main loop »

- **Cause, reproduite par un test** : des objets Tk (images et canvas
  matplotlib remplacés) restaient en mémoire. Le ramasse-miettes Python les
  détruisait parfois **dans le thread d'analyse**, d'où `RuntimeError` dans
  `Image.__del__`. La fermeture faisait aussi un `join()` bloquant hors de la
  boucle Tk.
- **Correction** (`src/interface.py`, membre 4) :
  - `release_tk_garbage()` libère ces objets dans le thread principal :
    avant chaque analyse, après chaque remplacement de graphique et à la
    fermeture ;
  - la fermeture pendant une analyse demande l'arrêt, puis attend la fin du
    thread avec `after()`, sans bloquer, avec un délai maximal de 10 s.
- **Vérifié** : sans la correction, 2 des 4 tests de `test_tk_thread_gc.py`
  échouent ; avec la correction, ils passent. Le parcours réel (§ 13.8)
  enchaîne 3 analyses complètes, un arrêt, des redessins de graphiques et une
  fermeture pendant une analyse : **0** exception non levable et **0**
  exception de thread. `_on_close` rend la main en 0,16 s.

### 13.7 Espace disque

Pendant l'entraînement, l'espace libre de C: est passé de 344 Go à 247 Go.
**Cause identifiée, rien n'a été supprimé** : un autre projet de l'utilisateur
(MedicIA, Python global) écrivait dans `C:\MedicIA_RSNA_NEW_PIPELINE_20261224`
(cache 42 Go, `dicom_parts` 27 → 44 Go). Un de ses processus, qui occupait
20 Go de mémoire, a aussi fait grossir `pagefile.sys` jusqu'à 45 Go.

L'entraînement du membre 4 n'occupe que 53 Mo. Je l'ai arrêté par précaution
puis repris une fois ce processus terminé. L'espace libre a ensuite été
surveillé chaque minute ; il est resté entre 194 et 267 Go, au-dessus du seuil
d'arrêt de 80 Go.

### 13.8 Parcours réel de l'interface (24/12/2026, 21 h 45)

Le parcours est scripté sur la vraie fenêtre Tk, avec une base, des résultats
et des préférences dans un dossier temporaire. Captures dans
`docs/captures/final_v2/`.

1. **Paramètres** : la liste propose « Celui de la configuration », `best.pt`
   et `best_5classes_v1.pt — 5 classes, dataset v2 (… à valider)`. Le choix
   est enregistré (« appliqué à la prochaine analyse »).
2. **Tioumen avec le modèle 5 classes** : la note affiche les 5 classes et
   avertit que les vélos sont peu fiables ; 913 images, 16 véhicules.
3. **Retour à `best.pt`, Lysaker** : note « 4 classes » ; 912 images,
   45 véhicules. Le tableau de bord affiche « 1 double(s) évité(s) par la
   garde ».
4. **Historique** : la colonne qualité affiche « 4 paire(s), 3 compt. x2,
   1 évité(s) ».
5. **Explicabilité de l'ID 463** : « NON compté : franchissement à l'image 895
   écarté comme double de l'ID 436 (R1 boîte géante éphémère) », avec la
   source citée.
6. **Exports** : CSV des véhicules (5 862 o), CSV des événements, rapport PDF
   (50 333 o).
7. **RAG** : « Combien de véhicules ont été comptés ? » → 45, avec les sources.
8. **Arrêt** d'une analyse (SF, 62 images), redessin des graphiques, nouvelle
   analyse puis **fermeture de la fenêtre pendant l'analyse** : la fenêtre se
   ferme après la fin du thread ; 0 boîte d'erreur, 0 exception.

### 13.9 Tests

`python -m pytest -q -W error` : **544 réussis** (2 min 16, 24/12/2026).
`git diff --check` ne signale aucune erreur. Les fichiers des membres 1 à 3
n'ont aucune différence avec `f1e2485`.

Nouveaux tests : `test_count_guard.py` (11), `test_tk_thread_gc.py` (4),
`test_choix_modele.py` (5) et `test_analyses_orphelines.py` (6).

Deux tests existants ont été ajustés, sans être affaiblis :
- `test_speed_overlay_and_scenes.py` : la nouvelle configuration de test
  `test_velo_tioumen_ligne740` est ajoutée à la liste attendue et à la table
  des résolutions, et sa géométrie est donc vérifiée ;
- `test_tk_thread_gc.py::test_fermeture_pendant_analyse_sans_join_bloquant` :
  dans la suite complète, le `gc.collect()` légitime prenait 0,203 s pour un
  seuil de 0,2 s. La fin d'analyse simulée dure maintenant 2 s et le seuil est
  de 1 s : un `join()` bloquant serait toujours détecté. Le nettoyage est
  placé dans un `finally`, car l'échec précédent faisait aussi échouer un
  autre test Tk.

### 13.10 Validation finale du pipeline sur toutes les vidéos (`best.pt`, garde active)

Commande :
`python tools\tester_nouvelles_videos.py <les 18 scènes du catalogue> --sans-video --dossier results\validation_finale_24122026`.
Les 18 analyses sont terminées (statut `completed`), 0 erreur, le 24/12/2026 au soir.

| Scène | Images | Comptés | Par classe | Événements | Doubles possibles signalés | Doubles évités par la garde |
|---|---|---|---|---|---|---|
| Parking (démo) | 377 | 4 | car 4 | 1 feu rouge (**simulé**), 2 vitesses indicatives | 0 | 0 |
| Parking (vitesses) | 377 | 4 | car 4 | 1 feu rouge (**simulé**), 2 vitesses indicatives | 0 | 0 |
| Autoroute A40 | 735 | 24 | car 23, truck 1 | 1 vitesse indicative | 1 | 1 (#173, R2, double de #174) |
| A40 inversée (séquence **contrôlée**) | 735 | 24 | car 22, truck 2 | 21 contresens, 2 vitesses indicatives | 1 | 0 |
| Feu Gau-Bischofsheim | 531 | 2 | car 2 | 0 | 0 | 0 |
| Feu Shanghai | 234 | 4 | car 4 | 0 | 0 | 0 |
| Rue Munich | 751 | 4 | car 4 | 0 | 0 | 0 |
| Trafic dense Cuttack (cas d'échec) | 3 342 | 0 | — | 0 | 0 | 0 |
| E18 Ramsum | 1 453 | 35 | car 32, bus 2, truck 1 | 0 | 0 | 0 |
| E63 Tampere | 550 | 8 | car 8 | 0 | 0 | 0 |
| Feux Gaithersburg | 1 974 | 12 | car 12 | 0 | 0 | 0 |
| Intersection Montréal | 1 816 | 7 | car 7 | 0 | 0 | 0 |
| Intersection Tioumen | 913 | 15 | car 15 | 0 | 1 | 0 |
| Rond-point La Crosse (drone) | 872 | 0 | — | 0 | 0 | 0 |
| Trafic dense E18 Lysaker | 912 | 45 | car 44, motorbike 1 | 0 | 3 | 1 (#463, R1, boîte géante sur #436) |
| Multi-catégories San Francisco | 1 050 | 6 | car 5, bus 1 | 0 | 1 (#351) | 1 (#26, R2, double de #4) |
| Témoin contresens Jiangsu | 2 121 | 22 | car 17, motorbike 4, truck 1 | **0 contresens** (aucun dans la vidéo) | 0 | 0 |
| Témoin feu Ottawa | 1 200 | 8 | car 7, truck 1 | 0 (caméra mobile, non probant) | 0 | 0 |

Au total, 224 véhicules sont comptés sur 19 943 images. Les feux rouges et les
contresens détectés viennent uniquement des scènes simulées ou contrôlées. Les
vitesses « indicatives » ne sont pas des infractions confirmées (calibration
non vérifiée, limite DÉMONSTRATION).

La colonne « doubles possibles signalés » compte les paires d'ID superposées
restantes, à vérifier à l'œil ; ce ne sont pas toutes des erreurs. Cuttack et
La Crosse restent des cas d'échec de `best.pt` (le modèle 5 classes compte 14
véhicules à Cuttack, avec des erreurs, § 13.4).

### 13.11 Limites restantes

- La vérité du jeu de test et les classes des images vidéo d'entraînement ont
  été **revues par un assistant d'IA**, pas par un humain : une relecture humaine est
  nécessaire.
- Le modèle 5 classes est expérimental : doubles sur les véhicules longs,
  faux positifs au seuil 0,1, et seulement 207 boîtes de vélos et 7 vélos en
  test. Il n'est pas le modèle par défaut.
- Un seul franchissement réel de vélo a été observé, avec une ligne déplacée
  pour le test.
- SF #351 reste un double comptage.
- Aucune infraction réelle filmée : feu rouge et contresens ne sont validés
  qu'en simulation ou en séquence contrôlée. Aucune vitesse vérifiée.
- Aucun commit ni push n'a été fait.

### 13.12 Démonstration (8 minutes) et commandes

*Mis à jour le 25/12/2026 après deux répétitions dans la vraie interface.
Déroulé complet, résultats attendus, texte oral et plan de secours :
`docs/DEMO_SOUTENANCE.md`.*

**Comptage vérifié à l'œil** (scène « Parking (demo initiale) », 377 images,
ligne y = 216). Sur une planche d'une image sur 6, on voit 4 voitures
franchir la ligne. L'application en compte **4**, avec le bon sens et au bon
moment :

| ID | Sens | Compté à |
|---|---|---|
| #1 | vers le haut | 6,4 s |
| #7 | vers le bas | 16,56 s |
| #11 | vers le haut | 16,96 s |
| #17 | vers le bas | 26,64 s |

Deux fragments d'ID (#4 et #8) ne sont pas comptés, donc il n'y a pas de
double.

| Temps | Action | Message clé |
|---|---|---|
| avant | analyses pré-calculées : Lysaker (41 s, 45 véhicules) et A40 inversée (33 s, 21 contresens) | rien à attendre devant le jury |
| 0:00 | texte oral : détection, suivi, comptage, règles | — |
| 0:40 | Parking (demo initiale), Lancer (25 s) : 4 comptés | comptage vérifiable à l'œil ; feu **simulé** |
| 1:30 | Véhicules et vitesses | km/h « * estimée », pas des mesures |
| 2:00 | Infractions : feu rouge n° 2 (Simulation) → Voir la séquence → Arrêter → Expliquer | éléments qui déclenchent la règle |
| 3:15 | Infractions, analyse A40 inversée : 21 contresens (Séquence contrôlée) | contrôlé, pas réel |
| 4:00 | Historique Lysaker « 1 évité(s) » → Explicabilité ID 463 | garde anti-double comptage |
| 4:50 | RAG : règle du feu rouge (source README § 6), comptage (4, base SQLite), question hors sujet (« pas trouvé ») | sources vérifiables, pas d'invention |
| 6:15 | Historique : export CSV et PDF | traçabilité |
| 6:50 | Paramètres : les deux modèles | 5 classes expérimental |
| 7:20 | conclusion : réel / simulé / limites | — |

```powershell
cd C:\Projet_Comptage_de_vehicule_avec_yolo\Projet\vehicle-monitoring
.venv\Scripts\activate
python -m pytest -q -W error                                   # 544 tests
python -m src.main                                             # interface (best.pt par défaut)
python tools\evaluer_modeles.py evaluer models\best.pt models\best_5classes_v1.pt
python tools\tester_nouvelles_videos.py autoroute_a40 nouv_trafic_dense_e18_lysaker --sans-video --modele models\best_5classes_v1.pt --dossier results\comparaison_v2\essai
python -m src.main --headless --video videos\input\nouvelles\intersection_tioumen.mp4 --config configs\test_velo_tioumen_ligne740.json
#   (test du vélo, ligne à y=740 ; écrit dans l'historique normal ; modèle 5 classes : le choisir dans Paramètres)
```

## 14. Fiabilité réelle de la détection et du comptage (25/12/2026, non commité)

*Section ajoutée le 25/12/2026. Les sections précédentes ne sont pas
réécrites. Branche `feature/violations-ui`, base `5ef765b` ; aucun commit,
aucun push, `best.pt` inchangé (SHA-256 `e523a0a4…bc1f`, vérifié).*

### 14.1 Méthode

- **Référence de comptage** (`docs/verification_comptage/franchissements_reference.json`) :
  175 franchissements relevés par un assistant d'IA sur 7 scènes, à partir du balayage de
  la ligne (rangée de pixels empilée dans le temps) et de vues recadrées :
  3 scènes de **validation** (parking, Tampere, Jiangsu : 45 franchissements)
  pour régler les paramètres, 4 scènes de **test** (A40, Ramsum, Tioumen,
  Lysaker : 130) jamais utilisées pour régler. Les autres scènes sont exclues,
  avec leur raison (caméra mobile, trafic le long de la ligne, Cuttack trop
  dense, **San Francisco** : téléobjectif, boîtes tronquées sous la ligne).
  **C'est une proposition, pas une vérité terrain** : protocole de validation
  humaine dans `docs/PROTOCOLE_VALIDATION_HUMAINE.md`.
- **Outil** `tools/diagnostic_comptage.py` (`balayage`, `vignettes`,
  `evaluer`, `rejouer`) : appariement à 0,8 s et 12 % de la largeur ; chaque
  erreur reçoit une origine : *détecteur* (aucune détection mobile près du
  point), *perdu avant la ligne* (piste qui s'approche puis disparaît),
  *apparu après la ligne*, *suivi* (changement d'ID pendant le franchissement),
  *fusion* (seul un voisin déjà compté est présent), *garde* ; plus doubles,
  faux positifs et mauvaise classe.
- **Rejeu** : `tracks.csv` rejoué dans le compteur (mêmes boîtes, mêmes ID
  ByteTrack). Exact sauf sur 3 analyses par modèle (coordonnées arrondies au
  pixel) : les chiffres finaux viennent donc de **nouvelles exécutions réelles**
  du pipeline (18 scènes × 2 modèles, `results/apres_bestpt_25122026`,
  `results/apres_5classes_25122026`), qui ont confirmé exactement le rejeu.

Deux corrections de la référence ont été faites en cours d'analyse, sur vues
recadrées sans marqueurs : 9 franchissements de la voie de droite de Jiangsu
(images et x décalés ; une « deux-roues » était une berline) et le camion
articulé (centroïde de la boîte entière vers l'image 1940). Elles ont été
déclenchées par des désaccords avec le modèle 5 classes : biais possible,
signalé dans le fichier.

### 14.2 Diagnostic quantifié (état de départ, `5ef765b`, garde R1+R2)

Comptages enregistrés, référence corrigée :

| Vidéo (jeu) | Réf. | `best.pt` compté / apparié / doubles | `best_5classes_v1.pt` compté / apparié / doubles |
|---|---|---|---|
| parking (val.) | 4 | 4 / 4 / 0 | 4 / 4 / 0 |
| Tampere (val.) | 11 | 8 / 8 / 0 | 9 / 9 / 0 |
| Jiangsu (val.) | 30 | 22 / 21 / 1 | 27 / 27 / 0 |
| A40 (test) | 26 | 24 / 24 / 0 | 27 / 26 / 1 |
| Ramsum (test) | 36 | 35 / 35 / 0 | 34 / 34 / 0 |
| Tioumen (test) | 18 | 15 / 15 / 0 | 16 / 16 / 0 |
| Lysaker (test) | 50 | 45 / 45 / 0 | 53 / 48 / 5 |

Aucun faux positif isolé (compté sans véhicule) dans ces 7 scènes. Origine des
véhicules manqués :

| | détecteur | perdu avant la ligne | apparu après la ligne | suivi (changement d'ID) | fusion |
|---|---|---|---|---|---|
| `best.pt`, validation (12 manqués) | 4 | 2 | 5 | 0 | 1 |
| `best.pt`, test (11) | 2 | 4 | 3 | 2 | 0 |
| 5 classes, validation (5) | 1 | 2 | 0 | 2 | 0 |
| 5 classes, test (6) | 0 | 4 | 1 | 0 | 1 |

Lecture :

- **Détecteur** : les erreurs dominantes de `best.pt` sont des deux-roues
  (Jiangsu) et des véhicules détectés trop brièvement pour franchir la ligne
  (pistes de 3 à 7 images, « perdu avant ») ; le modèle 5 classes en manque
  beaucoup moins. Mauvaises classes en test : 7 (`best.pt`) contre 4.
- **Suivi** : 2 changements d'ID réels (Lysaker, `best.pt`) ; les autres
  « reprises » sont absorbées par la garde (doubles évités).
- **Ligne** : « apparu après la ligne » = véhicule dont la première détection
  est déjà au-delà de la ligne (entrée par un bord de l'image ou détection
  tardive) ; le compteur du membre 2, qui compte le passage prev_y → curr_y,
  ne peut pas le compter.
- **Doubles** : `best.pt` compte deux fois le camion articulé de Jiangsu
  (cabine #323 comptée seule, puis l'ensemble #326 : IoU 0,12–0,17, IoS 0,64–0,82) ;
  le modèle 5 classes fait 6 doubles en test (Lysaker 5 : bus articulés et
  boîtes partielles ; A40 1 : camion blanc). Ils n'ont **pas** été corrigés :
  la validation n'en contient qu'un (le camion articulé), insuffisant pour
  régler une règle sans risque de retirer des voisins, et ceux du test ne
  doivent pas servir au réglage.
- **San Francisco #351** (hors référence) : boîte du haut du SUV #250 (déjà
  compté), masqué par un cycliste, contenue dans #250 pendant 7 images,
  absente 6 images, puis reprise en grande boîte (IoU 0,69 avec #250) dont le
  centroïde passe la ligne à l'image 753.

### 14.3 Corrections appliquées (`src/count_guard.py`, membre 4)

Le compteur du membre 2 (`src/tracking_count.py`) et la détection du membre 1
(`src/detection.py`, ByteTrack non paramétrable) ne sont **pas modifiés**.

- **R3 « boîte partielle d'un véhicule déjà compté »** : un franchissement est
  écarté si la boîte recouvre (IoU ≥ 0,5) un véhicule compté **avant
  l'apparition** de ce nouvel ID et si elle a été contenue à ≥ 90 % dans ce
  véhicule pendant ≥ 3 images. Effet : retire **seulement SF #351** sur les
  36 analyses des deux modèles (rejeu + exécution réelle) ; aucun voisin
  retiré. Ce cas vient d'une vidéo de test : ce n'est **pas** une preuve
  indépendante, seulement l'absence d'effet indésirable ailleurs.
- **E1 « entrée tardive »** (la seule règle qui ajoute un comptage) : un ID
  détecté pour la première fois avec un centroïde **juste après** la ligne
  (≤ 25 % de la hauteur de sa boîte, boîte chevauchant encore la ligne) est
  compté s'il s'éloigne ensuite de la ligne (≥ 20 % de sa hauteur en 3 images)
  et s'il ne reprend pas un véhicule compté (IoU ≥ 0,2 avec un véhicule compté
  visible ou disparu depuis ≤ 30 images : refus tracé). R1-R3 s'appliquent aussi.
  **Réglage sur la validation uniquement** (grille 0,1/0,25/0,5 × 0,05/0,1/0,2 ×
  3/5/8 images) : réglage retenu = le seul qui ajoute un véhicule manqué
  (Tampere #146) sans ajouter de double ni de faux positif ; les réglages plus
  larges réduisaient l'erreur absolue en **ajoutant** des doubles, ce qui n'est
  pas une amélioration.
- **Traçabilité** : `quality.json` contient `late_entry_counts` et
  `late_entries_refused` ; l'historique affiche « Comptés par la règle E1 » ;
  l'explication d'un véhicule indique « compté … par la règle E1 » (et non le
  compteur du membre 2). Fichiers : `src/count_guard.py`, `src/main.py`,
  `src/explainability.py`, `src/interface.py` (tous du membre 4).

Contrôle visuel de **chaque** comptage ajouté ou retiré (36 analyses) :

| Modèle | Scène | ID | Règle | Contrôle |
|---|---|---|---|---|
| `best.pt` | San Francisco | #351 | R3 (double de #250) | double confirmé à l'image |
| `best.pt` | Tampere | #146 | E1 | voiture réelle, franchissement de référence f535 x280 |
| `best.pt` | A40 inversée (séquence contrôlée) | #150 | E1 | voiture sombre réelle, images 481–496 |
| 5 classes | Ramsum | #147 | E1 | voiture réelle, franchissement de référence f560 x470 |
| 5 classes | Cuttack | #1002 | E1 | voiture blanche plausible (scène dense non annotée : à valider) |

### 14.4 Résultats avant / après (exécutions réelles, référence de 7 scènes)

| | `best.pt` avant | `best.pt` après | 5 classes avant | 5 classes après |
|---|---|---|---|---|
| Validation : appariés / 45 | 33 | **34** | 40 | 40 |
| Validation : erreur absolue (somme) | 11 | **10** | 5 | 5 |
| Validation : doubles / faux positifs | 1 / 0 | 1 / 0 | 0 / 0 | 0 / 0 |
| Test : appariés / 130 | 119 | 119 | 124 | **125** |
| Test : erreur absolue (somme) | 11 | 11 | 8 | **7** |
| Test : doubles / faux positifs | 0 / 0 | 0 / 0 | 6 / 0 | 6 / 0 |
| Test : mauvaise classe | 7 | 7 | 4 | 4 |
| Total compté, 18 scènes | 224 | 225 | 273 | 275 |

Erreur absolue par vidéo de test, après : `best.pt` A40 2, Ramsum 1,
Tioumen 3, Lysaker 5 ; 5 classes A40 1, Ramsum 1, Tioumen 2, Lysaker 3.
Régressions : **aucune** sur les 7 scènes de référence ; sur les 18 scènes,
tous les autres comptages sont identiques avant/après. Les changements sont
SF −1 (R3), A40 inversée +1 et Tampere +1 (`best.pt`), Ramsum +1 et Cuttack +1
(5 classes). La démonstration est inchangée (parking 4, Lysaker 45,
21 contresens ; A40 inversée : 25 véhicules au lieu de 24).

### 14.5 Comparaison des deux modèles, même protocole

**Séparation des données** (vérifiée dans `data/dataset_v2/provenance.csv`) :
aucune image des 6 vidéos de test en entraînement ou en validation. **Mais**
l'entraînement du modèle 5 classes contient 32 images de `car-detection.mp4`
(parking) et 85 de Jiangsu, et sa validation 11 images de Tampere : sur les
vidéos de validation du comptage, le modèle 5 classes n'est **pas évalué de
façon indépendante**. La comparaison des modèles se fait donc sur les vidéos
de test seulement.

| Test | `best.pt` | `best_5classes_v1.pt` |
|---|---|---|
| Images (66) : mAP50 / mAP50-95 | 0,090 / 0,057 | 0,395 / 0,265 |
| car (590) P / R / AP50 | 0,74 / 0,20 / 0,27 | 0,79 / 0,65 / 0,75 |
| truck (104) | 0,20 / 0,06 / 0,08 | 0,69 / 0,26 / 0,36 |
| bus (130) | 0,50 / 0,02 / 0,02 | 0,58 / 0,17 / 0,31 |
| motorbike (15) | 0,20 / 0,13 / 0,07 | 1,00 / 0,13 / 0,22 |
| bicycle (7) | — / 0 / 0 (pas de classe) | 0,67 / 0,29 / 0,34 |
| Comptage, 4 vidéos : appariés / 130 | 119 | 125 |
| Comptage : erreur absolue (somme) | 11 | 7 |
| Comptage : doubles | 0 | 6 |
| Comptage : mauvaise classe | 7 | 4 |
| Débit (18 scènes, sans vidéo de sortie) | 26,8 img/s (745 s) | 22,1 img/s (902 s) |

- Le grand écart de rappel au niveau des images (0,20 contre 0,65 pour car)
  se réduit fortement au niveau du comptage (119 contre 125 appariés) : les
  véhicules lointains, comptés dans la vérité « image », n'atteignent pas la
  ligne.
- Le modèle 5 classes compte plus juste et classe mieux, mais fait des doubles
  sur les véhicules longs (Lysaker, A40) que la garde n'écarte pas. Il reste
  **expérimental** ; `best.pt` reste le modèle par défaut.
- **Temps** : les durées varient d'une exécution à l'autre bien plus que l'écart
  entre modèles (le même modèle 5 classes : Ottawa 55 s puis 138 s ; total
  810 s puis 902 s). Aucune différence de vitesse n'est démontrée : les deux
  modèles tournent à environ 22–27 img/s sur la RTX 4060 du poste.
- **Biais de la vérité « image »** : les boîtes de test viennent de
  propositions **yolo11n** revues par un assistant d'IA ; elles avantagent yolo11n et ne
  sont pas certifiées (§ 13.3, protocole § 4).
- **Classes trop rares pour conclure** : bicycle (7 objets de test, 207 boîtes
  d'entraînement, 21 de validation, 1 seul franchissement de référence),
  motorbike (15 objets de test), bus (38 boîtes de validation ; 2 franchissements
  de référence). Exemple : un rappel de 2/7 a un intervalle de confiance à 95 %
  d'environ 0,04–0,71.

### 14.6 Données supplémentaires nécessaires (aucun entraînement lancé)

1. **Validation du comptage indépendante des deux modèles** : au moins 3 vidéos
   à caméra fixe absentes de `dataset_v2` (≥ 2 min chacune, ≥ 100
   franchissements au total, dont ≥ 20 deux-roues et ≥ 10 bus/camions, dont
   des véhicules articulés), annotées deux fois selon le protocole. Elles
   remplaceraient parking et Jiangsu, présents dans l'entraînement du modèle
   5 classes.
2. **Test de détection** : environ 100 objets par classe ; il manque surtout
   ~90 vélos et ~85 motos. Sources : piste cyclable filmée de face, trafic
   urbain asiatique à deux-roues, couloir de bus ; 150 à 200 images
   annotées **de zéro** (sans proposition de modèle).
3. **Scènes existantes** : annoter Cuttack (30 s au moins) et San Francisco
   avec une ligne plus haute (y ≈ 500).
4. **Si un réentraînement est approuvé** : ≥ 1 000 boîtes de vélos et des
   motos vues par une caméra fixe en hauteur, des bus et camions articulés
   (pour les doubles) et des deux-roues en bord d'image.

### 14.7 Vérifications

- `python -m pytest -q -W error` : **564 réussis** (544 + 14 dans
  `tests/test_count_guard.py` : R3, R3 désactivée, voisin apparu avant le
  parent, petite voiture dans un bus compté, E1 vers le bas et vers le haut,
  immobile, trop loin, reprise d'ID, retour vers la ligne, deux motos voisines,
  E1 désactivée, `quality.json`, explication ; + 6 dans
  `tests/test_diagnostic_comptage.py`).
- Interface réelle (base temporaire, `best.pt`) : San Francisco, 5 véhicules,
  historique « ID 351 = ID 250 (R3) », explication « NON compté … écarté comme
  double de l'ID 250 (R3 …) » ; Tampere, 9 véhicules, historique « Comptés par
  la règle E1 : ID 146 (image 547) », explication « compté à l'image 547 … par
  la règle E1 ». Aucune exception Tk ni de fil. Captures :
  `docs/captures/fiabilite_comptage/`.
- `git diff --check` propre ; modules des membres 1 à 3 inchangés.

### 14.8 Limites restantes

- Référence de comptage et vérité « image » : propositions d'un assistant d'IA, à
  valider par des humains (`docs/PROTOCOLE_VALIDATION_HUMAINE.md`).
- Doubles du modèle 5 classes sur les véhicules longs (6 en test) et du
  camion articulé de Jiangsu (`best.pt`) : non corrigés faute de cas de
  validation.
- Les deux-roues restent la principale source de manqués de `best.pt` ;
  « perdu avant la ligne » (détecteur intermittent) n'est pas corrigeable dans
  la couche de comptage sans risque de faux positifs.
- E1 repose sur peu de cas (5 ajouts sur 36 analyses) ; une piste ajoutée peut
  être courte et peu confiante (Tampere #146 : 4 images, confiance 0,19–0,40).
- Feu rouge et contresens : **simulation** ou **séquence contrôlée** ;
  vitesses : **vitesse estimée**, aucune validation réelle.

### 14.9 Reproduction

```powershell
cd C:\Projet_Comptage_de_vehicule_avec_yolo\Projet\vehicle-monitoring
.venv\Scripts\python.exe -m pytest -q -W error
# exécutions réelles (18 scènes, environ 13 et 15 min)
$ids = (Get-ChildItem results\validation_finale_24122026 -Directory).Name
.venv\Scripts\python.exe tools\tester_nouvelles_videos.py $ids --sans-video --dossier results\apres_bestpt_25122026
.venv\Scripts\python.exe tools\tester_nouvelles_videos.py $ids --sans-video --modele models\best_5classes_v1.pt --dossier results\apres_5classes_25122026
# diagnostic par vidéo et par classe (JSON détaillé)
.venv\Scripts\python.exe tools\diagnostic_comptage.py evaluer results\apres_bestpt_25122026 --json results\diag_comptage\eval_bestpt_apres.json
.venv\Scripts\python.exe tools\diagnostic_comptage.py evaluer results\apres_5classes_25122026 --json results\diag_comptage\eval_5cl_apres.json
# effet de chaque règle par rejeu (ex. R3 et E1 contre R1+R2)
.venv\Scripts\python.exe tools\diagnostic_comptage.py rejouer results\validation_finale_24122026 --regles R1,R2,R3,E1 --reference-regles R1,R2
# balayage de ligne sans marqueurs (annotation humaine)
.venv\Scripts\python.exe tools\diagnostic_comptage.py balayage nouv_autoroute_e63_tampere
# métriques image
.venv\Scripts\python.exe tools\evaluer_modeles.py evaluer models\best.pt models\best_5classes_v1.pt
```


## 15. Audit de fiabilité complet (25/12/2026, non commité)

Détail : `docs/audit_fiabilite_25122026/AUDIT.md`.

Toutes les bases et sorties étaient temporaires. Aucun poids n'a été modifié, aucun réentraînement n'a eu lieu et les modules des membres 1 à 3 sont inchangés.

**Interface réelle.** La fenêtre Tk a été pilotée par script, avec des captures lues ; ce n'est pas une utilisation à la souris. Ont été vérifiés :
- choix de la vidéo, ligne réglée, pause, reprise, arrêt, nouvelle analyse et fermeture pendant une analyse ;
- vidéos invalide, vide et sans véhicule, changement de modèle, page Infractions ;
- les mêmes chiffres dans le panneau, la base, l'historique, le tableau de bord et les exports CSV et PDF.

Aucune exception n'a été relevée.

**Comptage.** La référence a été relevée à l'aveugle par un assistant d'IA, sans prédictions affichées, sur les 4 vidéos de test (128 passages). Elle reste **provisoire**, faute de validation humaine.

| Modèle | Retrouvés | Manqués | Faux positifs | Doublons | Classe | Sens |
|---|---|---|---|---|---|---|
| best.pt | 118 | 10 | 0 | 1 | 7 | 0 |
| best_5classes_v1.pt | 125 | 3 | 0 | 6 | 4 | 0 |

Ces chiffres sont cohérents avec le § 14 : best.pt 119/130, 5 classes 125/130.

- Les 10 entrées corrigées à Jiangsu sont confirmées sur l'image.
- Les deux cas de Cuttack restent incertains.
- Les règles R3 et E1 n'ont fait disparaître aucun vrai véhicule.

**Défauts corrigés.**
- **D1** : l'assistant signale « Information non enregistrée » pour une question sur la marque, la couleur, la plaque ou le conducteur.
- **D2** : la règle de comptage est désormais documentée dans le README et le RAG la retrouve (score 0,28 au lieu de 0,067).

Ces corrections ajoutent 9 tests ; **573 tests réussis**.

**Non corrigés.** Les règles ne sont pas réglées sur les vidéos de test.
- Comptage :
  - voiture + remorque comptée deux fois (Lysaker 11,3–12,5 s) ;
  - doubles du modèle 5 classes sur Lysaker ;
  - boîtes fusionnées ;
  - voiture masquée par un camion.
- Alertes : contresens sans alerte quand le suivi est fragmenté (A40 inversée 15,4–16,5 s).
- RAG : un passage hors sujet est affiché pour une question sans réponse.

## 16. Authentification et vérification finale (29/12/2026, non commité)

### 16.1 Ajouts depuis le § 15

- **26/12/2026** :
  - RAG : un passage hors sujet n'est plus cité (défaut D3) ;
  - km/h masqués par défaut ;
  - colonne `speed_nature` dans les exports CSV ;
  - explication de la règle de comptage.
  Détails : `RAPPORT_CORRECTIONS.md` § 20.
- **29/12/2026** : authentification et deux rôles, à la demande du professeur
  (`docs/AUTHENTIFICATION.md`, `RAPPORT_CORRECTIONS.md` § 21).
- **29/12/2026, pendant cette vérification**, deux défauts corrigés :
  - **Arrêt de Tcl après une reconnexion.** Après une déconnexion puis une
    reconnexion, la reconstruction de l'index RAG s'arrêtait sur « main thread is
    not in main loop » puis « Tcl_AsyncDelete ». Cause : le thread de travail
    détruisait des objets Tk de la fenêtre précédente. Correction : `_Worker.start`
    libère ces objets dans le thread principal. Test :
    `tests/test_tk_thread_gc.py::test_worker_rag_libere_les_dechets_tk_dans_le_thread_principal`.
  - **km/h estimés affichés sur l'A40.** L'interface affichait « 48.2* » sur
    l'A40, préférence pourtant décochée, parce que la configuration de la scène
    autorisait les estimations. Désormais, l'interface masque les km/h non
    validés sauf si l'utilisateur coche la préférence ; le mode console suit
    toujours la configuration. Test :
    `tests/test_interface_final.py::test_km_h_non_valides_masques_meme_si_la_scene_les_autorise`.

### 16.2 Vérifications réellement effectuées

| Point | Méthode | Résultat |
|---|---|---|
| Comptes de démonstration | vraie page de connexion, vraie base `results/auth.db`, mots de passe lus dans `results/COMPTES_DEMO.txt` | `admin` et `operateur` se connectent ; mauvais mot de passe refusé pour les deux (« Identifiant ou mot de passe incorrect. ») |
| Fichiers secrets ignorés par Git | `git check-ignore -v`, `git ls-files` | `results/auth.db`, `results/COMPTES_DEMO.txt`, `results/app.log`, `results/traffic_history.db`, `.env` et l'index RAG sont ignorés ; aucun `.db` ni fichier de secrets suivi |
| Aucun mot de passe ailleurs | recherche des 2 mots de passe dans tout le projet (code, journaux, rapports, résultats ; hors `.venv`, vidéos, jeu de données) et dans l'historique Git (`git log --all -S`) | 0 occurrence hors du fichier de démonstration. Les tests utilisent des mots de passe de TEST, sur des bases temporaires |
| Index RAG reconstruit | bouton **Construire / mettre à jour l'index**, compte admin, vrai `results/rag_index` (copie de l'ancien index : `results/rag_index_sauvegarde_format1_20261226`) | format 2 ; 143 passages (README 115, docs/RAG.md 13, docs/EXPLICABILITE.md 15) |
| Opérateur et index | bouton, puis appel direct de `build_index()` | bouton grisé ; « Accès refusé : le rôle Opérateur ne permet pas de reconstruire l'index documentaire. » ; index **non modifié** (date du fichier inchangée), avant et après la reconstruction par l'admin |
| RAG, deux rôles | 3 questions (admin), 2 questions (opérateur) | « Quelle est la règle du feu rouge ? » → [1] README, section 6 (les deux rôles) ; « Quel est le coût d'installation… » et « Quelle est la capitale de l'Australie ? » → « Sources : aucune » ; « Combien de véhicules ont été comptés ? » → faits lus dans SQLite (analyse n° 1) |
| YOLO + comptage + alertes (admin) | scène Parking, `best.pt` réel | 377 images, **4 voitures** (2 vers le haut, 2 vers le bas) ; 3 alertes : feu rouge simulé ID 17 à 26,40 s, vitesse indicative ID 7 (16,96 s) et ID 17 (26,72 s) ; vitesses « masquée » |
| YOLO + contresens (opérateur) | A40 inversée (séquence contrôlée), `best.pt` réel | 735 images, **25 véhicules** (23 voitures, 2 camions), **21 contresens**, 2 vitesses indicatives ; qualité « 14 paire(s), 1 compt. x2 » |
| Explicabilité | événement feu rouge, événement contresens, véhicule compté | rappel « règles du système, pas le raisonnement interne de YOLO » présent ; « compté à l'image 80 (t = 6.40 s), classe car, sens vers le haut… ligne y = 216 px » |
| Historique et exports | les deux rôles : CSV véhicules, événements, statistiques et PDF | 4 fichiers par rôle ; `speed_nature` = « estimation NON validee - pas une mesure » sur chaque ligne avec km/h, vide sinon ; PDF de 2 pages |
| Accès directs (opérateur) | `show_page("settings")`, `choose_config()`, `save_model()`, `build_index()` | 5 « Accès refusé » au total, 5 lignes `access_denied` dans le journal |
| Stabilité | toute la vérification | 0 exception Tk, 0 exception de thread (après le correctif ci-dessus) |
| Tests | `.venv\Scripts\python.exe -m pytest -q -W error` | **640 réussis**, 0 échec, 0 ignoré (4 min 23) |

Captures et journal : `docs/captures/verification_finale_29122026/`. L'historique et les
résultats d'analyse de cette vérification sont dans un dossier temporaire ; la base
`results/traffic_history.db` n'a pas été modifiée.

Durées : le PC exécutait en même temps les calculs d'une autre session (indexation,
expérience), d'où 97 s pour le parking et 212 s pour l'A40 inversée, contre 25 s et
35 s lors des répétitions du 25/12.

### 16.3 Ce qui n'a pas été vérifié

- **LLM local (Ollama)** : installé avec `qwen2.5:1.5b`, mais le serveur n'était pas
  démarré ; le mode testé est le mode extractif (passages cités).
- **Parcours à la souris par une personne** : tout a été piloté par script (commandes
  des widgets de la vraie fenêtre). Il reste à refaire le scénario
  `docs/DEMO_SOUTENANCE.md` à la main.
- **Expiration de session après 30 min** : testée avec une horloge simulée
  (`tests/test_auth.py`), pas en temps réel.

### 16.4 Verdict

**Prêt pour la soutenance, avec réserves.** Toutes les fonctionnalités demandées
fonctionnent dans la vraie interface : authentification, deux rôles, YOLO,
comptage, alertes, explicabilité, RAG, historique, exports. Réserves :
- feu rouge simulé et contresens contrôlé, aucune infraction réelle filmée ;
- vitesses non calibrées ;
- référence de comptage à valider par un humain ;
- limites du détecteur (camion / bus, véhicules collés) ;
- LLM non testé ;
- authentification limitée à l'interface graphique.
