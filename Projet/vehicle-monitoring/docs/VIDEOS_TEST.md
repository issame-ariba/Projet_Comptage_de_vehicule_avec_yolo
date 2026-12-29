# Vidéos de test : sources, licences, configurations et limites

Les vidéos ne sont **pas versionnées** (dossier `videos/` ignoré par Git) : chacun
les télécharge dans `videos/input/` avec les commandes ci-dessous. Chaque vidéo a
sa configuration de scène dans `configs/` ; l'association vidéo ↔ configuration
est déclarée dans `configs/scenes.json` et proposée par l'interface (liste
« Scène »).

**Vérification des informations.** Pour les cinq vidéos Wikimedia Commons, les
licences, auteurs, dates et empreintes SHA-1 ont été relus le 24/12/2026 dans
l'API de Commons (`prop=imageinfo&iiprop=extmetadata|sha1`), c'est-à-dire la page
source de chaque fichier. Les empreintes SHA-1 publiées par Commons sont
identiques à celles des fichiers téléchargés. Résolution, FPS, nombre d'images
et durée ont été mesurés avec OpenCV sur les fichiers locaux (images
réellement lues). La source de `car-detection.mp4` (Intel) provient de la
documentation existante du projet ; elle n'a pas été revérifiée en ligne lors de
cette phase.

**Aucune vidéo fabriquée n'est présentée comme une scène réelle.** Les deux
séquences inversées (`*_inverse.mp4`) sont des **séquences CONTRÔLÉES** : la même
vidéo lue à l'envers, produite par `tools/inverser_video.py`, pour provoquer un
contresens. Une alerte obtenue sur ces séquences n'est pas une infraction filmée.

## Tableau récapitulatif

| Fichier (`videos/input/`) | Résolution | FPS | Images | Durée | Licence | Configuration |
|---|---|---|---|---|---|---|
| `car-detection.mp4` | 768×432 | 12,5 | 377 | 30,2 s | CC BY 4.0 | `config.demo.json`, `configs/parking_vitesses.json` |
| `car-detection_inverse.mp4` (CONTRÔLÉE) | 768×432 | 12,5 | 377 | 30,2 s | dérivée de la précédente | `config.demo_contresens.json` |
| `autoroute_a40_dortmund.webm` | 1280×720 | 30 | 735 | 24,5 s | CC BY 3.0 | `configs/autoroute_a40.json` |
| `autoroute_a40_dortmund_inverse.mp4` (CONTRÔLÉE) | 1280×720 | 30 | 735 | 24,5 s | dérivée de la précédente | `configs/autoroute_a40.json` |
| `feu_gau_bischofsheim.webm` | 1920×1080 | 30 | 531 | 17,7 s | CC0 | `configs/feu_gau_bischofsheim.json` |
| `feu_shanghai.webm` | 1280×720 | 25 | 234 | 9,4 s | CC0 | `configs/feu_shanghai.json` |
| `rue_munich_sendling.webm` | 1920×1080 | 23,976 | 751 | 31,3 s | CC BY-SA 3.0 | `configs/rue_munich_sendling.json` |
| `trafic_dense_cuttack.webm` | 1080×606 | 25 | 3342 | 133,7 s | CC BY-SA 3.0 | `configs/trafic_dense_cuttack.json` |

Images : nombre d'images effectivement décodées par OpenCV (les métadonnées
annoncent 737 pour l'A40 et 3368 pour Cuttack ; les dernières ne sont pas
décodables). FPS constant ; écart entre horodatage du conteneur et
`index / fps` ≤ 0,04 s sur toutes les vidéos.

## Fiches

### 1. `car-detection.mp4` — parking (vidéo de démonstration d'origine)

- **Source** : <https://github.com/intel-iot-devkit/sample-videos> (fichier `car-detection.mp4`).
- **Auteur / attribution** : « car-detection.mp4 » © Intel Corporation, CC BY 4.0 (attribution requise).
- **Configurations** : `config.demo.json` (démonstration initiale, inchangée : km/h
  masqués, feu SIMULÉ) ; `configs/parking_vitesses.json` (mêmes réglages, km/h
  affichés avec `*`, limite DEMO 10 km/h).
- **Usages** : non-régression du fonctionnement initial ; vitesse par véhicule ;
  alerte indicative ; feu rouge simulé (aucun feu réel dans la vidéo).
