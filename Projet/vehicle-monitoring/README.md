# Système intelligent de surveillance du trafic routier

Prototype universitaire d'analyse de vidéos routières avec YOLO : détection et
classification des véhicules, suivi (ByteTrack), comptage par catégorie et par
sens, estimation de vitesse, état du feu, passages potentiels au feu rouge,
excès de vitesse potentiels, congestion, historique SQLite, statistiques,
export CSV et interface graphique Tkinter. S'y ajoutent un **assistant
documentaire local (RAG)** et un **module d'explicabilité** des détections et
des alertes (sections 1 bis et 1 ter).

L'interface (Tkinter, thème sombre) est organisée en pages accessibles par
une barre latérale : **Tableau de bord**, **Supervision vidéo**,
**Infractions et événements**, **Historique**, **Assistant RAG**,
**Explicabilité**, **Paramètres** (section 4 bis).

> **Avertissement.** Toutes les infractions signalées sont des **alertes
> potentielles à vérifier par un humain** (statut « à vérifier »). Le logiciel
> n'émet aucune décision juridique et ne constitue pas un constat officiel.

![Tableau de bord](docs/captures/gui_dashboard.png)

## Documents du projet

Ce README décrit l'**état actuel** du code. Les autres documents sont des
rapports **datés** : ils décrivent l'état d'un commit précis et ne sont pas
réécrits après coup.

| Document | Commit décrit | Contenu |
|---|---|---|
| `README.md` | état actuel (corrections postérieures à `f03f4a9` incluses) | utilisation, configuration, règles, tests, **limites actuelles** |
| `RAPPORT_FINAL.md` | `37d0bec` (historique) | réalisation de la partie du membre 4 et intégration ; 97 tests à cette date |
| `AUDIT_FINAL.md` | audit de `37d0bec` (historique) | audit indépendant ; plusieurs points ont été corrigés depuis (voir son bandeau) |
| `RAPPORT_CORRECTIONS.md` | sections 1 à 6 : `f03f4a9` ; sections 7 à 18 : travaux postérieurs à `f03f4a9` | corrections après l'audit, puis après l'audit de compatibilité entre modules (7 : I1, m1, m5, m7 ; 8 : I2, m2) ; 9 : RAG et explicabilité ; 10 : vitesse stabilisée et contresens ; 11 : stabilisation finale ; 12 : scènes réelles ; 13 : affichage des vitesses et interface finale ; 14 : nouvelles vidéos, diagnostic vélo/moto ; 15 : finalisation (RAG sur les résultats, avis externe vélo/moto, fin d'analyse après une erreur disque) ; 16 : vraies infractions, vitesse, catégories ; 17 : modèle 5 classes, garde anti-double comptage, erreur Tkinter ; 18 : fiabilité du comptage (règles R3 et E1, diagnostic) |
| `RAPPORT_FINAL_PROJET.md` | état actuel (24/12/2026, non commité) | **rapport final** : architecture, fonctionnalités validées, résultats des tests et des vidéos, RAG, XAI, limites, scénario de démonstration ; **§ 13 : état final** (réel / simulé / limites, comparaison des deux modèles) ; **§ 14 (25/12/2026) : fiabilité réelle du comptage**, diagnostic par origine d'erreur, avant/après, données nécessaires |
| `docs/PROTOCOLE_VALIDATION_HUMAINE.md` | état actuel (25/12/2026) | ce que valent les références existantes (propositions d'un assistant d'IA, biais), extraits à annoter, double annotation et accord, annotation des images de test |
| `docs/audit_fiabilite_25122026/AUDIT.md` | état actuel (25/12/2026) | **audit de fiabilité complet** : interface réelle, référence de comptage relevée à l'aveugle sur les 4 vidéos de test (provisoire), résultats par vidéo et par modèle, défauts corrigés et non corrigés, passages à faire vérifier |
| `docs/DEMO_SOUTENANCE.md` | état actuel (29/12/2026) | **démonstration de soutenance de 7 minutes avec les deux comptes** (opérateur puis administrateur) : préparation, déroulé chronométré, résultats observés, texte oral, plan de secours |
| `docs/QUESTIONS_PROFESSEUR.md` | état actuel (29/12/2026) | questions probables du jury et réponses exactes, avec leurs sources |
| `docs/GUIDE_DEMO.md` | état actuel | **guide de démonstration** : déroulé, résultats attendus, ce qui est validé et ce qui reste expérimental |
| `docs/NOUVELLES_VIDEOS.md` | état actuel | 8 nouvelles vidéos réelles : sources, licences, conversion, configurations, **résultats mesurés**, diagnostic « vélo affiché comme moto » et limites |
| `docs/RAG.md` | état actuel | assistant documentaire : sources, chaîne, configuration, commandes, limites |
| `docs/EXPLICABILITE.md` | état actuel | explications des détections et alertes, carte d'occlusion, méthodes écartées |
| `docs/AUTHENTIFICATION.md` | état actuel (29/12/2026) | **connexion et rôles** (Administrateur / Opérateur) : permissions, stockage Argon2id, sessions, comptes de démonstration, procédure de test, limites |

---

## 1. Fonctionnalités

| ID cahier | Fonctionnalité | Module | État actuel (limites : section 11) |
|---|---|---|---|
| F01 | Sélection et aperçu d'une vidéo | `src/interface.py` | validé |
| F02 | Détection YOLO (4 classes du modèle) | `src/detection.py` | validé (mAP mesurée) |
| F03 | Suivi avec identifiants (ByteTrack) | `src/detection.py`, `src/tracking_count.py` | validé, limites décrites |
| F04 | Comptage sans doublon par catégorie et par sens | `src/tracking_count.py` | validé (vidéo de démo) |
| F05 | Vitesse par calibration (homographie) | `src/speed.py` | calcul validé sur données synthétiques ; **km/h non validés** (précision réelle non mesurée) : affichés « ~N km/h est. » si la préférence « vitesses estimées » est active (défaut), sinon masqués |
| F06 | Excès de vitesse (vitesse stabilisée par médiane glissante + limite + marge + confirmation) | `src/speed_estimation.py`, `src/violations.py` | logique validée (données synthétiques) ; exécuté sur la vidéo de démo avec une calibration **approximative** (km/h non validés) |
| F06 bis | Circulation potentielle à contresens (sens autorisé configuré par voie) | `src/violations.py` (`WrongWayDetector`) | logique validée sur données synthétiques et sur un extrait **inversé dans le temps** de la vidéo de démo ; **jamais validée sur une vraie scène de contresens** |
| F07 | État du feu : HSV, cycle simulé ou manuel | `src/traffic_light.py` | HSV **expérimental**, testé sur données synthétiques seulement |
| F08 | Passage potentiel au feu rouge (ligne d'arrêt) | `src/violations.py` | logique validée (feu simulé sur la démo) |
| F09 | Historique SQLite + captures | `src/database.py` | validé |
| F10 | Tableau de bord | `src/interface.py` | validé |
| F11 | Graphiques par catégorie et par période | `src/statistics.py`, `src/interface.py` | validé |
| F12 | Congestion prolongée (zone optionnelle) | `src/congestion.py` | logique testée ; **non évaluée sur une vidéo dense** |
| F13 | Export CSV | `src/statistics.py` | validé |
| — | Rapport PDF d'une analyse (résumé, graphiques, événements) | `src/statistics.py` (`export_report_pdf`) | validé (test + génération réelle) |
| — | Contrôle des doublons possibles (`quality.json`) | `src/main.py` (`DuplicateMonitor`) | informatif : signale, ne corrige pas les comptages |
| — | Catégorie unique par véhicule (vidéo, tableau, alertes, base, exports, RAG) | `src/categories.py` | catégorie du comptage (figée) ou la plus fréquente avant le comptage, sans scintillement ; classe brute par image dans `tracks.csv` ; validé sur 7 vidéos réelles (comptages inchangés ; changements d’étiquette d’un même ID : 730 → 75) |
| — | Mode explicite « vélos comptés à part » | `src/categories.py`, `two_wheeler_check.count_bicycles_separately` | **désactivé par défaut** ; catégorie `bicycle` = « motorbike » de best.pt jugé vélo par le modèle **externe** ; même ID, compté une seule fois |
| — | Relecture d'une analyse, séquence d'un événement, pause, plein écran | `src/ui_player.py`, `src/interface.py` | validé (interface réelle) |
| — | Paramètres : limites, calibration à la souris, scènes locales | `src/ui_settings.py`, `src/app_settings.py` | validé (interface réelle) |

Non réalisés (optionnels du cahier) : OCR de plaques, flux caméra temps réel.

### Règle de comptage : franchissement de la ligne

Comment le système décide qu'un véhicule a franchi la ligne de comptage : la ligne
de comptage est horizontale, à la hauteur `line_y` de la scène. Un véhicule est
compté une seule fois, quand le **centre de sa boîte** (centroïde) passe d'un côté à
l'autre de la ligne entre deux images successives (`src/tracking_count.py`). La
catégorie et le sens comptés sont ceux de l'image du franchissement : « vers le bas »
ou « vers le haut » de l'image. Avec une caméra basse, le centre d'une grande boîte
passe la ligne un peu après le contact visuel du véhicule avec la ligne.

La garde anti-double comptage (`src/count_guard.py`) refuse un franchissement :
- **R1** : la boîte est géante et éphémère ;
- **R2** : c'est le même véhicule suivi sous deux identifiants ;
- **R3** : c'est une boîte partielle d'un véhicule déjà compté.

La règle **E1** compte un véhicule détecté pour la première fois juste après la ligne,
s'il s'en éloigne ensuite. Chaque décision est tracée dans `quality.json`.

Le système n'enregistre ni la marque, ni la couleur, ni la plaque, ni le conducteur.

Limites mesurées : boîtes fusionnées de deux véhicules voisins, voiture avec remorque
parfois comptée deux fois, véhicule masqué par un camion non détecté (section 11 et
`docs/audit_fiabilite_25122026/`).

## 1 bis. Assistant documentaire (RAG)

Page « Assistant RAG » ou `python -m src.rag ask "…"`. Détails : `docs/RAG.md`.

- **Fonctionnement local**, sans clé API. Les sources sont déclarées dans
  `docs/rag/sources.json`, en trois catégories :
  - **technique** : README et documentation du projet, indexés ;
  - **réglementaire** : dossier **vide**, aucun texte officiel n'a été fourni ;
  - **pédagogique** : dossier vide.
- **Chaîne** : extraction PDF (`pypdf`, page par page), Markdown par section,
  découpage avec métadonnées (fichier, page, section), embeddings, base
  vectorielle locale (`results/rag_index/`), recherche cosinus, citations.
- **Embeddings** :
  - par défaut, **TF-IDF lexical** calculé en numpy (aucun modèle) ;
  - en option, `bge-m3` via un Ollama local.
- **Réponse** :
  - par défaut, **recherche documentaire** : passages cités, aucune réponse
    rédigée ;
  - en option, LLM local via Ollama (`qwen2.5:1.5b`), dont les citations sont
    contrôlées : une réponse sans citation valide n'est pas affichée.
- **Garde-fous** :
  - sans passage pertinent : « pas d'information suffisante », sans source ;
  - en recherche lexicale (TF-IDF), un passage n'est retenu que s'il partage
    au moins **2 termes** (racinisés) avec la question : une question hors
    sujet ne reçoit plus de passages au hasard (audit D3, 26/12/2026 ;
    17 questions documentées et 10 hors sujet, `tests/test_rag_pertinence.py`).
    Après cette modification, un index plus ancien est refusé (« reconstruisez-le ») :
    bouton **Construire / mettre à jour l'index** de la page Indexation RAG (administrateur) ou
    `python -m src.rag build` ;
  - avertissement si aucun document réglementaire ne couvre une question
    juridique ;
  - rappel qu'une alerte n'est pas une infraction constatée.
- **Questions sur un événement** (« Pourquoi le véhicule ID 7 a-t-il reçu une
  alerte ? ») :
  - les **faits** viennent de SQLite et de `tracks.csv` ;
  - les documents expliquent seulement la règle.
- **Questions sur les résultats d'une analyse** (« Combien de véhicules ont
  été comptés ? », « Quelles catégories ? », « Quelles alertes ? », « Fais le
  bilan ») :
  - les chiffres sont lus dans la base de l'analyse choisie (ou de la plus
    récente), avec leur source, jamais produits par un LLM ;
  - les alertes sont données avec leur nature (Détection, Estimation,
    Simulation, Séquence contrôlée) ;
  - sans analyse enregistrée, la réponse le dit.
