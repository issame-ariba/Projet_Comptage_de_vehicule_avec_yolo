# Démonstration de soutenance (7 minutes, deux comptes)

*Mis à jour le 29/12/2026 (branche `feature/violations-ui`, `5ef765b` +
modifications non commitées). Les « résultats attendus » ont été **observés** le
29/12/2026 dans la vraie interface, avec la vraie base des comptes, le vrai index
RAG et `models/best.pt` (vérification finale, `RAPPORT_FINAL_PROJET.md` § 16).
Version précédente de 8 minutes, sans authentification : historique Git de ce
fichier.*

## 1. Avant l'arrivée du jury (15 minutes, hors chronomètre)

```powershell
cd C:\Projet_Comptage_de_vehicule_avec_yolo\Projet\vehicle-monitoring
.venv\Scripts\python.exe -m src.main
```

1. Ouvrir `results\COMPTES_DEMO.txt` (mots de passe de `admin` et de
   `operateur`) ; l'imprimer ou le garder ouvert hors de l'écran projeté.
   S'il manque : `.venv\Scripts\python.exe tools\comptes_demo.py --reinitialiser`.
2. Se connecter en **admin** :
   - **Indexation RAG** : l'état doit indiquer « Index du … : 143 passages ».
     Sinon, cliquer **Construire / mettre à jour l'index** (quelques secondes).
   - **Paramètres** : modèle = « Celui de la configuration (models/best.pt par
     défaut) » et « Afficher les vitesses estimées » **coché** (défaut depuis le 30/12/2026).
   - **Pré-calculer** l'analyse « A40 inversée — contresens (séquence
     CONTRÔLÉE) » : 735 images, **25 véhicules, 21 contresens**. Comptez 35 s sur
     un PC libre ; 3 min 30 le 29/12, avec d'autres calculs en cours.
3. Se déconnecter, et laisser la page de connexion à l'écran.

## 2. Déroulé chronométré

