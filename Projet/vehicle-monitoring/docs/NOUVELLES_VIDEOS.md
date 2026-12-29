# Nouvelles vidéos réelles de test (24/12/2026)

Huit vidéos réelles de circulation, **différentes** de celles de
`docs/VIDEOS_TEST.md`, pour tester l'application sur des scènes variées. Elles
sont stockées dans `videos/input/nouvelles/` (dossier **ignoré par Git**,
comme toutes les vidéos) et sélectionnables dans la page **Supervision vidéo**
(liste « Scène », titres « Nouvelle - … »), chacune avec sa configuration
`configs/nouv_*.json`.

## 1. Recherche et choix des sources

| Source | Résultat |
|---|---|
| **Wikimedia Commons** (API publique, sans compte) | retenue : licences libres affichées sur chaque page de fichier (CC0, domaine public, CC BY, CC BY-SA) |
| Pexels, Pixabay | non utilisées : les pages de recherche renvoient **HTTP 403** aux clients automatiques et l'API demande une clé (inscription) ; aucune restriction contournée |
| Zenodo | API accessible, mais les résultats sont des articles ou des jeux de données volumineux, pas des vidéos individuelles adaptées |

Environ 30 vidéos candidates ont été examinées sur des images
d'aperçu. Ont été **écartées** : vues de nuit (« Avtocesta »), caméras embarquées
(« Überholen und Rotsünde », « Road traffic – cobblestone road »), animations
(« Lane filtering in Queensland »), vues au ras du sol (« Jalan Teknika
Selatan »), clips trop courts (< 15 s) ou trop petits (< 640 px), et
« Ayalon Freeway » (téléchargée puis écartée : **caméra en panoramique continu**,
~113 px/s, incompatible avec des lignes et zones fixes). La vidéo d'origine
reste dans `videos/input/nouvelles/originaux/`, elle n'a pas de configuration.

Aucun doublon avec les vidéos existantes : sources et lieux différents
(empreintes MD5 distinctes).

## 2. Vidéos retenues

Toutes viennent de Wikimedia Commons. **Attribution** : auteur et licence
ci-dessous, à reprendre si une capture est diffusée ; les licences CC BY-SA
imposent de partager une œuvre dérivée sous la même licence.

| Fichier (`videos/input/nouvelles/`) | Catégorie | Page source | Auteur | Licence |
|---|---|---|---|---|
| `autoroute_e18_ramsum.mp4` | Autoroute | <https://commons.wikimedia.org/wiki/File:E18_nord_for_Ramsum,_Vestfold.webm> | téléversé par PeterFisk (auteur indiqué sur la page) | CC BY-SA 4.0 |
| `autoroute_e63_tampere.mp4` | Autoroute | <https://commons.wikimedia.org/wiki/File:European_route_E63_(Pyh%C3%A4j%C3%A4rventie),_Tampere,_Finland.webm> | Mikael Maffei | CC BY 3.0 |
| `intersection_montreal_pie_ix.mp4` | Intersection urbaine | <https://commons.wikimedia.org/wiki/File:Intersection_Pie-IX-Sherbrooke.webm> | Thomas1313 | CC BY-SA 4.0 |
| `intersection_tioumen.mp4` | Intersection urbaine | <https://commons.wikimedia.org/wiki/File:Kruci%C4%9Do_de_stratoj_Respubliko_kaj_La_8-a_de_Marto_(Tjumeno).webm> | RG72 | CC BY-SA 4.0 |
| `feux_gaithersburg_md355.mp4` | Feux de circulation | <https://commons.wikimedia.org/wiki/File:MD-355_and_MD-124_Gaithersburg_MD_2022-07-30_11-07-03_1.webm> | G. Edward Johnson | CC BY 4.0 |
| `rond_point_la_crosse.mp4` | Rond-point | <https://commons.wikimedia.org/wiki/File:Roundabout_14_61.webm> | Wikideas1 | CC0 |
| `trafic_dense_e18_lysaker.mp4` | Trafic dense | <https://commons.wikimedia.org/wiki/File:E18-Lysaker_(02).ogv> | Kjetil_r | domaine public |
| `multi_categories_san_francisco.mp4` | Multi-catégories | <https://commons.wikimedia.org/wiki/File:Street_traffic.webm> | chaîne YouTube « Editor » (<https://www.youtube.com/user/Editor>, vidéo d'origine `_7sCYyxw4Ic`) | CC BY 3.0 |

