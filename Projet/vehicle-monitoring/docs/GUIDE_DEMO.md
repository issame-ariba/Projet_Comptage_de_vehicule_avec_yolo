# Guide de démonstration

Déroulé conseillé pour présenter le prototype : environ 20 minutes, ou 12 en
sautant les parties marquées *(facultatif)*. Chaque étape indique ce qui est
**réellement validé** et ce qui reste **expérimental** ; le tableau final les
résume. Les chiffres ont été mesurés le 23/12/2026 sur la vidéo de démonstration
(voir `RAPPORT_CORRECTIONS.md`, section 11) ; ceux du contresens et des scènes
réelles supplémentaires (étape 10) le 24/12/2026 (section 12).

**Le plus simple** : lancer l'interface (`python -m src.main`), choisir la scène
dans la liste **« Scène »** (vidéo + configuration adaptée, affichées avant le
lancement), puis cliquer sur « Lancer l'analyse ». Les commandes ci-dessous
font la même chose en pré-sélectionnant la vidéo et la configuration.

> À dire en ouverture : toutes les alertes sont des **alertes potentielles à
> vérifier par un humain**. Le logiciel ne constate aucune infraction.

## 0. Préparation (avant la séance)

Installation : `README.md`, section 3. Puis, dans le dossier du projet :

```powershell
.venv\Scripts\activate
# vidéo de démonstration (CC BY 4.0, Intel) si elle n'est pas déjà présente
mkdir videos\input
curl.exe -L -o videos\input\car-detection.mp4 https://github.com/intel-iot-devkit/sample-videos/raw/master/car-detection.mp4
# séquence contrôlée pour le contresens (la même vidéo lue à l'envers)
python tools\inverser_video.py videos\input\car-detection.mp4 videos\input\car-detection_inverse.mp4
# index de l'assistant documentaire
python -m src.rag build
# vérification
python -m pytest -q -W error
```

Résultat attendu des tests : **367 réussis** (1 ignoré si la vidéo
`car-detection.mp4` est absente). Comptez environ 2 minutes ; le lancer avant la séance.

*(facultatif)* Assistant avec Ollama : démarrer Ollama et vérifier que
`ollama list` affiche `bge-m3` (et `qwen3:14b` pour les réponses rédigées) ;
voir l'étape 7.

La vidéo : parking vu de dessus, 768×432 px, 12,5 img/s, 30 s (377 images).
**Aucun feu de circulation n'y est visible, et le parking n'a pas de sens de
circulation réglementaire.**

## 1. Détection et comptage

```powershell
python -m src.main --video videos\input\car-detection.mp4 --config config.demo.json
```

Onglet **Tableau de bord**, puis **Lancer l'analyse**.

À montrer :
- les boîtes YOLO avec la catégorie et la confiance ;
- la ligne de comptage bleue et les compteurs par catégorie et par sens.

Résultat attendu : **4 voitures comptées, 2 vers le bas et 2 vers le haut**.

- **Validé.** Le modèle `best.pt` (YOLO11n, 4 classes : bus, car, motorbike,
  truck) a été affiné à partir de `yolo11n.pt` pré-entraîné.
  - Sur le split test de son jeu de données : P 0,912, R 0,847, mAP50 0,918,
    mAP50-95 0,712 (`tools/evaluate_model.py`, `RAPPORT_FINAL.md`).
  - Comptage vérifié à la main sur la vidéo de démonstration (4/4).
- **Limite.** Le comptage n'est validé que sur cette seule vidéo réelle :
  30 s, 4 voitures, ni carrefour ni trafic dense.

## 2. Suivi des identifiants

Onglet **Véhicules & vitesses** : chaque ligne est un ID ByteTrack, avec sa
catégorie, son sens et son statut de comptage.

Résultat attendu : **6 IDs pour 4 voitures**. Deux changements d'ID se
produisent à l'entrée du champ (IDs 4 et 8, non comptés), sans fausser le comptage.

L'onglet **Explicabilité** → **Expliquer le suivi** détaille la trajectoire
d'un ID image par image.