- **Limites** : calibration approximative (largeur d'une voiture ≈ 1,76 m) : les
  km/h sont des estimations non validées ; le feu est un cycle simulé.

### 2. `car-detection_inverse.mp4` — séquence CONTRÔLÉE

- **Origine** : `car-detection.mp4` lue à l'envers (`tools/inverser_video.py`).
- **Configuration** : `config.demo_contresens.json` (voies fictives gauche/droite).
- **Usage** : démontrer la règle de contresens. **Ce n'est pas une infraction
  filmée.**

### 3. `autoroute_a40_dortmund.webm` — autoroute A40 (vitesse individuelle)

- **Page source** : <https://commons.wikimedia.org/wiki/File:Motorway_A40_-_on_bridge_above_the_traffic.webm>
- **Auteur** : Kathinka Engels (photographe, prise de vue et son) ; crédit Commons :
  soundsofchanges.eu.
- **Licence** : CC BY 3.0 — <https://creativecommons.org/licenses/by/3.0> — attribution requise.
- **Attribution à reproduire** : « Motorway A40 - on bridge above the traffic »,
  Kathinka Engels, CC BY 3.0, via Wikimedia Commons.
- **SHA-1** : `432abafd6c1e…` (identique à Commons).
- **Configuration** : `configs/autoroute_a40.json` — calibration NON vérifiée
  (marquage allemand : tirets de période 18 m, voies de 3,5 m ; contrôle sur deux
  tirets non utilisés pour l'ajustement, écart ≤ 0,2 m ; rectangle étendu à
  20 × 65 m) ; limite **DEMO** 100 km/h + marge 10 km/h ; contresens par voie
  (vecteurs de sens mesurés dans l'image, `min_observations` 8 > `window` 5).
- **Usages** : vitesse estimée par véhicule (`*`), statut, dépassement indicatif,
  comptage dans les deux sens.
- **Limites** : la limite réelle du panneau n'est pas lisible ; les km/h ne sont
  pas validés (pas de radar ni de GPS) ; véhicules lointains ou petits souvent non
  détectés ; doubles détections de camions (« car » et « truck » sur la même
  boîte) pouvant entraîner un double comptage.

### 4. `autoroute_a40_dortmund_inverse.mp4` — séquence CONTRÔLÉE

- **Origine** : la vidéo A40 lue à l'envers (`tools/inverser_video.py`) ; mêmes
  licence et attribution que la vidéo d'origine (œuvre dérivée, CC BY 3.0).
- **Configuration** : `configs/autoroute_a40.json` (la même que la vidéo d'origine).
- **Usage** : contresens sur une vraie autoroute **provoqué** par l'inversion :
  aucun véhicule n'a réellement circulé à contresens.

### 5. `feu_gau_bischofsheim.webm` — feu jaune puis rouge

- **Page source** : <https://commons.wikimedia.org/wiki/File:Gau-Bischofsheim_-_Steigstra%C3%9Fe,_Ampelschaltung_auf_Rot.webm>
- **Auteur** : ManuelB701 (« Own work », prise de vue du 3 décembre 2025).
- **Licence** : CC0 1.0 (domaine public) — attribution non requise (citée par courtoisie).
- **SHA-1** : `51da6d035c5f…`.
- **Configuration** : `configs/feu_gau_bischofsheim.json` — feu lu en HSV dans une
  ROI (plages ajustées à cette scène), ligne d'arrêt, sens autorisé « up ».
- **Usages** : lecture réelle de l'état du feu : inconnu jusqu'à 8,60 s (phase
  verte non visible), **jaune** à 8,60 s, **rouge** à 11,57 s.
- **Limites** : caméra tenue à la main ; les trois franchissements de la ligne
  d'arrêt (3,20 s, 4,93 s, 7,60 s) ont lieu pendant l'état inconnu : **aucun
  franchissement au rouge n'est observé** (pas d'infraction réelle à montrer) ;
  bus du début non compté (centre déjà au-delà de la ligne à son entrée).

### 6. `feu_shanghai.webm` — feu rouge puis vert

- **Page source** : <https://commons.wikimedia.org/wiki/File:Chinese_Signal.webm>
- **Auteur** : XZise (« Own work », 20 mars 2013).
- **Licence** : CC0 1.0 — attribution non requise.
- **SHA-1** : `47d776584bb9…`.
- **Configuration** : `configs/feu_shanghai.json` — ROI fixe sur le feu central, pas
  de ligne d'arrêt (aucune visible, trafic latéral), pas de calibration.
- **Usages** : lecture réelle : **rouge** de 0,16 s à 2,28 s, puis **inconnu**
  (la caméra bouge et le feu sort de la ROI fixe), **vert** à partir de 8,84 s.
- **Limites** : caméra à la main (dérive de 30 à 70 px) ; aucune infraction feu
  rouge possible dans cette scène.

### 7. `rue_munich_sendling.webm` — rue urbaine à Munich

- **Page source** : <https://commons.wikimedia.org/wiki/File:Sendling_Albert_Rosshaupter_Strasse_Harras_01.webmhd.webm>
- **Auteur** : J.-H. Janßen (« Own work », 14 décembre 2014).
- **Licence** : CC BY-SA 3.0 — <https://creativecommons.org/licenses/by-sa/3.0> —
  attribution requise, partage dans les mêmes conditions pour une œuvre dérivée.
- **Attribution à reproduire** : « Sendling Albert Rosshaupter Strasse Harras 01 »,
  J.-H. Janßen, CC BY-SA 3.0, via Wikimedia Commons.
- **SHA-1** : `83d2142459d3…`.
- **Configuration** : `configs/rue_munich_sendling.json` — ligne de comptage, pas de
  calibration (aucune vitesse), feu désactivé (trop petit et lointain).
- **Usages** : détection multi-catégories, suivi des IDs, comptage.
- **Limites** : **caméra à la main** (dérive mesurée jusqu'à ≈ 270 px) : une ligne
  fixe ne correspond pas à un endroit fixe de la route, le comptage n'est
  qu'indicatif ; comptage manuel non établi.

### 8. `trafic_dense_cuttack.webm` — trafic dense (cas d'échec)

- **Page source** : <https://commons.wikimedia.org/wiki/File:Moving_vehicles_in_Link_road,_Cuttack,_Odisha.webm>
- **Auteur** : Subhashish Panigrahi (« Own work », 26 décembre 2013).
- **Licence** : CC BY-SA 3.0 — attribution requise, partage dans les mêmes conditions.
- **Attribution à reproduire** : « Moving vehicles in Link road, Cuttack, Odisha »,
  Subhashish Panigrahi, CC BY-SA 3.0, via Wikimedia Commons.
- **SHA-1** : `9c26ba426f6f…`.
- **Configuration** : `configs/trafic_dense_cuttack.json` — zone de congestion sur la
  chaussée du premier plan, pas de calibration.
- **Usage prévu** : congestion. **Résultat : NON validé.** Le modèle `best.pt`
  ne détecte que 1 à 4 véhicules sur une trentaine visibles (même avec un seuil
  de confiance de 0,1 ou une entrée de 1088 px) : 0 véhicule compté, congestion
  toujours « fluide ». Scène hors du domaine du modèle (auto-rickshaws absents des
  4 classes, densité, point de vue). À présenter comme une limite, pas comme une
  démonstration.

## Téléchargement (PowerShell, depuis la racine du projet)

```powershell
New-Item -ItemType Directory -Force videos\input | Out-Null
curl.exe -L -o videos\input\car-detection.mp4 https://github.com/intel-iot-devkit/sample-videos/raw/master/car-detection.mp4
curl.exe -L -A "vehicle-monitoring-student-project/1.0" -o videos\input\autoroute_a40_dortmund.webm "https://upload.wikimedia.org/wikipedia/commons/7/75/Motorway_A40_-_on_bridge_above_the_traffic.webm"
curl.exe -L -A "vehicle-monitoring-student-project/1.0" -o videos\input\feu_gau_bischofsheim.webm "https://upload.wikimedia.org/wikipedia/commons/e/e9/Gau-Bischofsheim_-_Steigstra%C3%9Fe%2C_Ampelschaltung_auf_Rot.webm"
curl.exe -L -A "vehicle-monitoring-student-project/1.0" -o videos\input\feu_shanghai.webm "https://upload.wikimedia.org/wikipedia/commons/3/35/Chinese_Signal.webm"
curl.exe -L -A "vehicle-monitoring-student-project/1.0" -o videos\input\rue_munich_sendling.webm "https://upload.wikimedia.org/wikipedia/commons/2/20/Sendling_Albert_Rosshaupter_Strasse_Harras_01.webmhd.webm"
curl.exe -L -A "vehicle-monitoring-student-project/1.0" -o videos\input\trafic_dense_cuttack.webm "https://upload.wikimedia.org/wikipedia/commons/6/6d/Moving_vehicles_in_Link_road%2C_Cuttack%2C_Odisha.webm"
# séquences CONTRÔLÉES (vidéos lues à l'envers)
.venv\Scripts\python.exe tools\inverser_video.py videos\input\car-detection.mp4 videos\input\car-detection_inverse.mp4
.venv\Scripts\python.exe tools\inverser_video.py videos\input\autoroute_a40_dortmund.webm videos\input\autoroute_a40_dortmund_inverse.mp4
# contrôle d'intégrité (comparer aux SHA-1 ci-dessus)
Get-FileHash -Algorithm SHA1 videos\input\*.webm
```

## Candidats écartés

Avtocesta (nuit), autoroute A4 près de Bautzen (véhicules trop lointains),
intersection Pie-IX/Sherbrooke (80 Mo, feux lointains), échangeur Jane Byrne
(vue aérienne, 67 Mo), « Street traffic » à San Francisco (non retenu).