Fichiers téléchargés (originaux, conservés dans `originaux/`) : le fichier
original de chaque page, sauf Gaithersburg (original en 7680×4320, 380 Mo) pour
lequel la version **1080p VP9** générée par Commons a été prise.

## 3. Caractéristiques (mesurées avec OpenCV sur les MP4)

Toutes les images ont été lues jusqu'à la fin avec OpenCV (aucune erreur).

| Fichier | Résolution | img/s | Images | Durée | Caméra |
|---|---|---|---|---|---|
| `autoroute_e18_ramsum.mp4` | 1920×1080 | 30 | 1453 | 48,4 s | fixe (pont) |
| `autoroute_e63_tampere.mp4` | 1920×1080 | 25 | 550 | 22,0 s | fixe (extrait, voir § 4) |
| `intersection_montreal_pie_ix.mp4` | 1920×1080 | 29,97 | 1816 | 60,6 s | à main levée, recadrage vers 9 s |
| `intersection_tioumen.mp4` | 1920×1080 | 30 | 913 | 30,4 s | à main levée (léger tremblement) |
| `feux_gaithersburg_md355.mp4` | 1920×1080 | 29,97 | 1974 | 65,9 s | fixe (trépied) |
| `rond_point_la_crosse.mp4` | 1920×1080 | 23,976 | 872 | 36,4 s | drone, quasi immobile |
| `trafic_dense_e18_lysaker.mp4` | 1280×720 | 30 | 912 | 30,4 s | fixe (bâtiment) |
| `multi_categories_san_francisco.mp4` | 1920×1080 | 30 | 1050 | 35,0 s | fixe |

## 4. Conversion en MP4 (et pourquoi)

Commons ne propose du MP4 qu'en 360p, trop petit pour la détection. Les
originaux (WebM VP8/VP9, Ogg Theora) ont été convertis localement avec
**ffmpeg** (`h264_nvenc`, qualité constante `-cq 19`, son supprimé) :

```
ffmpeg -i originaux/<fichier> -an -vf "setpts=N/(<img/s>)/TB" -r <img/s> -fps_mode cfr ^
       -c:v h264_nvenc -preset p5 -rc vbr -cq 19 -b:v 0 -pix_fmt yuv420p -movflags +faststart <fichier>.mp4
```

La conversion corrige aussi un **défaut réel** de deux fichiers :
`Intersection Pie-IX-Sherbrooke.webm` et `Street traffic.webm` déclarent une
fréquence de **30000 et 1000 img/s** (horodatage du conteneur). OpenCV
calculait donc une durée de 0,06 s et 1,05 s ; les temps des événements et les
vitesses auraient été faux. La fréquence réelle (1816 images / 60,6 s =
29,97 img/s ; 1050 / 35,0 s = 30 img/s) est rétablie par la reconstruction des
horodatages (`setpts`).

**Tampere** : la vidéo d'origine (122,7 s) est un **montage** de plusieurs plans
(échangeur, vues latérales, caméra derrière un mur antibruit où passent des
camions à bout portant). Seul le premier plan fixe est utilisable avec une
ligne et des zones fixes : extrait **2,0 s → 24,0 s** (`-ss 2 -to 24`), après le
fondu d'ouverture et avant le fondu enchaîné vers le plan suivant.

Les conversions sont des œuvres dérivées : changement de format, de fréquence
d'horodatage et, pour Tampere, découpe. Elles sont autorisées par ces licences, à
condition de citer l'auteur et la licence (§ 2).

Pour refaire le téléchargement (agent utilisateur générique, sans donnée
personnelle) :

```
curl.exe -L -A "vehicle-monitoring-student-project/1.0" -o videos\input\nouvelles\originaux\<nom> "<URL du fichier>"
```