- **Validé** sur la vidéo de démonstration.
- **Limite.** Un ID qui change exactement sur la ligne peut faire manquer un
  comptage (README, section 11).

## 3. Estimation de vitesse

Pendant l'analyse, les km/h sont **masqués**. La vidéo affiche « vitesse
masquee : calibration non validee ». C'est voulu : la calibration de la démo est
**approximative**, déduite de la largeur d'une voiture (≈ 1,76 m) et jamais
vérifiée sur le terrain.

À expliquer :
- **Calcul.** La vitesse vient d'une homographie : quatre points de l'image et
  les dimensions réelles du rectangle au sol (code du membre 3, non modifié).
- **Stabilisation.** Elle est stabilisée par une médiane glissante sur
  5 mesures (`speed.smoothing_window`) : une mesure aberrante isolée ne peut
  pas déclencher d'alerte.
- **Valeurs conservées.** `tracks.csv` garde la vitesse brute **et** la vitesse
  lissée.

Statut :
- **Validé.** Le calcul et la stabilisation sont validés sur données
  synthétiques (tests).
- **Non validé.** La précision réelle en km/h n'a jamais été mesurée contre une
  référence (radar, GPS, distance chronométrée).
- **Pas de validation avec une calibration réelle.** Aucune scène avec des
  dimensions au sol mesurées n'était disponible. La procédure à suivre avec une
  vidéo adaptée est décrite dans le README, section 10 (Vitesse).

## 4. Alerte de vitesse indicative

Dans la liste **Alertes potentielles** apparaissent deux « Vitesse indicative »,
en orange : ID 7 à 16,96 s et ID 17 à 26,72 s.

- **Ce que c'est.** L'estimation dépasse la limite de démonstration, 10 km/h
  plus une marge de 2 km/h, sur 5 mesures consécutives. Comme la calibration
  n'est pas vérifiée, l'alerte est **indicative** : ce n'est **pas** un excès de
  vitesse. Aucun bandeau magenta, et les statistiques la comptent à part.