- **Mode affiché** : « recherche documentaire » (extractif), « LLM »
  seulement si le modèle local a réellement rédigé une réponse aux citations
  valides ; sinon retour automatique au mode extractif avec un avertissement.

## 1 ter. Explicabilité

Page « Explicabilité », bouton « Expliquer » de la page Infractions et événements.
Détails : `docs/EXPLICABILITE.md`.

- **Pour chaque événement :**
  - les informations **observées** (YOLO, suivi, feu HSV), **calculées**
    (point au sol, sens, position par rapport à la ligne, vitesse) ;
  - les **paramètres** (limite, marge, fenêtre de lissage, ligne d'arrêt,
    voies et sens autorisés) et les **hypothèses** (calibration non validée,
    feu simulé, sens autorisé saisi par l'opérateur) ;
  - pour un **contresens** : sens observé et autorisé, déplacement du point au
    sol, angle, observations consécutives, contrôle à partir de `tracks.csv` ;
  - la règle déclenchée, la conclusion (« alerte indicative / potentielle, pas
    une infraction ») et les limites.
- **Pour un véhicule suivi :** classe, confiance, boîte, ID, déplacement,
  comptage ; **raison d'une vitesse indisponible** (scène non calibrée, jamais
  entré dans la zone de mesure, moins de 0,5 s dans la zone) ; **changement
  de classe** signalé comme une incertitude du modèle ; avis du **modèle
  externe** deux-roues s'il est activé (présenté comme tel).
- **Visualisation :** image brute de la vidéo avec boîtes, IDs, confiance,
  trajectoire du point au sol, ligne d'arrêt et ligne de comptage.
- **Carte d'occlusion (expérimental) :** baisse de confiance de la détection
  quand on masque chaque zone de la boîte. EigenCAM a été étudié puis écarté
  (cartes non spécifiques à la détection).
- Une donnée absente est affichée « non enregistré », jamais inventée.
- **Pourquoi un véhicule est compté :** ID, classe, image et temps vidéo, sens,
  règle appliquée (« le centre de la boîte franchit la ligne de comptage
  y = N px », ou E1 / R1-R3 de la garde anti-double comptage).
- Ces explications décrivent les **règles du système** appliquées après la
  détection, **pas le raisonnement interne du réseau YOLO** (limite rappelée
  dans chaque explication).

## 1 quater. Authentification et rôles