URL des fichiers : lien « Original file » de chaque page source, ou pour
Gaithersburg :
`https://upload.wikimedia.org/wikipedia/commons/transcoded/9/9b/MD-355_and_MD-124_Gaithersburg_MD_2022-07-30_11-07-03_1.webm/MD-355_and_MD-124_Gaithersburg_MD_2022-07-30_11-07-03_1.webm.1080p.vp9.webm`.

## 5. Configurations (une par vidéo, `configs/nouv_*.json`)

Chaque vidéo a sa propre configuration ; aucune ne reprend la calibration de
l'A40 ou du parking (vérifié par `tests/test_nouvelles_videos.py`). Toutes les
coordonnées sont dans l'image de la vidéo (1920×1080, ou 1280×720 pour Lysaker).

| Configuration | Ligne de comptage | Calibration | Feu | Remarques |
|---|---|---|---|---|
| `nouv_autoroute_e18_ramsum` | y = 700 | **approximative, non vérifiée** : trapèze 7,0 m × 44,5 m sur la chaussée de gauche | non | limite **de démonstration** 110 km/h (+10) ; km/h affichés « ~ … est. » |
| `nouv_autoroute_e63_tampere` | y = 850 | aucune | non | panneaux 60 km/h visibles, mais aucune référence métrique fiable |
| `nouv_feux_gaithersburg_md355` | y = 640 | aucune | **HSV réel**, ROI `[1762,392,1779,427]` | `stop_line` nulle : **aucune alerte feu rouge possible** |
| `nouv_intersection_montreal_pie_ix` | y = 620 | aucune | non | caméra à main levée |
| `nouv_intersection_tioumen` | y = 700 | aucune | non | caméra à main levée |
| `nouv_rond_point_la_crosse` | y = 900 | aucune | non | vue de drone |
| `nouv_trafic_dense_e18_lysaker` | y = 450 | aucune | non | seuils de congestion 8 / 16 véhicules |
| `nouv_multi_categories_san_francisco` | y = 750 | aucune | non | rue très chargée, plan rapproché |

**Calibration de l'E18 (Ramsum).** Il n'existe pas de mesure de terrain. Elle
repose sur des hypothèses écrites dans le champ `_commentaire` : 2 voies de
3,5 m et une période des tirets de 3 + 9 = 12 m (norme norvégienne pour une
route à 110 km/h). La perspective a été ajustée sur 5 tirets (point de fuite
y ≈ 133,5, résidus ≈ 3 %). Les vitesses sont donc des **estimations** :
`calibration_verified` vaut false, elles sont affichées « ~ … est. » et les
alertes restent « indicatives ».

Sans calibration, l'interface l'indique (« Calibration : absente (pas de km/h ;
calibrer dans Paramètres) ») et aucun km/h n'est affiché ni inventé.

## 6. Intégration dans l'interface (page Supervision vidéo)

Les 8 scènes figurent dans la liste « Scène » sous le titre « Nouvelle - … ».
Elles sont lues dans `configs/scenes.json`, sans modification du code. Avant le
lancement, la page affiche :

- la **fiche** de la sélection, lue réellement par OpenCV : catégorie,
  résolution, img/s, durée, nombre d'images et **indicateur de calibration**
  (absente / approximative non vérifiée / vérifiée) ;
- l'**aperçu** de la première image, avec la ligne de comptage, la zone de
  mesure de vitesse (tirets) et la zone de congestion de la configuration
  **choisie**. L'aperçu est redessiné quand la configuration change ;
- un aperçu vide de tout chiffre d'une autre analyse.

**Défaut réel corrigé pendant ces essais.** Après une analyse arrêtée (E18),
le choix d'une autre scène (rond-point) affichait son aperçu à côté des KPI,
de la progression et du tableau de l'analyse précédente : « 12 véhicules
comptés » sous une vue du rond-point.

- *Correction* : `_clear_live_panel()` est appelé au lancement et à chaque
  aperçu.
- *Test* : `test_gui_apercu_sans_chiffres_d_une_autre_analyse`.