- **Ce n'est pas un pic isolé.** Pour l'ID 7, les 5 estimations brutes au
  déclenchement sont 12,7 / 13,3 / 12,5 / 11,7 / 10,7 km/h (colonne
  `details_json` de l'export).
- **Catégorie.** L'alerte de l'ID 7 indique « truck » alors que le véhicule est
  compté « car » : l'événement enregistre la classe YOLO de l'image de l'alerte,
  qui a fluctué à cet instant.

*(facultatif)* Alerte vérifiée : dans une **copie** de `config.demo.json`,
mettre `"calibration_status": "verified"`. Les mêmes véhicules produisent alors
des « Excès de vitesse (potentiel) », avec un bandeau magenta. À présenter
uniquement comme une démonstration du mécanisme : les km/h restent approximatifs.
Ne pas déclarer `verified` une calibration qui ne l'est pas.

## 5. Contresens (séquence contrôlée)

```powershell
python -m src.main --video videos\input\car-detection_inverse.mp4 --config config.demo_contresens.json
```

`config.demo_contresens.json` reprend les réglages de démonstration et ajoute
deux **voies de test** : à gauche (x < 300) le sens autorisé est vers le bas, à
droite vers le haut. Elles sont définies d'après les trajectoires observées dans
la vidéo d'origine. Avec la vidéo d'origine, aucune alerte de contresens n'est
produite. Lue à l'envers, la vidéo fait circuler chaque véhicule à rebours.

Résultat attendu : **4 alertes « Contresens (potentiel) »**, avec un bandeau
rouge « Véhicule à contresens » :

| ID | Instant | Voie | Sens observé | Sens autorisé |
|---|---|---|---|---|
| 1 | 3,84 s | gauche | vers le haut | vers le bas |
| 2 | 12,08 s | droite | vers le bas | vers le haut |
| 6 | 13,92 s | gauche | vers le haut | vers le bas |
| 13 | 22,64 s | droite | vers le bas | vers le haut |

(Mesuré le 24/12/2026 avec le vrai modèle : chaque alerte arrive une image plus
tard qu'avant, car la configuration exige maintenant 6 observations au lieu de 5.)

Les flèches cyan sur la vidéo montrent le sens autorisé de chaque voie. La
capture de l'alerte ajoute une flèche rouge pour le déplacement observé.

À expliquer :
- **Configuration.** Le sens autorisé est défini voie par voie dans la
  configuration. « Vers le haut » n'est donc pas un contresens en soi.
- **Confirmation.** Une alerte exige un déplacement du point au sol d'au moins
  20 px, mesuré sur 5 observations, et ce sur **6** observations consécutives à
  contre-sens. Un tremblement de boîte ou un changement de file ne suffit pas, et
  un saut isolé de la boîte (qui fausse exactement 5 comparaisons) non plus.
- **Une alerte par ID**, et une seule alerte quand un même véhicule est détecté
  deux fois (deux boîtes presque identiques, `duplicate_iou`).

Statut :
- **Validé.** La logique est validée sur trajectoires synthétiques (bruit, ID
  qui change, disparition, plusieurs voies) et sur cette séquence contrôlée.
- **Non validé.** Elle n'a **jamais** été validée sur une vraie scène de
  contresens : la séquence est une vidéo inversée, et les voies sont fictives.
- **Limite.** Une marche arrière prolongée ressemblerait à un contresens.

## 6. Feu rouge (simulé)

Avec `config.demo.json` : alerte « Feu rouge (potentiel) » pour l'ID 17 à
26,40 s. Le feu affiché vient d'un **cycle simulé** (mode `schedule` : vert 6 s,
orange 2 s, rouge 7 s), indiqué « simulé » à l'écran.

- **Validé.** La règle de franchissement (point au sol qui traverse la ligne
  d'arrêt pendant le rouge, confirmé sur 3 images) est validée sur données
  synthétiques, et sur la vidéo réelle **avec un feu simulé**.
- **Expérimental.** La détection de la couleur d'un vrai feu (HSV) n'a été
  testée que sur données synthétiques. Aucune vidéo avec un feu visible n'était
  disponible.

*(facultatif)* Mode manuel : copier `config.demo.json` avec
`"traffic_light": {"mode": "manual"}`. Les boutons ROUGE/ORANGE/VERT
apparaissent pendant l'analyse.

## 7. Assistant documentaire (RAG)

Onglet **Assistant RAG**. L'assistant interroge la documentation technique du
projet (README, `docs/RAG.md`, `docs/EXPLICABILITE.md`) et **cite ses
sources**. Il fonctionne en local, sans clé API.

| Mode | Réglage (`rag`) | Comportement mesuré |
|---|---|---|
| Par défaut, sans Ollama | `tfidf` + `none` | passages cités, aucune réponse rédigée ; recherche **lexicale** : préférer des questions avec les mots du domaine |
| Embeddings Ollama | `"embedding_backend": "ollama"` (`bge-m3`) | sur 10 questions de démonstration, un passage pertinent en tête à chaque fois |
| Réponse rédigée | `"llm_backend": "ollama"`, `"llm_model": "qwen3:14b"` | réponse citée correcte sur la question testée ; **50 à 85 s** par question (RTX 4060) |

Questions conseillées :
- « Pourquoi une vitesse est-elle indicative ? » : fonctionne aussi en TF-IDF.
- « Comment le contresens est-il détecté ? »
- « Quelles sont les limites du système ? » : préférer `bge-m3`.
- « Quelle est l'amende pour un excès de vitesse ? » : l'assistant répond qu'il
  n'a **pas d'information**, avec l'avertissement « Aucun document
  réglementaire indexé ». Aucun montant n'est inventé.
- Après une analyse : « Pourquoi le véhicule ID 17 a-t-il reçu une alerte ? ».
  Les **faits** viennent de la base SQLite, les **règles** des documents.

Limites :
- **Aucun document réglementaire n'est fourni.** L'assistant explique le
  système, pas le Code de la route.
- **Le modèle par défaut est peu fiable.** Avec `qwen2.5:1.5b` (valeur par
  défaut de `llm_model`), les réponses oublient souvent les citations. Elles
  sont alors **rejetées** et seuls les passages s'affichent : c'est la garde
  prévue, pas une panne.
- **La garde ne vérifie que les citations.** Seule leur présence et leur
  validité sont contrôlées, pas l'exactitude de chaque phrase.

## 8. Explicabilité des événements

Onglet **Historique** : sélectionner une analyse, puis un événement, puis
**Expliquer cet événement**. L'explication sépare :
- les informations **observées** : boîte YOLO, ID, image ;
- les valeurs **calculées** : vitesse, déplacement, angle ;
- les **paramètres** de configuration ;
- les **hypothèses** : par exemple, que le sens autorisé configuré corresponde
  à la réalité.

Elle se termine par la règle appliquée, une conclusion « potentielle » et les
limites. L'image explicative trace la boîte et la trajectoire du point au sol ;
pour un contresens, elle ajoute la flèche observée et la flèche du sens autorisé.

Vérifié le 23/12/2026 pour les quatre types :
- vitesse indicative ;
- excès vérifié (statut forcé, voir l'étape 4) ;
- feu rouge ;
- contresens.

*(facultatif)* La **carte d'occlusion** est **expérimentale** : elle montre les
zones de l'image dont le masquage fait baisser la confiance. Elle n'explique pas
le raisonnement interne du réseau.

## 9. Historique et export

Onglet **Historique** :
- **Analyses.** Les analyses précédentes restent après la fermeture de
  l'application : base SQLite `results/traffic_history.db`.
- **Filtres.** Par type (dont « Contresens »), catégorie et statut de revue.
- **Capture et revue.** Capture associée à chaque événement ; boutons « Marquer
  confirmé / rejeté / à vérifier ».
- **Exports.** **Exporter événements CSV** et **Exporter véhicules CSV**.
  L'export des événements contient `details_json`, avec les détails de la
  décision.

Onglet **Statistiques** :
- période (par exemple 10 s), puis **Afficher** pour les graphiques ;
- **Exporter statistiques CSV** ;
- les alertes sont comptées dans des **rubriques séparées** : excès vérifiés,
  vitesses indicatives, contresens, feu rouge.

Des exemples réels d'export se trouvent dans `docs/exemples_csv/`.

## 10. Scènes réelles supplémentaires (vidéos Wikimedia Commons)

Sources, licences, attributions et téléchargement : `docs/VIDEOS_TEST.md`. Dans
l'interface, chaque scène est dans la liste « Scène ». En ligne de commande :

```powershell
python -m src.main --video videos\input\autoroute_a40_dortmund.webm --config configs\autoroute_a40.json
python -m src.main --video videos\input\autoroute_a40_dortmund_inverse.mp4 --config configs\autoroute_a40.json
python -m src.main --video videos\input\feu_gau_bischofsheim.webm --config configs\feu_gau_bischofsheim.json
python -m src.main --video videos\input\feu_shanghai.webm --config configs\feu_shanghai.json
python -m src.main --video videos\input\rue_munich_sendling.webm --config configs\rue_munich_sendling.json
python -m src.main --video videos\input\trafic_dense_cuttack.webm --config configs\trafic_dense_cuttack.json
python -m src.main --video videos\input\car-detection.mp4 --config configs\parking_vitesses.json
```

Résultats mesurés le 24/12/2026 (vrai modèle `best.pt`, GPU RTX 4060) :

**A40 — vitesse individuelle et alerte indicative.** Chaque véhicule suivi
affiche `#ID catégorie`, puis sa vitesse estimée suivie de `*` (calibration non
vérifiée) et son statut : « vitesse normale », « vitesse indicative » ou
« vitesse n/d » (moins de 3 estimations, ou véhicule hors de la zone calibrée).
Le bandeau du haut affiche `Limite DEMO:100km/h(+10)`. Résultat : 25 véhicules
comptés (17 vers le bas, 8 vers le haut), **1 alerte indicative : ID 42 à
8,93 s**. Bandeau orange « Dépassement potentiel INDICATIF » dans l'interface ;
la capture affiche « Limite DEMO 100 km/h + marge 10 = seuil 110 km/h ».

À expliquer sur l'ID 42 :
- la règle compare la vitesse **stabilisée** (médiane des 5 dernières
  estimations) au seuil 100 + 10 = 110 km/h, et exige 5 mesures consécutives
  au-dessus ;
- la vitesse enregistrée, **113,9 km/h**, est la médiane de ces 5 mesures
  (règle du membre 3) ; la vitesse stabilisée de la seule image de l'alerte vaut
  **111,9 km/h** (`tracks.csv`) : les deux sont au-dessus du seuil, l'onglet
  Explicabilité affiche les deux ;
- 100 km/h est une **limite de démonstration** (le panneau n'est pas lisible) et
  la calibration n'est **pas validée** : c'est une indication, pas un excès.

Comptage : 25 contre environ 26 à 28 au comptage manuel. Des véhicules
lointains ou masqués ne sont pas détectés, tandis que quelques camions sont
détectés deux fois (« car » et « truck ») et comptés deux fois : les deux écarts
se compensent en partie.

**A40 inversée (séquence CONTRÔLÉE) — contresens.** 21 alertes de contresens,
24 véhicules comptés. Sur la vidéo d'origine : 0 alerte de contresens.

**Gau-Bischofsheim — feu réel.** L'état du feu est lu en HSV : inconnu jusqu'à
8,60 s (le vert n'est pas visible), **jaune** à 8,60 s, **rouge** à 11,57 s. Les
trois véhicules franchissent la ligne d'arrêt à 3,20 s, 4,93 s et 7,60 s, avant
le jaune : **aucune infraction au rouge n'est observée**. Distinguer : lecture de
la couleur (validée sur vraie vidéo) ≠ franchissement au rouge (non observé).

**Shanghai — feu réel.** **Rouge** de 0,16 s à 2,28 s, puis **inconnu** (la
caméra bouge, le feu sort de la zone surveillée : l'état inconnu est le
comportement prudent attendu), puis **vert** à partir de 8,84 s.

**Munich.** 4 véhicules comptés, 14 IDs. Caméra tenue à la main : comptage
indicatif seulement.

**Cuttack — cas d'échec à montrer comme tel.** Le modèle ne détecte que 1 à 4
véhicules sur une trentaine visibles : 0 compté, congestion toujours
« fluide ». La congestion n'est **pas** validée sur une vraie scène dense.

## Synthèse : validé / expérimental

| Fonction | Statut | Sur quoi |
|---|---|---|
| Détection YOLO (4 classes) | **validé** | split test du jeu de données (mAP50 0,918) ; vidéo de démo |
| Suivi des IDs, comptage par catégorie et par sens | **validé** | 1 vidéo réelle (4/4) ; tests |
| Historique SQLite, captures, exports CSV, interface | **validé** | tests ; sessions réelles, avec fermeture et redémarrage |
| Explications des événements | **validé** | tests ; événements réels des 4 types |
| Calcul de vitesse, stabilisation | logique **validée** | données synthétiques |
| Vitesse en km/h | **non validée** | calibration approximative ; aucune mesure de référence |
| Alerte « vitesse indicative » | **fonctionne** | vidéo de démo ; ce n'est pas un excès de vitesse |
| Excès de vitesse vérifié | mécanisme **démontré** | calibration déclarée vérifiée artificiellement |
| Contresens | logique **validée** | données synthétiques et 2 séquences contrôlées (parking et A40 inversés) ; **jamais sur une vraie scène de contresens** |
| Feu rouge | règle **validée** | données synthétiques ; vidéo réelle avec feu **simulé** |
| Couleur du feu (HSV) | lecture **démontrée** sur 2 vraies vidéos | Gau (jaune, rouge), Shanghai (rouge, vert) ; plages HSV réglées par scène |
| Franchissement au rouge sur vraie vidéo | **non observé** | aucune vidéo réelle avec un véhicule passant au rouge |
| Vitesse individuelle affichée | **fonctionne** | A40, parking ; km/h non validés (`*`) |
| Congestion | logique testée | essai sur vraie vidéo dense (Cuttack) en **échec** : détecteur insuffisant |
| RAG | **fonctionne** | documentation technique ; aucun texte réglementaire ; TF-IDF limité |
| Carte d'occlusion | **expérimental** | — |