L'application graphique s'ouvre sur une **page de connexion** : vraie image de trafic
annotée par le système en arrière-plan (fichier local `assets/login/background.jpg`, pas
d'accès Internet), carte de connexion « Welcome Back ». Détails :
`docs/AUTHENTIFICATION.md` (§ 7 pour la présentation).

- **Deux rôles** :
  - **Administrateur** : accès complet, dont la page Paramètres, le choix d'un
    fichier de configuration, la reconstruction de l'index RAG et la page
    **Utilisateurs** (« User Management » : **+ Ajouter un utilisateur**
    Administrateur ou Opérateur, modifier, désactiver ou réactiver des comptes) ;
  - **Opérateur** : analyses vidéo, résultats, alertes (et leur
    qualification), explicabilité, RAG, historique, exports et rapports.
- **Sécurité** :
  - comptes dans `results/auth.db` (SQLite, non versionnée), mots de passe
    hachés en **Argon2id** ;
  - message unique « Identifiant ou mot de passe incorrect » ; verrouillage de
    5 min après 5 échecs ;
  - session fermée après 30 min d'inactivité ou dès que le compte est
    désactivé ;
  - journal des connexions et des refus d'accès.
- **Accès directs** : chaque action réservée revérifie le rôle en base, même
  appelée hors du menu (« Accès refusé : le rôle Opérateur ne permet pas
  de … »).
- **Comptes de démonstration** `admin` et `operateur` : créés au premier
  lancement avec des mots de passe aléatoires, écrits seulement dans
  `results/COMPTES_DEMO.txt` (non versionné). Pour les régénérer :
  `tools\comptes_demo.py --reinitialiser`.

## 2. Architecture

```
vehicle-monitoring/
├── config.py                  chargement + validation de la configuration
├── config.json                configuration de l'équipe (ligne, calibration)
├── config.demo.json           configuration de la vidéo de démonstration
├── config.demo_contresens.json  démo du contresens (voies de test, séquence contrôlée)
├── configs/                   configurations par scène réelle + scenes.json (vidéo ↔ configuration) ;
│                              configs/local/ : scènes créées dans Paramètres (ignoré par Git)
├── requirements.txt           dépendances directes ; requirements-lock.txt : environnement testé complet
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
│   ├── violations.py          M4  ligne d'arrêt, feu rouge, vitesse (lissage, enregistrement), contresens
│   ├── database.py            M4  historique SQLite
│   ├── statistics.py          M4  agrégations, statistiques, export CSV
│   ├── interface.py           M4  interface Tkinter (pages, contrôleur d'analyse)
│   ├── interface_xai.py       M4  pages « Assistant RAG » et « Explicabilité »
│   ├── ui_theme.py            M4  thème sombre (couleurs, styles ttk, graphiques)
│   ├── ui_player.py           M4  lecteur vidéo (relecture, séquence d'un événement)
│   ├── ui_settings.py         M4  page Paramètres + calibration à la souris
│   ├── app_settings.py        M4  préférences de l'interface (results/app_settings.json)
│   ├── rag.py                 M4  assistant documentaire local (RAG) + CLI
│   ├── explainability.py      M4  explications des détections et des alertes
│   ├── assistant.py           M4  questions sur un événement (faits + règles)
│   ├── scenes.py              M4  catalogue des scènes (configs/scenes.json) pour l'interface
│   ├── two_wheelers.py        M4  avis optionnel d'un modèle externe COCO sur les boîtes « motorbike »
│   └── main.py                M4  intégration finale (AnalysisSession) + CLI
├── tests/                     516 tests pytest (voir section 9)
├── tools/                     pick_points.py, tester_lignes.py, evaluate_model.py, inverser_video.py,
│                              tester_nouvelles_videos.py (analyse réelle des scènes « Nouvelle »),
│                              diagnostic_velo_moto.py (classe brute / affichée des deux-roues)
├── models/best.pt             modèle YOLO11n du projet
├── models/externe/           modèle externe COCO optionnel (téléchargé, ignoré par Git)
├── dataset/                   dataset Roboflow (YOLO)
├── docs/captures/             captures d'écran ; docs/exemples_csv/ : exports réels
├── docs/GUIDE_DEMO.md         guide de démonstration
├── docs/VIDEOS_TEST.md        vidéos de test : sources, licences, configurations, limites
├── docs/NOUVELLES_VIDEOS.md   8 nouvelles vidéos (videos/input/nouvelles/) : sources, résultats, limites
├── docs/rag/                  sources du RAG (sources.json, technique/, reglementaire/, pedagogique/)
├── data/  results/            données locales / résultats générés (ignorés par Git)
└── videos/input/              vidéos à analyser (ignorées par Git)
```

Flux d'une image dans `src/main.py` (`AnalysisSession.run`) :

```
read_frames ─► VehicleDetector.track_frame (YOLO + ByteTrack)
            ─► VehicleTrackerCounter.update (IDs, sens, comptage)
            ─► SpeedEstimator.update (km/h brut ou None) ─► SpeedSmoother (médiane glissante)
               ─► SpeedLimitChecker (alerte, sur la vitesse stabilisée)
            ─► feu.update (LightReading stabilisé)
            ─► RedLightViolationDetector / SpeedViolationRecorder / WrongWayDetector
               / CongestionMonitor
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

## 2 bis. Installer et lancer avec Docker (le plus simple)

Il faut seulement Git et Docker Desktop.

```powershell
git clone https://github.com/issame-ariba/Projet_Comptage_de_vehicule_avec_yolo.git
```
```powershell
cd Projet_Comptage_de_vehicule_avec_yolo/Projet/vehicle-monitoring
```
```powershell
Copy-Item .env.example .env
```
Ouvrir `.env` et choisir une clé pour `VEHICULES_API_KEY` (et une autre, différente, pour l'admin).
```powershell
docker compose up --build
```

| Adresse | Contenu |
|---|---|
| http://localhost:8501 | interface web (Streamlit) : choisir « Parking », puis « Lancer l'analyse » |
| http://localhost:8000 | API (FastAPI) et page web avec clé ; documentation sur `/docs` |
| http://localhost:5000 | MLflow : les entraînements |

L'image tourne sur CPU et contient une vidéo de démonstration.

## 2 ter. Notions des TP dans le projet

| TP | Notion | Où |
|---|---|---|
| 1-2 | API, clé API et rôles (réindexation réservée à l'admin), CORS, page web, tests | `api/`, `web/`, `tests/test_api.py`, `tests/test_api_notions_tp.py` |
| 3 | Interface Streamlit cliente de l'API : onglets Prédiction, Données, Assistant, Signalement | `ui/app.py`, `ui/client.py`, `tests/test_streamlit_api.py` |
| 4 | Package (`pip install -e .`), roue (wheel) construite et installée, commande `comptage-vehicules` | `pyproject.toml`, `tests/test_roue_et_simulateur.py` |
| 5 | MLflow et DVC | `tools/entrainer_mlflow.py`, `.dvc/` |
| 6 | Docker et Compose | `Dockerfile`, `compose.yaml` |
| 7 | CI, surveillance, dérive, déploiement, simulateur de requêtes, comparaison avec Kubeflow / Azure ML | `.github/workflows/ci.yml` (racine), `src/drift.py`, `deploy/`, `tools/simulateur_requetes.py`, `docs/adr/003-mlflow-docker-actions-ou-plateforme.md` |
| 8 | LLM et recherche documentaire, hit@1 et hit@3 | `src/llm.py`, `src/rag.py`, `tools/evaluer_rag.py` |
| 9 | Réponses citées, rôles, attaques mesurées, `/v1/question` `/v1/incident` `/v1/reindex`, audit de sécurité | `src/rag.py`, `rag_eval/`, `tests/test_securite_rag.py`, `docs/AUDIT_SECURITE.md` |
| 10 | Évaluation, explicabilité (route `/v1/analyses/{id}/events/{event_id}/explication`), fiche du modèle, tests de comportement | `tools/evaluer_modeles.py`, `src/explainability.py`, `docs/model_card.md`, `tests/test_comportement_modele.py` |

### Interface web cliente de l'API, simulateur, roue

```powershell
$env:VEHICULES_API_KEY = "une-cle-longue"; $env:VEHICULES_ADMIN_KEY = "une-autre-cle"
.venv\Scripts\python.exe -m uvicorn api.main:app                 # terminal 1 : http://127.0.0.1:8000/docs
.venv\Scripts\python.exe -m streamlit run ui/app.py              # terminal 2 : http://localhost:8501
.venv\Scripts\python.exe tools/simulateur_requetes.py --n 50     # trafic simulé, puis /stats
.venv\Scripts\python.exe -m pip wheel . --no-deps -w dist        # roue : dist/comptage_vehicules-1.0.0-py3-none-any.whl
```
Dans Streamlit, saisir la clé dans la barre latérale. Le mode « Locale » de l'onglet Prédiction
analyse sans API. La roue contient le code (`src`, `api`, `ui`, `config.py`) et la commande
`comptage-vehicules`, mais pas les modèles, vidéos ni scènes. Installée, elle cherche les chemins
relatifs à côté de son `config.py` (dans `site-packages`) : pour analyser, préférer
`pip install -e .` depuis le dépôt, ou une configuration (`--config`) aux chemins absolus.

### Entraînement suivi avec MLflow

```powershell
docker compose run --rm train --epochs 50
```
Essai rapide : `docker compose run --rm train --epochs 1 --fraction 0.05`. Hors Docker (GPU), créer un
environnement séparé, installer PyTorch CUDA puis `pip install -e ".[mlops]"`, et lancer
`python tools/entrainer_mlflow.py`.

### Données (DVC), surveillance, LLM

- `dvc pull` / `dvc push` : `data/dataset_v2` et le modèle 5 classes. Le stockage est un dossier local
  de ce PC (`C:/dvc-stockage-vehicules`) : un clone sur une autre machine ne peut pas les récupérer.
- `python -m src.drift` : compare les vidéos reçues par l'API aux images d'entraînement.
- `/v1/signalement` demande un Ollama local (`OLLAMA_URL`, `OLLAMA_MODEL`) ; le reste fonctionne sans.

## 3. Installation (Windows, Python 3.12)

```powershell
git clone <url-du-depot>
cd vehicle-monitoring
py -3.12 -m venv .venv
.venv\Scripts\activate
# 1) PyTorch avec CUDA 12.8 (GPU NVIDIA) — à installer AVANT le reste
pip install torch==2.8.0 torchvision==0.23.0 --index-url https://download.pytorch.org/whl/cu128
#    sans GPU NVIDIA : pip install torch==2.8.0 torchvision==0.23.0
# 2) Dépendances du projet (versions testées)
pip install -r requirements.txt
#    réinstallation à l'identique de l'environnement testé (dépendances indirectes comprises) :
#    pip install -r requirements-lock.txt
# 3) Vérification
python -c "import torch; print(torch.__version__, torch.cuda.is_available())"
python -c "from ultralytics import YOLO; print(YOLO('models/best.pt').names)"
```

Attendu : `2.8.0+cu128 True` puis `{0: 'bus', 1: 'car', 2: 'motorbike', 3: 'truck'}`.
Sans l'index cu128, pip installe un PyTorch CPU : l'analyse fonctionne, mais plus
lentement.

### Modèle externe optionnel (vérification vélo / moto)

`best.pt` n'a pas de classe vélo. Une **vérification optionnelle** des
boîtes « motorbike » peut utiliser le modèle **pré-entraîné COCO** `yolo11n.pt`
(Ultralytics, **AGPL-3.0**, 5,6 Mo). Ce n'est **pas** le modèle de l'équipe et
il n'est pas versionné (`models/externe/` est ignoré par Git) :

```powershell
mkdir models\externe
curl.exe -L -A "vehicle-monitoring-student-project/1.0" -o models\externe\yolo11n.pt https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt
certutil -hashfile models\externe\yolo11n.pt SHA256
# attendu : 0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1
```

Sans ce fichier, l'analyse fonctionne normalement ; la vérification est
indiquée « modèle externe absent » (voir section 5, `two_wheeler_check`).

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

### Vidéos de test supplémentaires (scènes réelles)

Cinq vidéos Wikimedia Commons (CC0, CC BY 3.0, CC BY-SA 3.0) complètent la démo :
autoroute A40 (vitesses), feux de Gau-Bischofsheim et de Shanghai, rue de
Munich, trafic dense de Cuttack. Sources, auteurs, licences, attributions,
caractéristiques, limites et commandes de téléchargement :
**`docs/VIDEOS_TEST.md`**. Chaque vidéo a sa configuration dans `configs/` ;
l'association est déclarée dans `configs/scenes.json`.

### Nouvelles vidéos réelles (`videos/input/nouvelles/`)

Huit vidéos Wikimedia Commons supplémentaires (CC0, domaine public, CC BY 3.0 /
4.0, CC BY-SA 4.0), converties en MP4 : 2 autoroutes (E18 Ramsum, E63 Tampere),
2 intersections urbaines (Montréal, Tioumen), feux (Gaithersburg), rond-point
(La Crosse, drone), trafic dense (E18 Lysaker), multi-catégories (San
Francisco). Chacune a sa configuration `configs/nouv_*.json` et apparaît dans la
liste « Scène » (titres « Nouvelle - … »). Sources, conversion, téléchargement,
résultats mesurés avec `best.pt` et limites : **`docs/NOUVELLES_VIDEOS.md`**.

## 4. Lancement

Toujours depuis la racine du projet, environnement activé. **Utiliser
`python -m ...`** : `src/statistics.py` porte le nom d'un module standard, et
`python src/main.py` le masquerait.

**Commande exacte sous Windows (PowerShell), sans activer l'environnement :**

```powershell
cd C:\Projet_Comptage_de_vehicule_avec_yolo\Projet\vehicle-monitoring
.venv\Scripts\python.exe -m src.main --video videos\input\car-detection.mp4 --config config.demo.json
```

Dans le tableau ci-dessous, `python` désigne ce `.venv\Scripts\python.exe`.

| Commande | Effet |
|---|---|
| `python -m src.main` | Page de connexion, puis interface graphique (page Supervision vidéo, liste « Scène » : vidéo + configuration adaptée) |
| `python tools\comptes_demo.py` | Crée les 2 comptes de démonstration si la base des comptes est vide (`--liste`, `--reinitialiser`) |
| `python -m src.main --video videos\input\autoroute_a40_dortmund.webm --config configs\autoroute_a40.json` | Interface, scène A40 (vitesse par véhicule, alerte indicative) |
| `python -m src.main --video videos\input\car-detection.mp4 --config config.demo.json` | Interface avec la vidéo pré-sélectionnée |
| `python -m src.main --video V --headless --config config.demo.json` | Analyse sans interface (alertes affichées dans la console) |
| `python -m src.main --video V --headless --show` | Analyse avec fenêtre OpenCV (`q` pour quitter) |
| `python main.py --video V --config config.json` | Pipeline historique du membre 3 (inchangé) |
| `python -m pytest -q -W error` | Tous les tests (avertissements traités comme des erreurs) |
| `python tools\evaluate_model.py --split test` | Évaluation mAP de `best.pt` (copie du split dans `results/eval`) |
| `python tools\evaluer_modeles.py evaluer models\best.pt models\best_5classes_v1.pt` | Comparaison des deux modèles sur le jeu de test indépendant des 6 vidéos de test (P, R, mAP, confusions, manqués ; `results/eval/eval_test_v2.json`) |
| `python tools\tester_nouvelles_videos.py SCÈNES --sans-video --modele models\best_5classes_v1.pt --dossier D` | Analyses réelles avec un autre modèle, dans un dossier séparé |
| `python tools\pick_points.py V` | Cliquer pour relever des coordonnées (ligne, ROI, calibration) |
| `python tools\tester_nouvelles_videos.py` | Analyse réelle (best.pt) des 8 scènes « Nouvelle » ; résultats, aperçus et `resume.json` dans `results/tests_nouvelles_videos/` (base SQLite séparée) |
| `python tools\inverser_video.py V V_inverse` | Séquence contrôlée pour la démo du contresens (vidéo lue à l'envers) |
| `python -m src.traffic_light --video V --roi x1 y1 x2 y2 --csv feu.csv` | Diagnostic HSV du feu image par image |
| `python -m src.rag build` | Construire / mettre à jour l'index documentaire (`results/rag_index/`) |
| `python -m src.rag sources` | Documents indexés, catégorie et statut |
| `python -m src.rag ask "Comment fonctionne la règle du feu rouge ?"` | Question à l'assistant documentaire |

**Choisir une scène dans l'interface.** La liste « Scène » de la page Supervision vidéo
propose chaque vidéo de `videos/input/` avec SA configuration
(`configs/scenes.json`) ; la vidéo et la configuration retenues sont affichées
avant le lancement. Une scène dont la vidéo manque est marquée « [vidéo
absente] » et ne peut pas être lancée (message explicite). Les boutons
« Parcourir… » restent disponibles (vidéos `.mp4`, `.webm`, `.avi`, `.mov`,
`.mkv`) : une vidéo du catalogue choisie à la main reçoit sa configuration, avec
un message ; si la configuration ne correspond pas à la vidéo (par exemple
celle du parking sur l'autoroute), un avertissement s'affiche et le lancement
demande une confirmation.

Avant le lancement, la page affiche aussi la **fiche de la vidéo**, lue avec
OpenCV : catégorie de la scène, résolution, images/s, durée et nombre d'images,
et l'**état de la calibration** (« absente : pas de km/h », « approximative,
non vérifiée : km/h estimés » ou « vérifiée »). L'**aperçu** (première image) montre la
ligne de comptage, la zone de mesure de vitesse, la zone de congestion et la
ligne d'arrêt de la configuration choisie ; il se met à jour quand la
configuration change.

**Vitesse affichée par véhicule** (vidéo annotée et aperçu), quand une
calibration existe. L'étiquette est placée **au-dessus** de la boîte (sous la
boîte, elle disparaissait en bas de l'image) et sa taille suit la résolution :
- ligne 1 : `#ID catégorie` (catégorie unique du véhicule, `src/categories.py` :
  celle du comptage, figée, ou la plus fréquente avant le comptage ; plus de
  « car » / « truck » qui alternent d'une image à l'autre) ;