**Vitesse « dernière mesure ».** Sur l'E18, le détecteur ne voit souvent les
véhicules lointains qu'une fois arrivés en bas de l'image, hors de la zone de
mesure. Leur km/h disparaissait alors aussitôt.

- *Comportement actuel* : un véhicule **mesuré** dans la zone garde sa
  dernière valeur lissée, marquée « (derniere mesure) ».
- *Ce qui ne change pas* :
  - un véhicule jamais mesuré reste « hors zone de mesure » ;
  - une perte de mesure dans la zone réinitialise la valeur ;
  - les alertes et les enregistrements (tracks.csv, base de données) restent
    identiques.
- *Effet sur l'E18* : 192 images en « mesure » plus 192 en « dernière mesure »,
  contre 192 auparavant. Le comptage ne change pas (35).

Captures de la page, chemins locaux masqués : `docs/captures/nouvelles/`.

| Capture | Contenu |
|---|---|
| `n01_apercu_e18_ramsum.jpg` | fiche, indicateur de calibration, aperçu avec zone de vitesse et ligne |
| `n02_e18_ramsum_vitesses.jpg`, `n03_e18_ramsum_vehicules.jpg` | analyse en direct, états de vitesse, tableau « Véhicules et vitesses » |
| `n04_apercu_rond_point.jpg` | aperçu d'une autre scène après une analyse : panneau remis à zéro |
| `n05_san_francisco_categories.jpg` | catégories (bus, truck, car) et onglet « Catégories » |
| `n06_gaithersburg_feu.jpg` | feu lu en HSV sur la vidéo : ROUGE |
| `n07_lysaker_dense.jpg`, `n08_tioumen.jpg` | trafic dense, carrefour |

## 7. Résultats réels avec `best.pt`

Commande : `python tools\tester_nouvelles_videos.py`. Elle passe par la même
`AnalysisSession` que l'interface. Les sorties vont dans
`results/tests_nouvelles_videos/` : `resume_global.json`, une image annotée par
tiers de vidéo, `tracks.csv` et une vidéo annotée.

Méthode des références :
- les comptages de référence ont été faits **à la main** sur un « balayage de
  ligne » (la rangée de pixels de la ligne empilée dans le temps) ;
- le rejeu de `tracks.csv` dans le vrai `VehicleTrackerCounter` reproduit
  exactement les comptages de l'application.

Le débit est mesuré pendant que d'autres scripts tournaient : c'est un ordre de
grandeur.

