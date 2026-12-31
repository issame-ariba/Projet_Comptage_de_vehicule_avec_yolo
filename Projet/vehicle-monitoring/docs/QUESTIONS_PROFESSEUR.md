# Questions probables du jury et réponses exactes

*29/12/2026, branche `feature/violations-ui` (commit `5ef765b` + modifications
non commitées). Chaque chiffre renvoie à un fichier du dépôt. Si une réponse
n'est pas dans ce tableau, dire « je ne sais pas, il faudrait le vérifier »
plutôt qu'inventer.*

## Détection et comptage

**Quel modèle utilisez-vous ?**
`models/best.pt` (4 classes : car, truck, bus, motorbike), par défaut. Le modèle
`models/best_5classes_v1.pt` (YOLO11n réentraîné, + bicycle) est sélectionnable
mais **expérimental**.

**Pourquoi ne pas utiliser le modèle 5 classes, qui a un meilleur mAP ?**
Sur les 66 images du jeu de test indépendant, il est nettement meilleur
(mAP50 0,395 contre 0,090 ; `RAPPORT_FINAL_PROJET.md` § 13). En comptage sur
4 vidéos de test (128 franchissements de référence), il manque moins de
véhicules (3 contre 10) mais compte **6 fois deux fois le même véhicule** contre
1 pour `best.pt` (`docs/audit_fiabilite_25122026/AUDIT.md`). Il n'est donc pas
meilleur partout et reste à valider.

**Comment un véhicule est-il compté ?**
Quand le **centre de sa boîte** passe d'un côté à l'autre de la ligne de
comptage (`line_y`). Un même ID n'est compté qu'une fois, avec la catégorie et
le sens du moment du franchissement (`VehicleTrackerCounter`, membre 2). La
garde anti-double comptage (`src/count_guard.py`) ajoute :
- R1 : écarte une boîte géante éphémère ;
- R2 : écarte un même véhicule suivi sous deux IDs ;
- R3 : écarte une boîte partielle d'un véhicule déjà compté ;
- E1 : compte un véhicule apparu juste après la ligne (entrée tardive).
Chaque décision est tracée dans `quality.json` et visible dans l'Explicabilité.

**Quelle est la précision du comptage ?**
Sur 4 vidéos de test (A40, Ramsum, Tioumen, Lysaker), 128 franchissements
relevés à l'aveugle : `best.pt` en retrouve **118**, en manque 10, 0 faux
positif, 1 double, 7 erreurs de catégorie, 0 erreur de sens. Sur le parking
(validation), 4/4, vérifié image par image. **Limite** : ces références ont été
relevées par un assistant d'IA puis vérifiées sur images ; ce n'est **pas** une validation
humaine indépendante (`docs/PROTOCOLE_VALIDATION_HUMAINE.md` décrit comment la
faire).

**Quelles erreurs restent ?**
- voiture + remorque comptée deux fois (Lysaker, 11,3–12,5 s) ;
- deux véhicules collés fusionnés en une boîte (Lysaker 3,2 s et 29,6 s) ;
- véhicules sombres ou masqués manqués (A40 6,3 s, 15,7 s, 21,9 s) ;
- confusions camion / bus.
Ce sont des limites du **détecteur** et du **suivi**, pas de la règle de
comptage. On ne les a pas corrigées en ajustant des seuils sur les vidéos de
test.

**Avez-vous ajusté les règles sur les vidéos de test ?**
Non. Les réglages ont été faits sur les vidéos de validation (parking,
Tampere, Jiangsu) ; les vidéos de test ne servent qu'à la comparaison finale.

## Infractions

**Le feu rouge est-il validé sur une vraie vidéo ?**
Non. Sur la démo du parking, le feu est **simulé** (cycle horaire : la vidéo ne
contient pas de feu). Sur les scènes avec un vrai feu (Gau-Bischofsheim,
Shanghai, Ottawa), il est lu par couleur (HSV) dans une zone fixe, mais aucune
infraction réelle n'a été filmée : la règle n'est pas validée sur un cas réel.

**Et le contresens ?**
La démo utilise une **vidéo d'autoroute lue à l'envers** (A40 inversée) :
séquence **contrôlée**, signalée comme telle dans l'interface. Sur la vraie
caméra de Jiangsu (sans contresens), 0 fausse alerte. Limite connue : sur l'A40
inversée, une voiture sombre (15,4–16,5 s) n'est pas signalée, car son suivi est
coupé (ID 144 sur 4 images puis ID 150) et la règle exige 8 observations
cohérentes ; c'est une limite du suivi, laissée telle quelle.

**Une alerte est-elle une infraction ?**
Non : une alerte **potentielle**, à vérifier par un humain (statut
« confirmé / rejeté / à vérifier » dans la page Infractions).