- ligne 2 : la vitesse ou son état, sans jamais inventer de valeur :
  - `87 km/h` : calibration déclarée vérifiée (`speed.calibration_status`) ;
  - `~87 km/h est.` : **estimation**, calibration non vérifiée ;
  - `... > seuil` : au-dessus de limite + marge (indicatif si non vérifiée) ;
  - « calcul en cours... » : dans la zone de mesure, moins de 3 estimations
    stabilisées (au moins 0,5 s de suivi) ;
  - « hors zone de mesure » : point au sol hors du quadrilatère de calibration ;
  - « mesure instable » : valeur non plausible (> 250 km/h) ;
  - « vitesse masquee » : estimations désactivées (voir ci-dessous).
- La valeur affichée est **tenue 0,5 s** avant d'être rafraîchie (lisibilité) ;
  les valeurs enregistrées ne sont pas modifiées.
- **Tableau « Véhicules et vitesses »** (supervision) : ID, catégorie, sens,
  compté, « Vitesse affichée (lissée) » (même valeur que l'étiquette vidéo),
  « Max (brute) » et « Médiane (brute) » (valeurs du module vitesse, identiques à
  l'historique et à l'export CSV), « Statut vitesse » (calibrée, estimée,
  dernière mesure, ou « indisponible : » + raison : scène non calibrée, hors
  zone, calcul en cours, mesure instable). Au-dessus, la ligne « Limite » donne
  la valeur, la marge, « DÉMONSTRATION » si c'est un réglage de démo, la
  source (`speed.limit_source`) et si un dépassement est VÉRIFIÉ ou seulement
  ESTIMÉ ; sur une scène non calibrée, elle indique « non applicable ».
- La **zone de mesure** (quadrilatère de calibration) est tracée en pointillés
  jaunes « zone de mesure de vitesse ».

Affichage des estimations : la préférence **« Afficher les vitesses estimées »**
(page Paramètres, **activée par défaut depuis le 30/12/2026**, désactivée du 26 au
29/12/2026 ; enregistrée dans `results/app_settings.json`) affiche la vitesse
estimée de chaque véhicule d'une calibration non vérifiée, toujours avec la mention
« est. » ou « * » : aucune calibration des scènes fournies n'est validée. Décochée,
les km/h sont affichés « masquée » (vidéo, tableaux, tableau de bord, PDF), **même si
la configuration de la scène autorise les estimations** (`speed.show_unverified_kmh`,
vrai pour l'A40, Ramsum et « parking vitesses » ; corrigé le 29/12/2026, l'A40
affichait encore « 48.2* »). En mode console (`--headless`), seule la
configuration compte. Le bandeau affiche la limite et
la marge ; `Limite DEMO` quand `speed.demo_limit` vaut `true` (limite choisie
pour la démonstration, pas la signalisation réelle). Une alerte indicative
s'affiche dans un bandeau orange « Dépassement potentiel INDICATIF », jamais
comme un excès confirmé.

**Calibrer une nouvelle vidéo.** Page **Paramètres** : choisir la vidéo
(page Supervision), cliquer **Calibrer** puis les 4 coins d'un rectangle au sol
de dimensions connues (haut-gauche, haut-droit, bas-droit, bas-gauche) et la
ligne de comptage ; saisir largeur et longueur en mètres, la limite et la
marge ; **Valider** (contrôle par `config.py`) ; **Enregistrer comme scène**
écrit `configs/local/local_<nom>.json` et l'ajoute à la liste « Scène ». Les
configurations partagées de `configs/` ne sont jamais écrasées. Laisser le
statut à `unverified` tant que la vitesse n'a pas été contrôlée (section 10).

Sorties d'une analyse `n` : `results/analysis_000n/annotated.mp4`,
`results/analysis_000n/tracks.csv`, `results/analysis_000n/captures/*.jpg`,
`results/analysis_000n/quality.json` (doublons possibles : paires d'IDs dont
les boîtes se recouvrent (IoU ≥ 0,6) pendant au moins 3 images, et si les deux
ont été comptés ; **information seulement**, les comptages ne sont pas modifiés).
L'historique, conservé après fermeture, se trouve dans `results/traffic_history.db`.
Le journal d'erreurs de l'interface est `results/logs/app.log`.

## 4 bis. Pages de l'interface

| Page | Contenu |
|---|---|
| Tableau de bord | indicateurs de l'analyse choisie (véhicules comptés, suivis, vitesse moyenne et max, alertes, doublons possibles), graphiques (catégories, sens, alertes par type, trafic par période), analyses récentes (double-clic : ouvrir), export CSV, rapport PDF |
| Supervision vidéo | choix de la scène ou d'une vidéo + configuration ; **Lancer**, **Pause / Reprendre**, **Arrêter**, **Plein écran** (F11, Échap pour sortir) ; calques affichables (boîtes, étiquettes, vitesses, lignes, zones, trajectoires) ; progression et images/s ; compteurs, feu, alertes en direct, véhicules et vitesses, catégories |
| Infractions et événements | filtres analyse / type / catégorie / statut / **nature** ; capture ; **Voir la séquence** (relecture à partir de t − 2 s) ; **Expliquer** ; revue Confirmée / Rejetée / À vérifier ; export CSV des lignes filtrées |
| Historique | recherche, filtre par statut, détails d'une analyse (comptages, alertes, doublons suspects, sorties), CSV véhicules, rapport PDF, ouvrir le dossier, **Revoir la vidéo** (lecture / pause / position) |
| Assistant RAG | conversation : questions documentaires et sur les résultats, avec sources (section 1 bis) ; état de l'index en lecture seule |
| Explicabilité | explication d'un événement ou d'un véhicule suivi (section 1 ter) |
| Paramètres | préférence d'affichage des vitesses estimées ; limite, marge, confirmation, lissage, ligne, calibration (saisie ou à la souris), statut, validation, scène locale |
| Indexation RAG (administrateur) | documents de la base de connaissances, passages par catégorie, **Construire / mettre à jour l'index**, ouvrir un document ; page absente pour l'opérateur (30/12/2026) |

**Nature d'un événement** (colonne affichée, non enregistrée) : « Séquence
contrôlée » (vidéo fabriquée pour la démo, par ex. A40 inversée), « Simulation »
(feu simulé ou manuel), « Estimation » (vitesse avec calibration non vérifiée),
« Mesure calibrée » (vitesse avec calibration vérifiée), « Détection » (autres
cas). Elle rappelle ce qui est réellement observé ; toutes les alertes restent
à vérifier.

Captures de l'interface réelle (`docs/captures/`) : `gui_dashboard.png`,
`gui_supervision_vitesses.png` (A40), `gui_parking_vitesses.png`, `gui_contresens.png`,
`gui_evenements.png`, `gui_relecture.png`, `gui_history.png`, `gui_parametres.png`,
`gui_calibration.png`, `gui_rag.png`, `gui_explicabilite.png`.

![Supervision vidéo, autoroute A40](docs/captures/gui_supervision_vitesses.png)

## 5. Configuration (`config.json`)

Seules `line_y` et `calibration` existaient avant l'intégration ; elles sont
inchangées. Toutes les autres clés sont optionnelles, avec des valeurs par
défaut dans `config.py`, et une erreur de configuration produit un message clair.

| Clé | Rôle | Défaut |
|---|---|---|
| `line_y` | ligne de comptage horizontale (px) | 300 |
| `calibration` | `image_points` (4 coins au sol : haut-gauche, haut-droit, bas-droit, bas-gauche), `width_m`, `length_m` | `null` (pas de vitesse) |
| `speed.calibration_status` | `verified` seulement si la calibration a été mesurée ou contrôlée | `unverified` |
| `speed.show_unverified_kmh` | `false` : km/h **masqués** tant que la calibration n'est pas `verified` (mention « calibration non validée ») ; `true` : estimations affichées et marquées (« ~N km/h est. » sur la vidéo, « * » dans les tableaux, captures, console, historique, statistiques). Dans l'interface, la préférence « Afficher les vitesses estimées » (active par défaut) force `true` pour la session | `false` |
| `speed.unverified_alerts` | alertes de vitesse quand la calibration n'est **pas** `verified` : `"indicative"` = événements distincts **« Vitesse indicative »** (`speeding_indicative`), jamais enregistrés comme excès de vitesse ; `"off"` = aucune alerte de vitesse (les estimations restent dans `tracks.csv`, la table `vehicles` et les exports). Sans effet si la calibration est `verified` (événements `speeding` normaux) | `"indicative"` |
| `speed.limit_kmh`, `margin_kmh`, `min_consecutive` | limite, marge, nombre de mesures consécutives au-dessus | 50, 5, 5 |
| `speed.smoothing_window` | stabilisation temporelle : médiane glissante des N dernières estimations brutes d'un véhicule, utilisée pour la comparaison à la limite et l'affichage (entier ≥ 1 ; 1 = pas de lissage). Les valeurs brutes restent dans `tracks.csv` (`speed_kmh`), la valeur stabilisée est dans `speed_smoothed_kmh` | 5 |
| `traffic_light.mode` | `off`, `hsv`, `schedule` (cycle simulé), `manual` (boutons de l'interface) | `off` |
| `traffic_light.roi` | `[x1, y1, x2, y2]` du feu (mode `hsv`) | — |
| `traffic_light.s_min`, `v_min`, `min_ratio`, `min_margin` | seuils HSV : saturation, luminosité, part de pixels, dominance | 90, 120, 0.03, 1.5 |
| `traffic_light.window`, `min_votes`, `hold_frames` | stabilisation : fenêtre, votes, maintien si incertain | 7, 5, 15 |
| `traffic_light.cycle`, `offset_s` | cycle simulé `[["green", 10], ["yellow", 3], ["red", 10]]` | — |
| `stop_line.points` | 2 points de la ligne d'arrêt (peut être oblique) | `null` (règle désactivée) |
| `stop_line.crossing_direction` ou `after_point` | côté « franchi » (`down`/`up`/`left`/`right` ou un point au-delà) | `down` |
| `violations.confirm_frames`, `min_red_duration_s` | confirmation après franchissement ; rouge depuis au moins N s | 3, 0.5 |
| `violations.allowed_directions` | sens soumis à la règle du feu rouge : `null` (tous) ou liste parmi `"down"`, `"up"`. Le sens est celui du **point au sol au franchissement** (repli sur le sens du suivi si le déplacement est surtout horizontal). Une ligne d'arrêt plutôt horizontale dont `crossing_direction` (`up`/`down`) est exclue de cette liste est **refusée** (aucune alerte ne serait possible) | `null` |
| `congestion.low_threshold`, `high_threshold`, `slow_speed_kmh`, `min_duration_s` | seuils de densité, vitesse lente, durée minimale | 5, 12, 10 km/h, 5 s |
| `congestion.zone` | zone de surveillance : polygone **simple** (côtés qui ne se croisent pas ; concave accepté) d'au moins 3 points `[x, y]` numériques (pas de `true`/`false`) **en pixels de l'image** (pas en proportions), même repère que `line_y` ; un véhicule y est compté si son point au sol (milieu du bas de la boîte) est dedans ou sur le bord ; `null` = toute l'image | `null` |
| `wrong_way` | règle du contresens : `null` (désactivée) ou `{"lanes": [...], ...}`. Chaque voie : `name`, `zone` (polygone en pixels comme `congestion.zone`, `null` = toute l'image), `allowed_direction` (`"down"`, `"up"`, `"left"`, `"right"` ou vecteur `[dx, dy]` en pixels, y vers le bas). Paramètres : `min_displacement_px` (déplacement minimal du point au sol entre les deux positions comparées), `window` (écart, en observations du même ID, entre ces positions), `min_observations` (observations à contresens **consécutives** exigées), `max_angle_deg` (écart angulaire maximal avec le sens interdit, dans ]0, 90[), `max_gap_frames` (absence au-delà de laquelle l'historique d'un ID repart de zéro) | `null` ; 20 px, 5, 5, 45°, 5 |
| `two_wheeler_check` | vérification des boîtes « motorbike » par le modèle externe COCO : `enabled`, `model_path`, `conf`, `max_checks` (vérifications par ID), `every_n_frames`. Ne change **jamais** la classe ni le comptage de `best.pt` : ajoute un avis « vélo probable / moto confirmée / non confirmé » (vidéo, tableau des véhicules, `two_wheelers.json`, explication). Activée dans les configurations de San Francisco, Montréal, Tioumen, Lysaker, Cuttack et Munich. `count_bicycles_separately` (mode **explicite**, exige `enabled`) : un « motorbike » jugé « vélo probable » est compté dans la catégorie `bicycle` (retiré de `motorbike`, jamais compté deux fois) ; activé dans **aucune** configuration livrée | `enabled: false`, `models/externe/yolo11n.pt`, 0.25, 5, 2, `count_bicycles_separately: false` |
| `speed.limit_source` | origine de `limit_kmh` affichée sous le tableau des véhicules (ex. « panneau visible ») ; `null` = « non renseignée » | `null` |
| `output.*` | dossier, base SQLite, vidéo annotée, captures | `results/` |
| `rag.*` | assistant documentaire : `manifest`, `index_dir`, `embedding_backend` (`tfidf`/`ollama`), `embedding_model`, `llm_backend` (`none`/`ollama`), `llm_model`, `ollama_url`, `top_k`, `min_score`, `chunk_size`, `chunk_overlap` (détails : `docs/RAG.md`) | `tfidf`, `none` (aucun LLM) |

## 6. Règles d'infraction (section 7 du cahier)

**Feu rouge.** Une alerte n'est créée que si **toutes** ces conditions sont réunies :
1. le véhicule (ID de suivi) a été vu du côté d'approche ;
2. son point de contact au sol (milieu du bas de la boîte) traverse réellement
   le segment de la ligne d'arrêt, dans le sens configuré ;
3. au moment du franchissement, l'état **stabilisé** du feu est rouge depuis au
   moins `min_red_duration_s` ;
4. le véhicule reste au-delà de la ligne pendant `confirm_frames` images.

Si `allowed_directions` est défini, le sens retenu est celui du **déplacement du
point au sol** entre la dernière position avant la ligne et la position après :
`down` si y augmente, `up` s'il diminue, à condition que ce déplacement soit
surtout vertical (|dy| ≥ |dx|). Sinon (ligne verticale, déplacement latéral), on
reprend le sens fourni par le suivi (membre 2, centre de la boîte). Si aucun sens
n'est connu, le véhicule n'est **pas** signalé. Les `details` de l'événement
indiquent `direction`, `direction_source` (`ground_point` ou `tracker`),
`direction_ground` et `direction_tracker`. Cela corrige le cas d'une boîte qui
grandit (véhicule qui s'approche) : son centre monte alors que le véhicule
descend, et l'ancien filtre sur le centre écartait le vrai franchissement.

Avec un feu inconnu, aucune alerte n'est créée ; le franchissement est compté
comme « indéterminé ». Il y a une seule alerte par ID, sans doublon (contrainte
SQLite unique). La capture correspond à l'image du franchissement.

**Excès de vitesse.** Le calcul de vitesse est celui du membre 3
(`SpeedEstimator`), inchangé. Entre lui et `SpeedLimitChecker` (inchangé),
`SpeedSmoother` (membre 4, `speed.smoothing_window`, 5 par défaut) calcule pour
chaque véhicule la **médiane glissante** de ses dernières estimations brutes.
La médiane n'est produite qu'à partir de `window // 2 + 1` estimations (3 pour
5) : une mesure aberrante isolée reste minoritaire et ne peut ni déclencher ni
fixer seule une alerte. Une estimation indisponible (véhicule hors de la zone
calibrée) vide l'historique. Prix à payer : l'alerte arrive 2 mesures plus tard
qu'en brut (fenêtre 5). `SpeedLimitChecker` compare ensuite la vitesse
stabilisée à `limit_kmh + margin_kmh` et exige `min_consecutive` mesures
consécutives au-dessus ; une mesure indisponible remet le compteur à zéro ; une
seule alerte par véhicule. Les `details` de l'événement contiennent
`smoothing_window`, `speed_basis` (`mediane_glissante` ou `estimation_brute`),
`raw_speeds_window_kmh` (estimations brutes de la fenêtre) et `raw_speed_kmh`.
Aucune vitesse n'est jamais calculée sans calibration (`calibration: null` →
pas de km/h, pas d'alerte).

**Circulation potentielle à contresens** (`wrong_way`, désactivée par défaut).
« Vers le haut » ou « vers le bas » ne signifie **pas** contresens : le sens
autorisé est défini **voie par voie** dans la configuration, selon la scène. Le
suivi du membre 2 (`tracking_count.py`, non modifié) fournit seulement les ID ;
son sens instantané (centre de la boîte) n'est pas utilisé par la règle.
Pour chaque ID, sur le point au sol (milieu du bas de la boîte) :
1. la voie est celle dont la zone contient le point ; hors voie ou changement
   de voie, l'historique repart de zéro ;
2. une observation compare la position actuelle à celle mémorisée `window`
   observations plus tôt (même ID, même voie) ; un déplacement inférieur à
   `min_displacement_px` (tremblement de boîte, véhicule arrêté) ne permet
   aucune conclusion et remet la confirmation à zéro ;
3. l'observation est « à contresens » si ce déplacement fait un angle d'au plus
   `max_angle_deg` avec le sens **opposé** au sens autorisé ; un déplacement
   latéral (changement de file) ou dans le bon sens remet la confirmation à zéro ;
4. alerte après `min_observations` observations à contresens **consécutives** ;
   un seul événement par ID ; un ID absent plus de `max_gap_frames` images repart
   de zéro (pas de déplacement calculé à travers une disparition).
L'événement `wrong_way` (« Contresens (potentiel) ») enregistre l'ID, la voie, le
sens observé et le sens autorisé (nom et vecteur), le déplacement, l'angle, le
nombre d'observations, la première image à contresens, l'heure vidéo et la
capture. Exemple de syntaxe (zones à relever sur **votre** scène avec
`tools/pick_points.py`) :

```json
"wrong_way": {
  "lanes": [
    {"name": "voie gauche", "zone": [[0, 0], [300, 0], [300, 432], [0, 432]], "allowed_direction": "down"},
    {"name": "voie droite", "zone": [[300, 0], [768, 0], [768, 432], [300, 432]], "allowed_direction": "up"}
  ],
  "min_displacement_px": 20, "window": 5, "min_observations": 5, "max_angle_deg": 45, "max_gap_frames": 5
}
```

**Signalement visuel.** Vidéo annotée : boîte **rouge** épaisse + « CONTRESENS »
et bandeau rouge « VEHICULE A CONTRESENS (potentiel) » ; boîte **magenta** +
« EXCES » et bandeau magenta « EXCES DE VITESSE (potentiel) » (calibration
vérifiée seulement) ; boîte **orange** + « indicatif » pour une vitesse
indicative, sans bandeau. Les voies et leur sens autorisé (flèches cyan) sont
dessinés. Tableau de bord : bandeaux rouge (contresens) et magenta (excès) au-
dessus de la vidéo, colonne « Détail » (vitesse et seuil, ou sens observé et
autorisé) et lignes colorées dans la liste des alertes. Capture d'un contresens :
flèche rouge du déplacement observé, flèche cyan du sens autorisé, sens observé
et autorisé écrits sur l'image.

**Affichage des vitesses (règle 7.1).** Une seule règle, `speed_display_mode`
dans `src/main.py`, s'applique à la vidéo annotée, aux captures, à la console et
à l'interface (alertes, véhicules, historique, statistiques) :

| Calibration | `show_unverified_kmh` | Affichage |
|---|---|---|
| `verified` | indifférent | km/h normaux |
| non vérifiée | `false` (défaut) | **masqués** (« masquée », « calibration non validée ») |
| non vérifiée | `true` | estimations, **chaque valeur suivie de « * »** + mention « estimation non validée » |

 Les calculs du membre 3 ne
changent pas : les valeurs brutes restent dans `tracks.csv`, la base SQLite et
les exports CSV, où elles doivent être lues comme des **estimations non
validées** (la colonne `calibration_status` de chaque export l'indique).

**Alertes de vitesse selon la calibration (`speed.unverified_alerts`).**
`SpeedEstimator` et `SpeedLimitChecker` (membre 3) ne sont pas modifiés ; seule
la façon d'enregistrer leurs alertes dépend de la calibration :

| Calibration | `unverified_alerts` | Événement enregistré | Libellé |
|---|---|---|---|
| `verified` | indifférent | `speeding` | « Excès de vitesse (potentiel) » |
| non vérifiée | `"indicative"` (défaut) | `speeding_indicative` | « Vitesse indicative (calibration non validée) » |
| non vérifiée | `"off"` | aucun | — (estimations conservées) |
| absente, ou pas de limite | indifférent | aucun | — |

Une vitesse non validée n'est donc **jamais** enregistrée comme excès de vitesse.
La distinction est la même partout :
- **interface** : type « Vitesse indicative » dans les alertes, l'historique et
  le filtre ; avertissement « Ce ne sont PAS des excès de vitesse constatés » (ou
  « Alertes de vitesse désactivées » en mode `off`) ;
- **vidéo annotée** : boîte **orange** (rouge = alerte) ;
- **capture** : cadre orange, mention « VITESSE INDICATIVE : calibration non
  verifiee, PAS une infraction » ;
- **console** : « vitesse indicative (calibration non validée), pas une infraction » ;
- **SQLite et CSV** : `event_type = speeding_indicative`, `calibration_status`
  et `alert_basis = estimation_non_validee` dans `details_json`, colonne
  `calibration_status` des exports.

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

La page **Infractions et événements** permet de filtrer par analyse, type,
catégorie, statut et nature, d'afficher la capture, de revoir la séquence, de
marquer un événement « confirmé », « rejeté » ou « à vérifier », et d'exporter.
La page **Historique** liste les analyses (recherche, statut), exporte les
véhicules en CSV et produit un **rapport PDF** (résumé, graphiques, table des
événements avec leur nature).

Colonnes documentées (encodage UTF-8 avec BOM, lisible dans Excel) :

| Fichier | Colonnes |
|---|---|
| événements | `analysis_id, event_id, event_type, video_time_s, frame_index, track_id, vehicle_class, speed_kmh, speed_limit_kmh, light_state, confidence, snapshot_path, review_status, details_json, speed_nature, calibration_status` (`details_json` : sens observé et autorisé d'un contresens, fenêtre de lissage et estimations brutes d'une alerte de vitesse, etc.) |
| véhicules | `analysis_id, track_id, vehicle_class, first_time_s, last_time_s, direction, counted, counted_time_s, last_speed_kmh, max_speed_kmh, median_speed_kmh, n_speed_samples, speed_nature, calibration_status` |
| statistiques | `analysis_id, dimension, key, value` (totaux, par catégorie, par sens, par type, **dimension `alertes`** avec des compteurs séparés : `excès_de_vitesse_calibration_vérifiée`, `vitesses_indicatives_non_validées`, `contresens_potentiels`, `feux_rouges_potentiels`, `congestions`, par période, vitesses, et la ligne `vitesse, calibration_status`) |
| `tracks.csv` (par image) | colonnes du pipeline du membre 3 (dont `speed_kmh` **brute**) + `light_state`, `calibration_status`, `speed_smoothed_kmh` (médiane glissante, vide tant qu'il n'y a pas assez d'estimations) |

`calibration_status` vaut :
- `verified` : km/h issus d'une calibration vérifiée ;
- `unverified` : km/h **bruts**, estimations non validées ;
- `absente` : pas de calibration, donc pas de vitesse.

Les valeurs brutes ne sont jamais supprimées. La colonne a été ajoutée en
dernière position pour ne pas décaler les colonnes existantes.

`speed_nature` (avant-dernière colonne, 26/12/2026) dit en clair, sur chaque
ligne qui porte des km/h, ce qu'ils valent : `mesure (calibration verifiee)`,
`estimation NON validee - pas une mesure`, ou
`estimation NON validee - statut de calibration inconnu` ; elle est vide quand
la ligne n'a aucune vitesse. Un export ne présente donc jamais une estimation
non validée comme une mesure.

**Catégorie et sens d'un véhicule** (table `vehicles`, `vehicules.csv`,
statistiques) :
- véhicule **compté** (`counted = 1`) : catégorie et sens **au moment du
  franchissement de la ligne de comptage**, c'est-à-dire les valeurs mêmes que
  le tracker du membre 2 ajoute aux compteurs du tableau de bord
  (`analyses.by_class_json`, `by_direction_json`). Ils sont figés : un
  tremblement ou un changement de sens après le franchissement ne les modifie
  pas. Tableau de bord, base, statistiques et CSV donnent donc les mêmes totaux ;
- véhicule **non compté** : catégorie majoritaire et dernier sens observé, à
  titre descriptif ; ces véhicules n'entrent dans aucun comptage.

Les analyses enregistrées **avant** cette règle (base existante) gardent
l'ancienne règle (classe majoritaire, dernier sens), qui pouvait différer du
tableau de bord.

`event_type` vaut `red_light`, `speeding`, `speeding_indicative` (calibration non vérifiée), `wrong_way` ou `congestion`. Des exemples réels,
issus de l'analyse de la vidéo de démonstration, sont dans `docs/exemples_csv/`.

## 8. Procédure de démonstration (environ 10 minutes)

Le déroulé complet (contresens, RAG, explicabilité, ce qui est validé ou
expérimental) est dans **`docs/GUIDE_DEMO.md`**. Version courte :

1. `python -m pytest -q -W error` : 516 tests réussis, en 2 à 4 minutes (voir section 9).
2. `python -m src.main --video videos\input\car-detection.mp4 --config config.demo.json`
3. **Supervision vidéo** : cliquer **Lancer l'analyse**. On voit :
   - la vidéo annotée, avec ID, catégorie et vitesse estimée « ~N km/h est. »
     au-dessus de chaque véhicule (calibration de la démo non vérifiée ; décocher
     « Afficher les vitesses estimées » dans Paramètres pour masquer les km/h) ; **Pause** fige l'image,
     **Plein écran** (F11) agrandit la vidéo ;
   - la ligne de comptage (bleue) et la ligne d'arrêt, colorée selon le feu ;
   - le feu **simulé** (affiché « simulé ») et les compteurs par catégorie et par sens ;
   - les alertes qui apparaissent dans la liste.
4. Relancer, puis cliquer **Arrêter** au milieu : le statut « arrêtée » est
   enregistré dans l'historique.
5. Onglet **Véhicules et vitesses** du panneau latéral : IDs, sens, comptage,
   vitesses « masquée » (ou marquées « * » si l'option est cochée).
6. **Infractions et événements** : sélectionner un événement pour afficher sa
   capture et sa nature ; **Voir la séquence** ; le marquer confirmé ou rejeté ;
   exporter en CSV.
7. **Tableau de bord** : période de 10 s, **Afficher** (graphiques),
   export CSV, **Rapport PDF**. **Historique** : **Revoir la vidéo**.
8. Pour montrer le mode **manuel**, créer une copie de `config.demo.json` avec
   `"traffic_light": {"mode": "manual"}`. Les boutons ROUGE/ORANGE/VERT
   apparaissent pendant l'analyse.

Résultat attendu sur la vidéo de démonstration (mesuré, voir le rapport) :
4 voitures comptées (2 vers le bas, 2 vers le haut), 1 alerte feu rouge avec un
feu **simulé** (id 17 ; la vidéo ne contient aucun feu) et 2 alertes de vitesse
**indicative** (ids 7 et 17), qui ne sont pas des excès de vitesse. La limite de 10 km/h est un réglage de démonstration et les
vitesses ne sont **pas validées en km/h** (calibration approximative).

## 9. Tests

`python -m pytest -q -W error` lance **728 tests** (`-W error` : avertissements
traités comme des erreurs). Résultat attendu :
- **728 réussis, 0 ignoré** le 31/12/2026 (3 min 29, CPU seul), avec les extras
  `api`, `ui` et `dev` installés : `pip install -e ".[api,ui,dev]"`. Sans `fastapi`,
  `tests/test_api.py` est ignoré ; sans `streamlit`, le test de l'interface web l'est aussi ;
  672 avant l'ajout des notions des TP ; 662 le 29/12/2026 (mesuré dans le dossier du projet, en 4 min 46 ; 655 en 3 min 38 après la
  refonte de la connexion ; 640 en 4 min 23 avant ; 2 min 56 pour 573 tests le 25/12/2026) ;
- sans les vidéos de `videos/input/nouvelles/`, les 8 tests
  `test_video_reelle_lisible_et_caracteristiques` sont ignorés ; sans
  `models/best.pt`, `test_classes_declarees_dans_best_pt` l'est aussi ;
- sans la vidéo `videos/input/car-detection.mp4` (clone neuf sans
  téléchargement), `test_tracking_reel_ids_et_comptage` est ignoré (1 ignoré) ;
  les nouveaux tests de scènes n'ont besoin d'aucune vidéo (résolutions notées
  dans le test). Ce cas n'a pas été réexécuté dans une copie propre lors de la
  section 12.

`test_detection_model.py` (et `test_explainability.py::test_carte_d_occlusion_vrai_modele`,
ignoré sans modèle ni images) a besoin de `models/best.pt` **et** des images de
`dataset/test/images` : si le modèle est présent sans ces images,
`test_detection_sur_images_reelles_du_jeu_de_test` échoue (« assert 0 >= 20 »).
Il ne s'agit pas d'un défaut du code, mais d'une copie de travail incomplète.

Historique : 97 tests au commit `37d0bec` (96 + 1 ignoré sans la vidéo),
134 au commit `f03f4a9` (133 + 1 ignoré), 171 après les corrections de
l'audit de compatibilité (`RAPPORT_CORRECTIONS.md`, section 7), 201 après I2 et
m2 (section 8), 265 avec le RAG et l'explicabilité (section 9), 320 avec la
stabilisation des vitesses et le contresens (section 10), 321 après la
stabilisation finale (section 11), 367 avec la vitesse par véhicule, les scènes
réelles et la sélection de scène (section 12, `tests/test_speed_overlay_and_scenes.py`),
393 avec l'affichage final des vitesses, le contrôle des doublons et les pages de
l'interface (section 13, `tests/test_speed_display_final.py`, `tests/test_interface_final.py`),
447 avec les nouvelles vidéos, la fiche et l'aperçu de la sélection, la vitesse
« dernière mesure » et la chaîne des classes (section 14,
`tests/test_nouvelles_videos.py`, `tests/test_classes_modele.py`), 480 avec les questions sur
les résultats d'une analyse, l'avis externe vélo/moto, la fin d'analyse après une erreur
disque et la note des classes visible (section 15, `tests/test_assistant_analyse.py`,
`tests/test_two_wheelers.py`, `tests/test_fin_analyse_erreur_disque.py`), 516 avec le
statut de vitesse par véhicule, la limite et sa source, les scènes réelles de recherche
d'infractions, la catégorie unique et le mode vélo (section 16,
`tests/test_vitesse_supervision.py`, `tests/test_scenes_infractions.py`,
`tests/test_categories.py`), 544 avec la garde anti-double comptage, le choix du
modèle, la fermeture des analyses orphelines et le correctif Tkinter (section 17,
`tests/test_count_guard.py`, `tests/test_choix_modele.py`,
`tests/test_analyses_orphelines.py`, `tests/test_tk_thread_gc.py`), 564 avec les règles R3
et E1 et l'outil de diagnostic du comptage (`tests/test_count_guard.py`,
`tests/test_diagnostic_comptage.py`), 573 après l'audit de fiabilité du 25/12/2026 (attribut
non enregistré signalé, règle de comptage documentée : `tests/test_assistant_analyse.py`,
`tests/test_rag_documentation.py`), 604 après la finalisation du 26/12/2026 (RAG hors sujet,
vitesses masquées par défaut, colonne `speed_nature` : `tests/test_rag_pertinence.py`,
`tests/test_statistics.py`), 638 avec l'explication de la règle de comptage et
l'authentification (`tests/test_explainability.py`, `tests/test_auth.py`, `tests/test_auth_interface.py`), 640 après la vérification finale du 29/12/2026
(thread du RAG après reconnexion, km/h masqués même si la scène les autorise :
`tests/test_tk_thread_gc.py`, `tests/test_interface_final.py`), 655 après la refonte de la page
de connexion et de la page « User Management » (`tests/test_auth_interface.py`), 662 avec le
statut « Verrouillé » et la validation du nom complet dans `AuthService` (`tests/test_auth.py`), 672 avec les améliorations du 30/12/2026 (alertes par type, fiche du
véhicule, préchauffage, assistant : `tests/test_ameliorations_30122026.py`), 686 avec
les notions des TP (API, dérive, sécurité du RAG, MLflow : `tests/test_api.py`,
`tests/test_drift.py`, `tests/test_securite_rag.py`, `tests/test_web_mlflow.py`), 697 avec
les extras installés et les tests Streamlit, package et DVC (`tests/test_notions_tp.py`), 728 avec
les notions des TP du 31/12/2026 (CORS, `/incident`, route d'explication, client Streamlit de l'API,
roue, simulateur, hit@k, attaques reformulées, comportement du modèle : `tests/test_api_notions_tp.py`,
`tests/test_streamlit_api.py`, `tests/test_roue_et_simulateur.py`, `tests/test_comportement_modele.py`).

Les données synthétiques sont signalées dans chaque fichier ;
`tests/synthetic.py` décrit la scène utilisée. Seuls les 3 tests de
`test_detection_model.py` et `test_carte_d_occlusion_vrai_modele` utilisent le
vrai modèle et de vraies données.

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
| `test_interface.py` | contrôleur ; fenêtre Tk réelle : lancer, arrêter, historique, statistiques, sélection après une 2ᵉ analyse, km/h masqués / marqués « * » / vérifiés, boutons d'export CSV, sélection conservée après une revue |
| `test_counting_consistency.py` | scénario P2 de l'audit : catégorie et sens au franchissement identiques entre tracker, base, CSV et statistiques |
| `test_config.py` | valeurs par défaut, erreurs de configuration, nouvelles clés (`allowed_directions`, `zone`, `show_unverified_kmh`) |
| `test_congestion_zone.py` | zone de congestion : polygone convexe/concave, bord, zones invalides (auto-intersection, booléens, doublons), intégration avec et sans zone |
| `test_speed_display_and_directions.py` | 3 modes d'affichage des km/h (vidéo, captures, console, état), `calibration_status` dans `tracks.csv`, `allowed_directions` depuis la configuration |
| `test_rag.py` | RAG : extraction PDF (pages, sections, accents ; PDF fabriqués), PDF illisible, Markdown, découpage, manifeste et documents manquants, embeddings, base vectorielle (sauvegarde, filtre, index absent/corrompu), citations fichier/page/section, questions sans réponse, avertissement réglementaire, LLM simulé (citations valides, invalides, réponse vide, panne), configuration, manifeste livré |
| `test_explainability.py` | explications de détections, suivis, vitesse indicative / vérifiée, feu rouge (position avant/après la ligne, feu simulé), congestion, données absentes non inventées, image explicative, carte d'occlusion (modèle simulé + **vrai `best.pt`**) |
| `test_assistant.py` | questions sur un véhicule ou un événement : faits issus de SQLite, règles issues des documents, véhicule sans alerte ou inconnu, le LLM ne produit jamais les faits |
| `test_interface_xai.py` | onglets « Assistant RAG » et « Explicabilité » dans la vraie fenêtre Tk : index, question, explication depuis l'Historique, suivi, carte d'occlusion |
| `test_wrong_way_and_speeding.py` | vitesse : pic aberrant isolé sans alerte (avec le vrai `SpeedLimitChecker`), dépassement durable détecté avec 2 mesures de retard, remise à zéro, fenêtre 1 = brut, traçabilité ; contresens : sens normal, sens inverse, « up » non contresens en soi, sens du suivi ignoré, bruit (véhicule arrêté, en mouvement), véhicule lent, changement de file, marche arrière brève, ID qui change, disparition/réapparition, plusieurs véhicules et voies, changement de voie, configuration ; intégration (SQLite, capture, CSV `details_json`, statistiques séparées, `tracks.csv` brut + lissé, calibration vérifiée / indicative / `off`) ; vidéo annotée et captures ; explications ; assistant ; interface Tk (bandeaux, détails, filtre, statistiques) |
| `test_speed_overlay_and_scenes.py` | vitesse par véhicule sur la vidéo, catalogue de scènes, sélection de scène dans l'interface |
| `test_speed_display_final.py` | états de la vitesse affichée (calcul en cours, hors zone, instable, tenue 0,5 s), étiquette au-dessus de la boîte même en bas d'image, taille du texte, zone de mesure tracée, calques, `DuplicateMonitor` |
| `test_interface_final.py` | nature des événements, `quality.json`, préférences, scènes locales, formulaire de paramètres, pause du contrôleur, rapport PDF, lecteur vidéo ; fenêtre Tk réelle : navigation, vitesses estimées, pause/reprise, relecture et séquence d'un événement, filtres, calques, enregistrement d'une scène, indicateurs |
| `test_assistant_analyse.py` | questions sur les résultats d'une analyse : comptages, catégories (limite du modèle), alertes et leur nature lus dans SQLite, analyse choisie ou absente, base vide, questions de règle non détournées, raisons d'une vitesse indisponible, changement de classe |
| `test_two_wheelers.py` | avis du modèle externe vélo/moto : verdicts, recadrage, seules les boîtes « motorbike », modèle absent ou désactivé, configuration, analyse complète où la classe de `best.pt` reste inchangée, `two_wheelers.json`, mention « ext. » seulement sur « motorbike » |
| `test_fin_analyse_erreur_disque.py` | erreur d'écriture (disque plein simulé) : l'analyse est close « error » avec son message, jamais laissée « running » |
| `test_speed_alerts_and_direction.py` | I2 : politique `unverified_alerts` (vérifiée / indicative / off) dans SQLite, CSV, `tracks.csv`, console, capture, interface ; m2 : sens au point au sol (boîte qui grandit, tremblement, boîte presque immobile, ligne verticale et repli), intégration, configuration contradictoire |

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

**Contresens.** Il faut une vidéo où des véhicules circulent réellement à
contresens (ou une scène reconstituée et filmée).
1. Relever les zones de voie avec `tools/pick_points.py` et fixer le sens
   autorisé de chaque voie selon la signalisation réelle.
2. Vérifier d'abord l'absence de fausses alertes sur une vidéo sans contresens
   (manœuvres, changements de file, véhicules arrêtés).
3. Relever à la main chaque véhicule à contresens et comparer aux alertes
   `wrong_way` : vrais positifs, faux positifs, oublis ; ajuster
   `min_displacement_px` (dépend de la résolution et de la distance) et
   `min_observations`.

**Comptage.** Compter à la main les franchissements de la ligne et rapporter
l'écart en %.

## 11. Limites connues

**Deux modèles de détection (24/12/2026).** `models/best.pt` (4 classes) reste
le modèle **par défaut**. `models/best_5classes_v1.pt` (bus, car, motorbike,
truck, bicycle) a été entraîné sur `data/dataset_v2/` et se choisit dans
**Paramètres → Modèle de détection** ; ce choix s'applique à l'analyse
suivante. Sur le jeu de test indépendant, il est nettement meilleur
(mAP50 0,395 contre 0,090). En comptage, il n'est pas meilleur partout : il
compte des doubles sur les véhicules longs, de faux « motorbike » et seulement
207 boîtes de vélos ont servi à l'apprentissage. Il reste donc
**expérimental**, et la vérité du jeu de test doit être relue par un humain.
Détails : `RAPPORT_FINAL_PROJET.md`, § 13. Certaines images COCO
d'entraînement sont NC : usage non commercial.

**Doubles comptages et entrées tardives (25/12/2026).** La garde
`src/count_guard.py` écarte un franchissement dans trois cas : une boîte
éphémère qui recouvre un véhicule déjà suivi (R1), un ID qui recouvre un
véhicule déjà compté (R2), une boîte partielle d'un véhicule déjà compté
reprise en grande boîte (R3, cas San Francisco #351, corrigé). La règle E1
compte un véhicule détecté pour la première fois juste après la ligne (que
le compteur du membre 2 ne pouvait pas compter), sauf s'il reprend un véhicule
déjà compté. Chaque décision est tracée dans `quality.json`, l'historique et
l'explication. Restent non corrigés : les doubles sur véhicules longs du
modèle 5 classes et le camion articulé de Jiangsu (`best.pt`). Les références
de comptage sont des propositions à valider par des humains
(`docs/PROTOCOLE_VALIDATION_HUMAINE.md`) ; chiffres : `RAPPORT_FINAL_PROJET.md`, § 14.
L'audit du 25/12/2026 (`docs/audit_fiabilite_25122026/AUDIT.md`, référence relevée à
l'aveugle, provisoire) mesure en plus : voiture + remorque comptée deux fois (Lysaker,
deux modèles), boîtes fusionnées de véhicules voisins, véhicule masqué par un camion
non détecté, contresens sans alerte quand le suivi est fragmenté ; et, dans le RAG,
un passage hors sujet affiché pour une question sans réponse (recherche lexicale).

**Vélos affichés « motorbike ».** `best.pt` n'a que 4 classes (bus, car,
motorbike, truck), et aucune classe vélo. Un vélo reçoit donc le score
« motorbike ». Ce n'est pas une erreur de correspondance ou d'affichage :
la prédiction brute est identique à la classe affichée. La classe
« motorbike » recouvre aussi des piétons ou des objets sur les scènes denses.
Seul un réentraînement avec des vélos annotés corrigerait ce point
(diagnostic et proposition : `docs/NOUVELLES_VIDEOS.md`, § 8). En attendant,
la vérification optionnelle par le modèle externe COCO (`two_wheeler_check`)
signale les « vélos probables » **sans modifier** la classe ni le comptage ;
l'interface rappelle la limite dans l'onglet Catégories. Le mode explicite
`count_bicycles_separately` compte ces vélos à part : vérifié à l'image, 7 avis
« vélo probable » sur 7 étaient de vrais vélos, mais 1 cycliste de Cuttack a été
déclaré « moto confirmée » et l'avis dépend des images vérifiées ; il reste donc
désactivé par défaut (`RAPPORT_FINAL_PROJET.md`, § 12).

**Voiture / camion / bus.** Des camions sont comptés « car » ou « bus » (A40,
E18, San Francisco) et un bus « car » (Lysaker) : erreur du **modèle**, que ni la
décision sur plusieurs images ni `agnostic_nms` ne corrigent (mesuré sur
135 véhicules comptés étiquetés à la main). Plan de réentraînement :
`docs/PLAN_REENTRAINEMENT_CATEGORIES.md`.

**Ce qui n'est PAS validé sur des données réelles** (logique testée uniquement
sur des données synthétiques) :
1. **Feu HSV** : la lecture de la couleur a été **démontrée sur deux vraies
   vidéos** (Gau-Bischofsheim : jaune puis rouge ; Shanghai : rouge puis vert,
   « inconnu » quand la caméra fait sortir le feu de la ROI), avec des plages HSV
   réglées pour chaque scène. Aucun taux d'accord mesuré image par image.
