# Audit de fiabilité complet (25/12/2026)

Cet audit porte sur le projet après le commit `5ef765b` et les corrections R3/E1, qui ne sont pas encore commitées.
Tous les essais ont utilisé des bases et des dossiers temporaires : l'historique réel n'a pas été modifié et les poids des modèles non plus.

> **Résultats provisoires.** La référence de comptage ci-dessous a été relevée par un assistant d'IA, qui avait aussi produit
> l'ancienne référence. Il ne s'agit donc pas d'une annotation humaine indépendante. Elle a été relevée sans afficher
> aucune prédiction ni l'ancienne référence. Les passages à faire vérifier par une personne sont listés au § 6.

## 1. Interface réelle

**Méthode.** La vraie fenêtre Tkinter a été pilotée par script : appels des commandes des boutons et champs,
captures d'écran de la fenêtre, puis lecture de ces captures. **Il ne s'agit pas d'une utilisation manuelle à la
souris.** Le clic sur la ligne dans la boîte de calibration n'a pas été testé à la souris ; la ligne a été saisie
dans le formulaire Paramètres.

| Essai | Résultat |
|---|---|
| Choix d'une vidéo | la configuration associée est appliquée automatiquement, avec un message |
| Ligne modifiée (Paramètres, 216 → 250) | scène locale enregistrée et sélectionnée ; `line_y` = 250 dans la configuration |
| Pause | l'image reste figée 2 s ; libellés « Analyse en pause » et « Reprendre » affichés |
| Reprise | l'analyse repart |
| Arrêt | retour à l'état prêt en environ 1 à 2 s ; analyse enregistrée « stopped » avec ses images et ses comptages |
| Nouvelle analyse (Tampere) jusqu'au bout | 9 comptés (bas 5 / haut 4), ID 146 compté par E1 ; mêmes chiffres dans le panneau, la base, l'historique, le tableau de bord, le CSV véhicules, le PDF et le CSV statistiques |
| Fermeture pendant une analyse (Lysaker) | analyse enregistrée « stopped » avec `finished_at`, thread terminé, fenêtre fermée |
| Vidéo invalide, vidéo vide (0 image) | message « Vidéo illisible » ; aucune analyse créée en base |
| Vidéo sans véhicule (synthétique) | analyse terminée, 0 compté, aucune alerte |
| Changement de modèle (5 classes) | l'analyse suivante utilise `best_5classes_v1.pt` |
| Page Infractions après une nouvelle analyse | le filtre choisi par l'utilisateur est conservé ; la liste est rafraîchie |
| Exceptions Tk, threads, non levables | aucune |

**Alertes.**
- **Parking** : 3 alertes, avec images et conditions contrôlées :
  - 2 « vitesse indicative » : estimations marquées « * », limite de démonstration ;
  - 1 « feu rouge » : feu marqué SIMULÉ, passage qualifié de POTENTIEL.
  Seuls deux points au sol franchissent la ligne d'arrêt : l'ID 7 passe au vert (aucune alerte, correct) et l'ID 17 au rouge (alerte). **Aucune alerte de feu rouge ne manque.**
- **A40 inversée** (séquence contrôlée) : 21 contresens et 2 vitesses indicatives. Une alerte manque : la
  voiture sombre de **15,4 à 16,5 s** (voir `images/id129.jpg` et `images/id150.jpg`). Elle est détectée par
  morceaux : ID 144 sur 4 images, puis ID 150 sur 12 images. Aucun morceau n'atteint les 8 observations exigées.
  La cause est une limite de la détection et du suivi, pas un bug de `WrongWayDetector`. Les autres véhicules
  comptés sans alerte sont hors des voies configurées ou n'ont été suivis que sur 2 images.

## 2. Référence de comptage à l'aveugle (4 vidéos de test)

**Méthode.** Les passages ont été relevés sur des balayages de ligne bruts et des planches d'images, sans aucune
prédiction ni ancienne référence. Pour chaque passage : image, position, classe et sens. Le fichier est
`reference_aveugle.json`, avec ses cas ambigus.

L'appariement avec les comptages utilise une tolérance de 0,8 s et 12 % de la largeur. Chaque écart a ensuite été
**contrôlé sur l'image** (`ids.py`).

Deux véhicules ont été ajoutés après coup. Ils étaient absents de ma première lecture et je les ai découverts en
examinant un comptage du modèle 5 classes, puis confirmés image par image :
- A40 21,9 s : voiture masquée par un camion ;
- Lysaker 19,8 s : bus articulé sur la bretelle de gauche.

Cela montre que la référence d'un seul annotateur est imparfaite.

## 3. Résultats par vidéo et par modèle (vérifiés sur l'image)

Les sorties comparées sont celles du 25/12 (`results/apres_*_25122026`), avec les mêmes lignes et paramètres.