## Vitesse

**Les vitesses sont-elles fiables ?**
Non. Aucune scène fournie n'a une calibration mesurée sur le terrain
(`calibration_status = unverified`). Les km/h affichés sont donc des
**estimations**, toujours marquées « * » ou « est. » ; on peut les masquer dans
Paramètres (« Afficher les vitesses estimées »). Dans les exports CSV, chaque ligne qui porte des km/h
a une colonne `speed_nature` = « estimation NON validee - pas une mesure ».

**Comment les valider ?**
Mesurer un rectangle au sol (largeur et longueur réelles), puis comparer à une
vitesse de référence (véhicule d'essai, radar) ; ne passer
`calibration_status` à `verified` qu'après ce contrôle (README § 10).

## RAG et LLM

**Comment fonctionne l'assistant ?**
Recherche **locale** dans la documentation du projet (README, docs/RAG.md,
docs/EXPLICABILITE.md…), par TF-IDF, avec citation de chaque passage. Les
chiffres d'une analyse viennent de la base SQLite, jamais d'un texte généré.

**Que fait-il si la question est hors sujet ?**
Il répond « pas d'information suffisante » et « Sources : aucune ». Depuis le
26/12, un passage doit partager au moins 2 termes avec la question (10/10
questions hors sujet sans réponse, 17/17 questions documentées avec réponse ;
`tests/test_rag_pertinence.py`).

**Y a-t-il un LLM ?**
Le mode par défaut est **extractif** (passages cités, pas de texte rédigé). Un
LLM local optionnel (Ollama, `qwen2.5:1.5b`, sans clé API) peut rédiger la
réponse ; ses citations sont contrôlées, et une réponse sans citation valide
n'est pas affichée. Ce mode n'a **pas** été testé en réel : Ollama et le modèle
sont installés sur le PC, mais le serveur n'était pas démarré. Ne pas le montrer
au jury.

**L'assistant connaît-il la couleur ou la marque d'un véhicule ?**
Non : ces attributs ne sont pas enregistrés ; la réponse le dit explicitement
au lieu de chercher une ressemblance.

## Explicabilité

**Votre explicabilité explique-t-elle YOLO ?**
Non. Elle explique les **règles du système** : pour un véhicule compté, l'ID, la
classe, l'image et le temps, le sens et la règle (« le centre de la boîte
franchit la ligne y = N px », ou E1 / R1–R3) ; pour une alerte, les données
observées, calculées, les paramètres et la règle. Chaque explication le
rappelle. Une carte d'occlusion expérimentale montre seulement quelles zones de
l'image font baisser la confiance d'une détection.

## Authentification

**Comment sont protégés les mots de passe ?**
Hachés en **Argon2id** (`argon2-cffi`), stockés dans `results/auth.db` (SQLite,
non versionnée). Aucun mot de passe en clair ni dans la base, ni dans le code. Les
mots de passe de démonstration sont aléatoires et écrits seulement dans
`results/COMPTES_DEMO.txt` (ignoré par Git). Vérifié le 29/12 : ils n'apparaissent
dans aucun autre fichier du projet, ni dans les journaux, ni dans l'historique Git.

**Quelle différence entre les deux rôles ?**
- L'opérateur : analyses vidéo, résultats, alertes et leur qualification,
  explicabilité, RAG, historique, exports.
- L'administrateur : en plus, les Paramètres, le choix d'un fichier de
  configuration, la reconstruction de l'index RAG et la gestion des comptes.

**Et si l'opérateur appelle une fonction interdite sans passer par le menu ?**
Chaque action réservée revérifie le rôle **en base** (`AuthService.require`) :
« Accès refusé », et une ligne est écrite dans le journal. Vérifié dans la vraie
interface le 29/12 : 5 refus sur 5 tentatives (Paramètres, configuration, modèle,
index RAG).

**Autres protections ?**
- message identique pour un identifiant inconnu et un mauvais mot de passe ;
- verrouillage de 5 min après 5 échecs ;
- session fermée après 30 min d'inactivité, ou dès que le compte est désactivé ;
- on ne peut ni se désactiver soi-même ni changer son propre rôle.

**Limite ?**
Le mot de passe protège l'interface graphique. Les outils en ligne de commande et
les fichiers du poste ne sont pas protégés ; il n'y a ni double facteur ni
annuaire.

## Logiciel

**Comment lancer le projet ?**
```powershell
cd C:\Projet_Comptage_de_vehicule_avec_yolo\Projet\vehicle-monitoring
.venv\Scripts\python.exe -m src.main --video videos\input\car-detection.mp4 --config config.demo.json
```

**Combien de tests ?**
`.venv\Scripts\python.exe -m pytest -q -W error` : **640** réussis, 0 échec,
0 ignoré (29/12/2026).