2. **Passage au feu rouge** : **aucun franchissement au rouge réel n'a été
   observé** (à Gau-Bischofsheim, les véhicules franchissent la ligne avant le
   jaune) ; la règle n'a été démontrée qu'avec un feu **simulé**.
3. **Calibration et vitesse réelle** : la précision des km/h n'a jamais été
   mesurée contre une référence ; la calibration de la démo est approximative.
   Les km/h affichés « est. » sont des **estimations**. Sur l'A40, les véhicules
   lointains (haut de l'image) et ceux du bas de l'image sont « hors zone de
   mesure » : le quadrilatère de calibration ne couvre qu'une partie de la
   chaussée.
4. **Congestion** : l'essai sur une vraie vidéo dense (Cuttack) est un
   **échec du détecteur** (1 à 4 véhicules détectés sur une trentaine) : la
   congestion n'est pas validée sur une scène réelle.
5. **Suivi et comptage** : parking 4/4 ; autoroute A40 25 contre environ 26 à 28
   au comptage manuel (véhicules lointains manqués, quelques camions détectés
   deux fois). Pas de validation chiffrée sur un carrefour ni sur du trafic dense.
6. **Doubles détections** : `best.pt` produit parfois deux boîtes presque
   identiques sur un même camion (« car » et « truck ») avec deux IDs. Le
   contresens n'émet alors qu'une alerte (`wrong_way.duplicate_iou`), mais le
   comptage (membre 2) peut compter le véhicule deux fois ; la correction de
   fond relève du détecteur (membre 1 : suppression des doublons toutes classes
   confondues), non modifié sans accord. `quality.json` et l'Historique
   **signalent** ces paires (« doublons possibles ») sans corriger les
   comptages : une paire signalée peut aussi être deux véhicules réels proches
   (A40 inversée : IDs 163/164).
7. **Débit** : 5 à 48 images/s mesurés sur la même machine (RTX 4060) selon la
   charge du système ; un banc d'essai sans interface au même moment donnait
   aussi 8,5 images/s, la variation ne vient donc pas de l'interface.

Détails :

- **Modèle** : 4 classes (`bus`, `car`, `motorbike`, `truck`), pas 6.
  `best.pt` a été **affiné à partir de `yolo11n.pt` pré-entraîné**
  (`pretrained=True`, 50 époques, dans les métadonnées du fichier), et non
  entraîné depuis zéro. Le jeu d'entraînement est constitué de caméras CCTV de
  Yogyakarta (640×640, avec beaucoup de motos).
- **Suivi** : sur la vidéo de démo, 6 IDs pour 4 voitures (2 changements d'ID à
  l'entrée du champ). Le comptage n'est pas affecté sur cette vidéo. En général :
  un véhicule dont l'ID change **exactement** sur la ligne de comptage peut ne
  pas être compté (le nouvel ID n'a pas d'antécédent) ; un même véhicule ne peut
  être compté deux fois que si son nouvel ID refranchit la ligne. Le sens est
  calculé image par image à partir du centre de la boîte et peut basculer quand
  la boîte tremble ; les comptages utilisent le sens au franchissement. La
  catégorie enregistrée dans une **alerte** est celle de YOLO à l'image de
  l'alerte : elle peut différer de celle du véhicule compté (démo : alerte de
  l'ID 7 en « truck », véhicule compté « car »).
- **Feux** : la détection HSV est **expérimentale** et n'a été testée que sur des
  données synthétiques. Aucune vidéo réelle avec un feu visible n'était
  disponible ; le feu de la démonstration est **simulé** (mode `schedule`).
- **Vitesse** : les vitesses ne sont **pas validées en km/h**. La calibration de
  la démo est approximative (largeur d'une voiture ≈ 1,76 m) et la précision
  réelle n'a pas été mesurée faute de référence ; les km/h sont donc affichés
  comme estimations (« est. », « * ») ou masqués selon la préférence.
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
- **`allowed_directions`** : le sens est mesuré au point au sol au
  franchissement (m2). Le repli sur le sens du suivi (centre de la boîte) ne sert
  que pour un déplacement surtout horizontal, où « up »/« down » ont peu de sens.
  Le comportement n'a été vérifié que sur des données synthétiques et sur la
  vidéo de démo (feu simulé), où les deux sens coïncident.
- **Vitesses indicatives** : avec la calibration de démonstration (non
  vérifiée), les dépassements sont enregistrés comme « Vitesse indicative ». Sur
  la vidéo de démo, l'ID 7 est signalé à 12,5 km/h pour une médiane de 9,8 km/h
  sur tout son suivi (limite 10 + marge 2). La stabilisation ne supprime pas
  cette indication : les estimations brutes restent au-dessus de 12 km/h
  pendant plusieurs mesures d'affilée (12,7 ; 13,3 ; 12,5 ; 11,7 ; 10,7 dans la
  fenêtre au déclenchement), ce n'est donc pas un pic isolé. L'exactitude de ces
  km/h n'est pas connue, ce qui justifie de ne pas la présenter comme une
  infraction. Pour n'avoir aucune alerte de vitesse non validée, mettre
  `speed.unverified_alerts` à `"off"`.
- **Stabilisation des vitesses** : la médiane glissante élimine un pic isolé,
  pas une erreur durable (calibration fausse, boîte décalée pendant plusieurs
  images). Elle retarde l'alerte de 2 mesures (fenêtre 5). Les statistiques par
  véhicule (table `vehicles` : vitesse max/médiane) restent calculées sur les
  estimations brutes.
- **Contresens** :
  - **jamais validé sur une vraie scène de contresens** : aucune vidéo réelle
    avec un véhicule à contresens n'était disponible. La règle a été vérifiée sur
    des trajectoires synthétiques, puis avec le vrai modèle sur la vidéo de démo
    (parking vu de dessus) avec des voies **définies pour le test** : aucune
    alerte sur la vidéo d'origine, une alerte pour chacun des 4 véhicules
    comptés sur la même vidéo **inversée dans le temps** (séquence contrôlée) ;
  - les zones de voie et le sens autorisé sont saisis à la main : une erreur de
    configuration produit de fausses alertes ;
  - déplacement mesuré en pixels (perspective non corrigée) : un véhicule
    lointain ou très lent peut rester sous `min_displacement_px` (faux négatif) ;
  - une marche arrière ou une manœuvre prolongée dans une voie est
    indiscernable d'un contresens ;
  - un changement d'ID ou une disparition remet la confirmation à zéro ; un
    même véhicule pourrait être signalé deux fois si son ID change **après**
    une alerte (une alerte par ID).
- **Congestion** : seuils non évalués sur une vidéo dense, faute de vidéo ; la
  zone (`congestion.zone`) est optionnelle et testée sur données synthétiques.
- **Assistant documentaire (RAG)** :
  - les embeddings par défaut sont lexicaux (TF-IDF) : une question formulée
    avec d'autres mots peut ne rien trouver, ou ramener un passage peu
    pertinent (mesuré le 23/12/2026 : sur 10 questions de démonstration, `bge-m3`
    place un passage pertinent en tête pour les 10, TF-IDF pour une partie
    seulement) ;
  - aucun document réglementaire ni pédagogique n'est livré ;
  - le mode LLM (Ollama) est optionnel. Seule la présence de citations valides
    est contrôlée, pas la fidélité de chaque phrase. Avec `qwen2.5:1.5b`
    (valeur par défaut), les réponses omettent souvent les citations et sont
    alors rejetées (seuls les passages s'affichent) ; `qwen3:14b` a produit des
    réponses citées correctes, en 50 à 85 s par question (RTX 4060) ;
  - pas d'OCR : un PDF scanné n'est pas indexé.
- **Explicabilité** :
  - les explications reprennent les données enregistrées ; elles ne valident
    pas les alertes ;
  - la carte d'occlusion est expérimentale et n'explique pas le raisonnement
    interne du réseau ;
  - les événements enregistrés avant m2 n'ont pas de source de direction
    (« non enregistré »).
- **Confidentialité** : les captures peuvent montrer des plaques. Elles restent
  en local dans `results/` (ignoré par Git) et peuvent être désactivées avec
  `output.save_captures: false`.

## 12. Données et licences

- Dataset : Roboflow Universe « Vehicle Detection v2 » (skripsi-1qzlz), CC BY 4.0.
- Vidéo de démonstration : Intel IoT DevKit sample-videos, CC BY 4.0.
- Vidéos de test supplémentaires : Wikimedia Commons (CC0, CC BY 3.0,
  CC BY-SA 3.0), auteurs et attributions dans `docs/VIDEOS_TEST.md`.
- Nouvelles vidéos : Wikimedia Commons (CC0, domaine public, CC BY 3.0, CC BY 4.0,
  CC BY-SA 4.0), auteurs et attributions dans `docs/NOUVELLES_VIDEOS.md`.
- Ultralytics YOLO : AGPL-3.0.