| Vidéo (réf.) | Modèle | Retrouvés | Manqués | Faux positifs | Doublons | Classe | Sens |
|---|---|---|---|---|---|---|---|
| A40 (27) | best.pt | 24 | 3 | 0 | 0 | 3 | 0 |
| A40 (27) | 5 classes | 27 | 0 | 0 | 0 | 2 | 0 |
| Ramsum (36) | best.pt | 35 | 1 | 0 | 0 | 3 | 0 |
| Ramsum (36) | 5 classes | 35 | 1 | 0 | 0 | 2 (1 ambiguë) | 0 |
| Tioumen (17) | best.pt | 15 | 2 | 0 | 0 | 0 | 0 |
| Tioumen (17) | 5 classes | 16 | 1 | 0 | 0 | 0 | 0 |
| Lysaker (48) | best.pt | 44 | 4 | 0 | 1 | 1 | 0 |
| Lysaker (48) | 5 classes | 47 | 1 | 0 | 6 | 0 | 0 |
| **Total (128)** | **best.pt** | **118** | **10** | **0** | **1** | **7** | **0** |
| **Total (128)** | **5 classes** | **125** | **3** | **0** | **6** | **4** | **0** |

**Remarques sur Tioumen.** Avec la caméra basse, le centre de la boîte passe la ligne bien après le contact visuel.
L'appariement automatique annonçait donc 3 manqués et 1 ou 2 doublons. Le contrôle image par image montre que le
BMW X1 (20,1 s), la Hyundai blanche (20,6 s, 5 classes) et le SUV blanc (22,5 s) sont bien comptés une fois.

Le libellé « motorbike » de best.pt pour une moto n'est pas compté comme une erreur.

**Avant / après R3-E1.** La phase précédente a ajouté les règles R3 et E1. L'état « avant » est obtenu en
rejouant les pistes enregistrées avec les seules règles R1 et R2 (`comparaison.json`).
- best.pt, Lysaker : 46 → 45 comptés, doublons 2 → 1, retrouvés 44 → 44.
- 5 classes :
  - Ramsum : retrouvés 34 → 35 ;
  - Lysaker : retrouvés 46 → 47, doublons 6 → 6.

**Aucun vrai véhicule n'a disparu** : le nombre de véhicules retrouvés ne baisse nulle part. La suppression R2
de l'ID 173 à A40 (best.pt) porte sur une boîte fantôme géante (x 519–1280), pas sur la voiture cachée.

Le rejeu diffère d'une unité de l'exécution réelle sur Lysaker (46 contre 45 pour best.pt, 52 contre 53 pour
5 classes). Les chiffres du tableau sont ceux de l'exécution réelle.

**Véhicules articulés.**
- Comptés une seule fois avec les deux modèles : les 3 camions d'A40, les 3 camions articulés de Ramsum et le
  camion bâché de Jiangsu.
- Exceptions :
  - **voiture + remorque, Lysaker 11,3 → 12,5 s** : comptée deux fois avec les deux modèles. Une boîte couvre
    la voiture seule, une seconde couvre voiture + remorque ;
  - **bus articulé, Lysaker 19,4–19,8 s** : compté deux fois par le modèle 5 classes, manqué par best.pt.

**Véhicules voisins.**
- Restent distincts : A40 4,1 s ; Ramsum 17,4 s et 21,7 s ; Tioumen 20,0 s et 22,2 s.
- Fusionnés en une seule boîte :
  - Lysaker 3,2 s (Fiat 500 + voiture sombre) ;
  - Lysaker 29,6 s (bus + break à coffre de toit).

**Jiangsu (validation).** Les 10 entrées corrigées le 25/12 sont confirmées sur l'image
(`images/blind_jiangsu_corr.jpg`). À chaque horodatage, un véhicule est sur la ligne :
- 7 deux-roues : 4,8 s ; 15,2 s ; 25,9 s ; 30,3 s ; 62,1 s ; 63,6 s ; 70,0 s ;
- 1 tricycle bleu : 20,5 s ;
- 1 berline noire : 59,6 s ;
- 1 camion articulé : 77,6 s.

**Cuttack.** Les deux décisions restent **incertaines** : la vue est très dense et la résolution ne permet pas de
trancher (`images/blind_cut1503.jpg`, `images/blind_cut1002.jpg`).
- ID 1503, écarté par R2 à 129,7 s ;
- ID 1002, compté par E1 à 102,4 s.

## 4. Défauts reproduits et corrigés

| Défaut | Exemple avant correction | Correction | Test de non-régression |
|---|---|---|---|
| **D1** — une question sur la marque, la couleur, la plaque ou le conducteur recevait des faits génériques présentés comme « tirés des données réelles », sans dire que l'information n'existe pas | `avant_correction/reponses_assistant_avant.txt` | `src/assistant.py` : mention « Information non enregistrée … » en tête de réponse ; le reste est inchangé | `tests/test_assistant_analyse.py` (4 questions ciblées et 3 questions ordinaires, dont « feu rouge », sans mention) |
| **D2** — « Comment le système décide-t-il qu'un véhicule a franchi la ligne ? » donnait « Sources : aucune » : aucun passage documentaire n'énonçait la règle (meilleur score 0,067 pour un seuil de 0,08) | `images/avant_run1_a08_rag_q1.jpg` | `README.md` : paragraphe « Règle de comptage » (score 0,28 après correction) | `tests/test_rag_documentation.py` (index construit dans un dossier temporaire à partir du vrai README) |