| Temps | Compte / page / action | Résultat attendu (observé le 29/12/2026) | Message à dire |
|---|---|---|---|
| 0:00 – 0:30 | Page de connexion : `admin` + un faux mot de passe | « Identifiant ou mot de passe incorrect. » | « Deux rôles, mots de passe hachés en Argon2id, jamais en clair. Le même message pour un identifiant inconnu : on ne révèle pas quels comptes existent. » |
| 0:30 – 0:50 | Connexion **operateur** | menu de 6 pages : ni Paramètres, ni Utilisateurs ; « Connecté : Opérateur (démonstration) » en bas à gauche | « L'opérateur exploite le système, il ne le configure pas. » |
| 0:50 – 2:00 | **Supervision vidéo** → scène « Parking (démo initiale) » → **Lancer l'analyse** (25 s sur un PC libre) | boîtes, IDs, ligne de comptage bleue, feu « simulé » ; fin : **4 voitures comptées**, 2 vers le haut et 2 vers le bas ; vitesses « ~N km/h est. » | « Le centre de chaque boîte franchit la ligne : 4 voitures sur 4, vérifié image par image. Les km/h sont des estimations, marquées « est. » : la calibration n'est pas validée. » |
| 2:00 – 3:00 | **Infractions et événements** : 3 alertes. Ligne « Feu rouge (potentiel) », ID 17, 00:26.40 → **Expliquer** | nature **Simulation** ; ligne d'arrêt, point au sol avant / après, feu rouge depuis 3,4 s ; « Passage POTENTIEL… pas une infraction constatée » ; rappel « règles du système, pas le raisonnement interne de YOLO » | « Le feu du parking est simulé : l'alerte illustre la règle. L'explication décrit nos règles, pas l'intérieur du réseau. » |
| 3:00 – 3:30 | Infractions → filtre Analyse = A40 inversée | **21 « Contresens (potentiel) »**, nature **Séquence contrôlée** | « C'est une vidéo d'autoroute lue à l'envers : nous n'avons aucun vrai contresens filmé. » |
| 3:30 – 4:30 | **Assistant RAG** (toujours opérateur) : 1. « Quelle est la règle du feu rouge ? » 2. « Quelle est la capitale de l'Australie ? » 3. Analyse = parking : « Combien de véhicules ont été comptés ? » | 1. passage [1] README.md, section « 6. Règles d'infraction » ; 2. « Sources : aucune » ; 3. chiffres lus dans l'historique SQLite (4 véhicules) | « Il cite ses sources, refuse le hors sujet, et prend les chiffres dans la base. » |
| | Menu : pas de page **Indexation RAG** ; en haut de l'assistant, « Mise à jour réservée à l'administrateur » | l'opérateur interroge, il n'indexe pas | « L'indexation des documents est réservée à l'administrateur. » |
| 4:30 – 5:00 | **Historique** : analyse du parking → export CSV des véhicules et **Rapport PDF** ; **Se déconnecter** | CSV d'environ 0,7 Ko, avec la colonne `speed_nature` = « estimation NON validee - pas une mesure » ; PDF de 2 pages | « Une estimation n'est jamais présentée comme une mesure, même dans un export. » |
| 5:00 – 6:15 | Connexion **admin** → **Utilisateurs** (« User Management ») : **+ Ajouter un utilisateur**, créer `agent.demo` (Opérateur, mot de passe d'au moins 10 caractères avec un chiffre), puis **Désactiver** sur sa ligne ; montrer que le bouton Désactiver de la ligne `admin (vous)` est grisé | ligne ajoutée avec le badge « Opérateur », puis badge « Désactivé » et bouton « Réactiver » ; bandeau de confirmation ; le journal montre les connexions, l'échec et les refus d'accès de l'opérateur | « L'administrateur gère les comptes, avec des garde-fous : il reste toujours un administrateur actif. » |
| 6:15 – 7:00 | Conclusion (§ 3) | — | réel / simulé / limites |

## 3. Texte oral

**Ouverture (avant 0:00, 20 s).** « Notre système analyse une vidéo routière.
YOLO détecte les véhicules, ByteTrack les suit, le comptage se fait au
franchissement d'une ligne, et des règles produisent des alertes potentielles.
Tout est enregistré et explicable, et l'accès est protégé par des comptes à
deux rôles. »

**Conclusion (6:15).** « Ce qui fonctionne réellement :
- l'authentification avec deux rôles ;
- la détection et le suivi ;
- le comptage : 4 sur 4 au parking ; 118 passages sur 128 sur nos 4 vidéos de
  test, selon une référence que nous avons relevée et qui reste à valider par un
  humain ;
- l'historique, les exports, le RAG et l'explicabilité.

Ce qui est simulé ou contrôlé : le feu du parking et le contresens de l'A40
inversée. Les vitesses sont des estimations non calibrées, toujours marquées « est. » ou « * ».
Les limites : confusions camion / bus, véhicules collés fusionnés, scènes très
denses, et un modèle 5 classes encore expérimental. »

## 4. Plan de secours

| Si… | Alors… |
|---|---|
| le mot de passe est refusé ou le compte verrouillé (5 échecs) | `.venv\Scripts\python.exe tools\comptes_demo.py --reinitialiser`, puis relire `results\COMPTES_DEMO.txt` |
| l'interface ne s'ouvre pas | vidéos annotées de `results\demo_secours\`, puis captures de la vérification finale (§ 16 du rapport final) |
| l'analyse du parking est trop lente | **Arrêter**, puis montrer l'analyse pré-calculée dans l'Historique |
| le RAG répond « Index documentaire incompatible » ou « non construit » | se connecter en admin → **Indexation RAG** → **Construire / mettre à jour l'index**, ou `.venv\Scripts\python.exe -m src.rag build` |

## 5. Ce qu'il ne faut pas dire

- « Le système a détecté une infraction » : dire « une alerte potentielle, à
  vérifier par un humain ».
- « Le véhicule roulait à 16 km/h » : les km/h sont des estimations non
  calibrées, marquées « est. » ou « * ».
- « Le contresens est validé sur une vraie scène » : il ne l'est pas
  (séquence contrôlée).
- « Le comptage est validé par une vérité terrain » : la référence des vidéos
  de test a été relevée par un assistant d'IA ; elle est provisoire.
- « L'application est sécurisée contre tout accès » : le mot de passe protège
  l'interface ; les outils en ligne de commande et les fichiers du poste ne
  sont pas protégés.