| Scène | Comptés (app) | Référence manuelle | IDs (< 1 s) | Changements de classe | Constats |
|---|---|---|---|---|---|
| E18 Ramsum | 35 (23 ↓, 12 ↑) ; car 32, bus 2, truck 1 | 36 (24 + 12) ; ≈ 4 poids lourds | 54 (29) | 17 | km/h estimés pour 20 véhicules (70 à 118, médiane 82) ; aucune alerte ; véhicules lointains non détectés dans la zone |
| E63 Tampere | 8 (4 ↓, 4 ↑) | ≈ 12 à 13 | 33 (16) | 3 | véhicules éloignés manqués |
| Gaithersburg (feux) | 12 (↓) | ≈ 20 (pelotons) | 30 (9) | 1 | feu HSV : rouge 1923 images, vert 47 (à partir de 64,1 s), conforme à la vidéo ; aucun événement (pas de ligne d'arrêt) |
| Montréal Pie-IX | 7 | ≈ 9 à 10 (caméra mobile) | 79 (39) | 16 | boîte « car » sur un arbre, doubles boîtes car/truck, bus manqué, **cyclistes « motorbike »** (§ 8) |
| Tioumen | 15 | ≈ 13 à 16 | 54 (28) | 18 | 13 IDs « motorbike » : une poubelle (7 IDs), un cycliste (5 IDs), un arrière de voiture |
| La Crosse (rond-point) | **0** | ≈ 9 passages | 4 (0) | 0 | **échec du détecteur** : vue de drone, véhicules trop petits ; une seule fausse boîte « car » (conf 0,30 à 0,36) sur une maison |
| Lysaker (dense) | 46 (24 ↓, 22 ↑) ; car 45, motorbike 1 | ≈ 48 | 128 (56) | 20 | la moto comptée est une vraie moto ; 2 bus articulés rouges non détectés ; 3 doubles comptages possibles |
| San Francisco (multi-catégories) | 7 ; car 5, truck 1, bus 1 | ≈ 12 (incertain) | 125 (78) | 54 | bus souvent « truck » ; suivi très fragmenté (durée médiane 0,47 s) ; **vélo « motorbike »** (§ 8) |

Aucune infraction n'est affirmée sur ces vidéos :
- aucun événement n'a été produit, à part ceux des anciennes scènes ci-dessous ;
- le feu rouge n'est validé que comme **lecture d'état** (Gaithersburg), pas
  comme détection d'infraction ;
- le contresens n'a été validé sur aucune de ces scènes réelles.

**Non-régression des anciennes scènes** (même outil, mêmes poids) :

| Scène | Comptés | Événements | Référence (RAPPORT § 13) |
|---|---|---|---|
| Parking (`config.demo.json`) | 4 | 2 vitesses indicatives, 1 feu rouge (simulé) | identique |
| Autoroute A40 | 25 (17 ↓, 8 ↑), 77 IDs | 1 vitesse indicative | identique |
| Cuttack | 0, 120 IDs | aucun | identique (échec du détecteur déjà documenté) |
| Rue Munich | 4 | aucun | — |

## 8. Vélo affiché comme moto : diagnostic

**Problème signalé.** Une bicyclette est détectée comme une moto. Le problème a
été reproduit sur trois vidéos :

| Vidéo | Images | IDs | Classe affichée | Confiance |
|---|---|---|---|---|
| `multi_categories_san_francisco.mp4` | 739 à 747 | 354 | « motorbike » | jusqu'à 0,68 |
| `intersection_montreal_pie_ix.mp4` | 86 à 1232 | 6 cyclistes : 8, 10, 20, 53, 67, 304 | « motorbike » | 0,16 à 0,73 |
| `intersection_tioumen.mp4` | 267 à 460 | un cycliste fragmenté : 47, 51, 54, 81, 109 | « motorbike » | — |

Voir `docs/captures/diagnostic_velo_moto/`.

**Où apparaît l'erreur ?**

1. *Classes déclarées.* `best.pt` et `dataset/data.yaml` déclarent 4 classes :
   `{0: bus, 1: car, 2: motorbike, 3: truck}`. **Aucune classe vélo.** Le
   dataset (CCTV de Yogyakarta, Roboflow, CC BY 4.0) compte 3737 annotations
   « motorbike » et aucune de vélo.
2. *Correspondance dans le code.* `src/detection.py` lit directement
   `model.names[int(box.cls)]`. Le suivi (`tracking_count.py`) recopie la
   classe de chaque image, et l'étiquette affichée est `#ID <classe>`. Il n'y a
   aucune table de correspondance ni aucun renommage.
3. *Prédiction brute contre classe affichée.* Les mêmes images ont été passées
   à `best.pt` **sans suivi**. La classe et la confiance brutes sont
   identiques à celles de `tracks.csv` sur 102 des 103 images examinées pour
   SF, Montréal et Tioumen (SF image 743 : brut « motorbike » 0,681, affiché
   « motorbike » 0,681). Le 103ᵉ cas n'a pas de boîte brute recouvrante.
4. *Scores du réseau avant NMS.* Sur l'ancre qui recouvre le cycliste, seul
   « motorbike » a un score (0,08 à 0,64). bus, car et truck restent
   ≤ 0,009.

**Cause exacte.** C'est le **modèle** : il ne connaît pas la classe vélo, et un
deux-roues reçoit le score « motorbike ». Ni la correspondance, ni le suivi, ni
l'affichage ne sont en cause. Rien n'a donc été « corrigé » dans le code : un
renommage global « motorbike → vélo » serait faux pour toutes les vraies motos.

**Vérifications séparées.**

- *Contrôle indépendant.* Un modèle pré-entraîné sur COCO (`yolo11n.pt`,
  Ultralytics, AGPL-3.0, gardé hors du projet) a été appliqué aux recadrages.
  Il distingue `bicycle` et `motorcycle` :
  - Montréal : 6 IDs sur 8 sont jugés « bicycle » ;
  - SF : l'ID 354 est jugé « bicycle » ;
  - Tioumen : 4 IDs « bicycle » ;
  - **Cuttack (vraies motos)** : 23 IDs « motorcycle » et aucun « bicycle ».

  Ce contrôle n'est pas une vérité terrain : chaque planche a été vérifiée à
  l'œil.
- *Vraies motos.* Elles sont bien « motorbike » :
  - Cuttack, IDs 1, 20, 25, 28 et 30 ;
  - Lysaker, ID 23 (41 images, comptée, vraie moto).

  Mais « motorbike » sert aussi de classe fourre-tout : à Cuttack, 32 des 58
  IDs « motorbike » sont des piétons ; à Tioumen, une poubelle ; à Lysaker, des
  morceaux de voitures.
- *Changements de classe pour un même ID.* Le suivi ne lisse pas la classe, et
  le comptage retient celle de l'image du franchissement (module du membre 2).
  Les cas mesurés où la classe comptée diffère de la classe majoritaire de
  l'ID :
  - E18 : 2 (bus au lieu de car) ;
  - SF : 1 (truck au lieu de bus) ;
  - aucun sur les autres scènes.
- *Statistiques de comptage.* **Aucun vélo n'a été compté** dans ces vidéos :
  les cyclistes ne franchissent pas la ligne, ou leur ID est trop court. La
  seule « motorbike » comptée (Lysaker 23) est une vraie moto.

**Solution proposée** (fondée sur des données annotées ; non réalisée, car elle
demande votre accord et celui des autres membres) :

1. Ajouter une classe `bicycle` au dataset, avec des **vélos annotés** :
   - recadrages des vidéos du projet (Montréal, SF, Tioumen) annotés à la
     main ;
   - des images sous licence ouverte contenant des vélos annotés (par exemple
     les classes `bicycle` / `motorcycle` de COCO : annotations CC BY 4.0,
     images sous les licences Flickr de chaque photo, à vérifier).

   Il faut aussi des exemples négatifs : piétons, poubelles.
2. Réentraîner, puis évaluer sur un jeu de test **séparé**, avec une matrice de
   confusion vélo / moto. Remplacer `best.pt` seulement si la précision sur
   les motos ne baisse pas.
3. En attendant, sans réentraînement, un contrôle en deux étapes est possible :
   un modèle COCO vérifie les boîtes « motorbike » et ajoute la mention
   « vélo probable ». Cette solution touche la chaîne de détection
   (membres 1 et 2) et ajoute un second modèle : à décider ensemble.

Outil de reproduction :

```
python tools\diagnostic_velo_moto.py nouv_multi_categories_san_francisco nouv_intersection_montreal_pie_ix --coco <chemin>\yolo11n.pt
```

Sorties : `results/diagnostic_velo_moto/<scène>/{planche.jpg, rapport.json}`.

**Limite de la mesure.** Pour Cuttack (`.webm`), le positionnement direct
d'OpenCV sur une image est décalé d'une image : les classes concordent, mais
les confiances sont décalées d'une image.

Tests ajoutés (`tests/test_classes_modele.py`) :
- classes du dataset et de `best.pt` ;
- noms transmis sans correspondance par `detection.py` ;
- classe de chaque image conservée par le suivi, et classe comptée au
  franchissement ;
- étiquette affichée = classe du modèle.

## 9. Problèmes rencontrés et limites

- **Sources.** Pexels et Pixabay renvoient 403 aux clients automatiques, et
  leurs API exigent une clé. Elles n'ont pas été utilisées, et aucune
  restriction n'a été contournée. Toutes les vidéos viennent de Wikimedia
  Commons.
- **Métadonnées fausses** (Montréal, SF : 30000 et 1000 img/s) : corrigées à
  la conversion (§ 4).
- **Conversion** : `libx264 -preset slow` était trop lent (arrêt à 600 s) ;
  l'encodeur NVENC a été utilisé.
- **Rond-point (drone)** : le modèle, entraîné sur des vues de vidéosurveillance
  rapprochées, ne détecte pas les véhicules vus de haut et petits. 0 compté.
- **Bus articulés** (Lysaker) non détectés ; bus souvent « truck » (SF).
- **Caméras à main levée** (Montréal, Tioumen) : comptage indicatif seulement.
- **Vélos** : classés « motorbike » (§ 8).
- **Vitesses** : une seule scène est calibrée (E18), et sa calibration est
  approximative. Les km/h sont des estimations non validées.
- **Débit** : 7,6 à 20,6 img/s mesurés (RTX 4060) pendant que d'autres scripts
  tournaient.


## 10. Vérification des deux-roues par un modèle externe (24/12/2026)

`best.pt` ne peut pas distinguer un vélo d'une moto. Une vérification
**optionnelle** a été ajoutée (`src/two_wheelers.py`, clé `two_wheeler_check`,
activée pour SF, Montréal, Tioumen, Lysaker, Cuttack et Munich) :
- les boîtes « motorbike » sont recadrées et soumises au modèle **COCO
  pré-entraîné** `yolo11n.pt` (Ultralytics, AGPL-3.0, **pas** le modèle de
  l'équipe) ;
- au moins 2 vérifications concordantes donnent « vélo probable » ou « moto
  confirmée » ; sinon, l'avis est « non confirmé » ;
- la classe et le comptage de `best.pt` ne changent pas ; l'avis est affiché
  « ext. ».

Résultats réels :

| Scène | Vélo probable | Moto confirmée | Non confirmé |
|---|---|---|---|
| San Francisco | #354 (cycliste, vérifié à l'image) | — | #13, #426 |
| Montréal | #10, #304 | — | 3 (+ 3 cyclistes avec moins de 2 vérifications) |
| Tioumen | #51, #54, #81, #109 | — | 4 (poubelle) |
| Lysaker | — | #23 | — |
| Cuttack | — | 14 | 23 |
| Munich | — | — | 1 |

Aucune vraie moto n'a reçu l'avis « vélo probable ». Une vraie classe vélo
demande toujours des annotations et un réentraînement (§ 8), avec l'accord de
l'équipe.

## 11. Recherche de vraies infractions (24/12/2026)

But : trouver au moins un cas **réel** de contresens, de passage au feu rouge
et d'excès de vitesse, puis comparer les alertes de l'application à une
observation manuelle. Sources : Wikimedia Commons uniquement (licence libre
et auteur indiqués sur la page du fichier). Aucune restriction contournée ;
la recherche plein texte de Commons a souvent répondu « trop occupée »
(`cirrussearch-too-busy-error`), d'où une recherche surtout par catégories
(« Wrong-way driving », « Traffic violations », « Dashcam videos »…).

Vidéos téléchargées dans `videos/input/nouvelles/infractions/` (ignoré par
Git ; espace libre vérifié avant les téléchargements et les analyses : au moins 210 Go) :

| Fichier | Page Commons | Auteur | Licence | Format |
|---|---|---|---|---|
| `contresens_jiangsu_s238.webm` | `File:拿性命当儿戏！六旬老汉三次逆向行驶终被撞昏迷.webm` (crédit : ixigua.com/6991042685675307550) | caméra de trafic (aucun auteur humain) | domaine public | 1280×960, 25 i/s, 84,84 s ; SHA-1 `46ab6c82…b376` |
| `originaux/feu_chantier_colonel_by_ottawa.webm` | `File:Temporary_traffic_signal_at_Colonel_By_Drive.webm` | 137a | CC0 | 1920×1080, 59,94 i/s, 20,0 s |
| `originaux/feux_tirana.webm` | `File:Tirana_traffic_lights.webm` | Lan G. | CC BY 4.0 | 1816×1022, 25 i/s, 12,84 s |
| `originaux/police_israel_drones.webm` | `File:אכיפה נגד עבירות תנועה בסיוע רחפנים.webm` | Police israélienne | CC BY-SA 3.0 (VRTS) | 1920×1080, 29,97 i/s, 104,9 s |

### Observations manuelles et résultats de l'application

| Vidéo | Ce qui est visible (relevé image par image) | Infraction réelle ? | Résultat de l'application |
|---|---|---|---|
| Jiangsu S238 (caméra fixe, 2021-07-27 07:01:19–07:02:44) | 3 chaussées à sens vérifiable (flèches au sol + flux) : gauche vers la caméra, droite en éloignement, fond vers le carrefour. Le titre annonce un contresens et une collision : **ni l'un ni l'autre n'est visible** dans les 84,8 s (passage probablement coupé). | **non** : témoin sans infraction | 22 comptés (17 car, 4 motorbike, 1 truck ; 13 ↓, 9 ↑), **0 alerte contresens** (aucune fausse alerte), 0 doublon de comptage ; toutes les trajectoires suivent le sens de leur voie. Fausse détection : une « bus » géante sur le séparateur béton fixe pendant 78 s (non comptée, aucune alerte). |
| Ottawa, feu de chantier alterné | Feu **rouge pendant les 20 s** (compte à rebours) avec panneau « STOP HERE ON RED SIGNAL » ; la voiture blanche de la voie contrôlée **reste arrêtée** ; les voitures de l'autre voie ont leur propre feu (invisible). Caméra **à la main** : panoramique et zoom (≈ 10–18 s). | **non** : véhicule arrêté au rouge | 8 comptés, **0 alerte**. Mais ce résultat **n'est pas probant** : le feu n'est lu « rouge » que sur l'image 0 (lecteur HSV correct à cet instant) ; dès que la caméra bouge, la ROI fixe tombe sur le boîtier jaune (« jaune » : 149 lignes) ou à côté (« inconnu » : 1 045). Le zoom fait aussi « franchir » la ligne de comptage à la voiture arrêtée (ID 56 compté ↑) et des cônes sont pris pour un camion. |
| Tirana | Feu vert → jaune (≈ 5,5 s) → rouge (≈ 9,9 s) ; les voitures passent au jaune, aucune après le rouge ; caméra à la main, ligne d'arrêt hors champ. | non | non analysée (aucune ligne d'arrêt, caméra mobile) |
| Police israélienne (drone) | Dépassements sur ligne continue, conduite sur bande d'arrêt d'urgence, téléphone au volant, filmés par un drone mobile. | oui, mais **hors des 3 règles** du projet | non exploitable |
| Gaithersburg (déjà au catalogue) | Le rouge commande l'approche du fond (ligne d'arrêt invisible) ; les véhicules proches tournent à droite (autorisé au rouge dans le Maryland sauf panneau). | non vérifiable | 0 alerte (stop_line null) |
| E63 Tampere (déjà au catalogue) | Panneaux 60 km/h (et 50 sur la bretelle) visibles ; routes courbes, aucune distance au sol fiable. | excès non mesurable | km/h non affichés (pas de calibration) |

### Ce qui manque pour valider sur le terrain

- **Feu rouge** : une vidéo à **caméra fixe** montrant à la fois le feu qui
  commande la voie, la ligne d'arrêt et un véhicule qui la franchit au rouge.
- **Contresens** : une vidéo réelle (non inversée) où un véhicule circule
  contre un sens autorisé vérifiable (flèches, panneaux, flux).
- **Excès de vitesse** : une limite connue (panneau lisible) **et** une
  référence de vitesse (radar, GPS d'un véhicule témoin, ou distances au sol
  mesurées sur place) ; sans cela, seules des estimations ou des
  « dépassements potentiels » peuvent être affichés.

Configurations ajoutées : `configs/infra_contresens_jiangsu_s238.json`,
`configs/infra_feu_chantier_ottawa.json` (scènes « Infraction ? … » du
catalogue). Commande :
`python tools\tester_nouvelles_videos.py infra_contresens_jiangsu_s238 infra_feu_chantier_ottawa --sans-video`.