Après correction :
- les mêmes scènes ont été relancées dans l'interface réelle, avec les mêmes chiffres ;
- les captures `images/apres_*` montrent les nouvelles réponses ;
- `pytest -q -W error` : **573 tests réussis** ;
- `git diff --check` est propre.

L'index RAG du projet (`results/rag_index`) n'a pas été reconstruit : cliquer sur « Construire / mettre à jour
l'index » pour que l'application voie le nouveau paragraphe.

## 5. Défauts constatés, non corrigés

Ces défauts ne sont pas corrigés pour ne pas régler les règles sur les vidéos de test.

| Cas | Horodatage | Cause | Pourquoi non corrigé |
|---|---|---|---|
| Voiture + remorque comptée deux fois (2 modèles) | Lysaker 11,3–12,5 s | deux boîtes successives, IoU < 0,5 | une règle « remorque » réglée sur une vidéo de test violerait le protocole ; il faut des exemples de validation |
| Une voiture sous deux ID, comptés à la même image (5 classes) | Lysaker 9,5 s | 1 seule image de recouvrement ; R2 en exige 3 | abaisser le seuil serait un réglage sur le test |
| Une voiture comptée trois fois (5 classes) | Lysaker 23,3–23,8 s | boîtes instables, dont une boîte double | idem |
| Bus articulé compté deux fois (5 classes) ou manqué (best.pt) | Lysaker 19,4–19,8 s | deux ID ; best.pt ne le détecte pas | détecteur |
| Boîtes fusionnées de deux véhicules | Lysaker 3,2 s ; 29,6 s | détecteur | détecteur (pas de réentraînement demandé) |
| Véhicules manqués | best.pt : A40 6,3 s, 15,7 s, 21,9 s ; Ramsum 1,3 s ; Tioumen 17,6 s (fourgon), 20,0 s ; Lysaker 3,6 s, 19,8 s, 23,6 s, 29,7 s — 5 classes : Ramsum 11,3 s ; Tioumen 17,6 s ; Lysaker 2,5 s (moto) | détection absente ou trop brève | détecteur |
| Camions classés « car » (best.pt) ou « bus » (5 classes) | A40 15,7 s, 19,8 s, 22,2 s, 23,3 s ; Ramsum 9,8 s, 13,7 s, 43,0 s | classes du modèle | détecteur |
| Contresens sans alerte | A40 inversée 15,4–16,5 s | suivi fragmenté (ID 144 → 150) | demande un suivi plus stable ou des données réelles |
| **D3** — question sans réponse : un passage hors sujet est affiché (« prix » rapproché de « Prix à payer », score 0,10) | — | recherche lexicale TF-IDF ; aucune réponse n'est rédigée, rien n'est inventé | relever le seuil demande un jeu de questions de validation |

## 6. Passages à faire vérifier par une personne

1. Les 128 passages de `reference_aveugle.json`, en priorité :
   - les classes ambiguës : minibus Ramsum 4,4 s, ludospace Ramsum 32,3 s, fourgon Tioumen 17,6 s, minibus Lysaker 11,9 s, fourgonnette Lysaker 14,3 s ;
   - les deux ajouts faits après coup : A40 21,9 s et Lysaker 19,8 s.
2. Les cas ambigus : A40 0,0 s (voiture déjà sur la ligne) et Lysaker 30,3 s (deux véhicules sur la ligne à la dernière image).
3. Tous les cas du § 5.
4. Cuttack : 102,4 s (E1) et 129,7 s (R2).
5. Protocole : `docs/PROTOCOLE_VALIDATION_HUMAINE.md` (double annotation, accord entre annotateurs).

## 7. Ce qui a été réellement testé, simulé ou non vérifié

**Réellement testé :**
- l'interface réelle pilotée par script avec captures lues (§ 1) ;
- le comptage contrôlé image par image sur 4 vidéos de test (référence provisoire) et sur les 10 entrées de Jiangsu ;
- la cohérence entre historique, tableau de bord, CSV et PDF ;
- les explications d'alertes sur Parking et A40 inversée ;
- le RAG avec trois types de questions ;
- 573 tests automatiques.

**Seulement simulé ou contrôlé :**
- le feu rouge (cycle programmé) ;
- le contresens (A40 inversée dans le temps) ;
- les vitesses : estimations avec une calibration approximative et une limite de démonstration ;
- les vidéos vide, invalide et sans véhicule (synthétiques).

**Non vérifié :**
- la lecture HSV d'un vrai feu ;
- un vrai contresens ;
- l'exactitude des km/h ;
- la congestion sur une scène dense ;
- le mode LLM Ollama ;
- les vidéos de nuit ou d'autres caméras ;
- une référence validée par un humain ;
- l'usage manuel à la souris.
