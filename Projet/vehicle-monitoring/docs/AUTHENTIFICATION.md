# Authentification et rôles

*Ajouté le 29/12/2026 (membre 4). Code : `src/auth.py` (logique, sans Tk),
`src/ui_login.py` (page de connexion), `src/ui_users.py` (page Utilisateurs,
titre « User Management »),
contrôles dans `src/interface.py`, `src/interface_xai.py`, `src/ui_settings.py`.
Tests : `tests/test_auth.py`, `tests/test_auth_interface.py`.*

## 1. Parcours

1. `.venv\Scripts\python.exe -m src.main` ouvre d'abord la **page de
   connexion** (identifiant, mot de passe, bouton œil pour afficher ou masquer
   le mot de passe, touche Entrée). Présentation : § 7.
2. Si la connexion réussit, le tableau de bord s'ouvre. Le panneau latéral
   affiche « Connecté : … », le rôle et un bouton **Se déconnecter**.
3. **Se déconnecter** ferme la session et revient à la page de connexion. Si
   une analyse est en cours, une confirmation est demandée et l'analyse est
   arrêtée. Fermer la fenêtre de connexion quitte l'application.

## 2. Rôles et permissions

| Permission | Administrateur | Opérateur |
|---|:-:|:-:|
| Lancer, arrêter et revoir des analyses vidéo (Supervision) | oui | oui |
| Tableau de bord et résultats | oui | oui |
| Infractions et événements : consulter, marquer confirmé / rejeté / à vérifier | oui | oui |
| Explicabilité | oui | oui |
| Assistant RAG : poser une question | oui | oui |
| Historique | oui | oui |
| Exports CSV et rapport PDF | oui | oui |
| Page **Paramètres** (affichage des vitesses, modèle, scènes, calibration) | oui | **non** |
| Charger un fichier de configuration quelconque (« Choisir… ») | oui | **non** (scènes du catalogue seulement) |
| Page **Indexation RAG** (documents indexés, reconstruire l'index) | oui | **non** (page absente ; l'assistant n'affiche que l'état de l'index) |
| Page **Utilisateurs** (créer, modifier, désactiver des comptes) | oui | **non** |

Pour un opérateur, les pages interdites n'apparaissent pas dans le menu ; la
page Utilisateurs n'est même pas construite, et les boutons réservés sont
grisés. **Protection contre l'accès direct** : chaque action sensible
revérifie la permission auprès d'`AuthService.require`, qui relit le compte en
base. Cela vaut même si la fonction est appelée sans passer par le menu (onglet
sélectionné directement, `show_page("settings")`, `choose_config()`,
`save_model()`, `build_index()`…). La réponse est alors « Accès refusé : le
rôle Opérateur ne permet pas de … », et une ligne `access_denied` est écrite
dans le journal.

## 3. Stockage et sécurité

- **Base** : `results/auth.db` (SQLite), distincte de l'historique des
  analyses. `results/` est ignoré par Git.
- **Mots de passe** : hachés en **Argon2id** (`argon2-cffi`, paramètres par
  défaut m = 64 Mio, t = 3, p = 4), jamais stockés en clair. Le hash est
  re-calculé si les paramètres changent. La liste des comptes affichée ne
  contient jamais le hash.
- **Politique** : au moins 10 caractères, une lettre et un chiffre, sans
  l'identifiant.
- **Connexion** :
  - un identifiant inconnu et un mauvais mot de passe donnent le même message
    (« Identifiant ou mot de passe incorrect. ») et prennent le même temps, car
    un hash factice est vérifié : on ne peut pas deviner quels comptes existent ;
  - « compte désactivé » n'est affiché qu'après un mot de passe correct ;
  - après 5 échecs consécutifs, le compte est **verrouillé 5 minutes**, même
    avec le bon mot de passe. La page User Management affiche alors le badge
    « Verrouillé ». Le verrou se lève seul à l'expiration, ou quand un
    administrateur réactive le compte. Un identifiant inconnu ne verrouille
    rien.
- **Nom complet** (`auth.check_full_name`) : espaces superflus retirés,
  au plus 80 caractères, aucun caractère de contrôle. Ces règles valent pour
  tous les appels. Le nom n'est **obligatoire** qu'avec
  `require_full_name=True` : c'est le cas de la page User Management.
  Sans cet argument, un nom vide reste accepté, pour la compatibilité avec
  les anciens appels (outils, tests).
- **Session** :
  - jeton aléatoire connu du service ; une session fabriquée à la main est
    refusée ;
  - expiration après **30 min d'inactivité** (clavier / souris), jamais
    pendant une analyse en cours ;
  - un compte désactivé ou dont le rôle change perd ses droits immédiatement :
    sa session est fermée, avec un message, et l'utilisateur revient à la
    connexion.
- **Journal** (table `auth_log`, visible dans la page Utilisateurs) :
  connexions, échecs, refus d'accès, déconnexions, créations et modifications
  de comptes.
- **Contrôles de gestion** :
  - identifiant unique : 3 à 32 caractères (minuscules, chiffres, `.`, `_`,
    `-`), commençant par une lettre ; il ne change plus après la création ;
  - confirmation du mot de passe ;
  - on ne peut ni désactiver son propre compte ni changer son propre rôle ;
  - il reste toujours au moins un administrateur actif.

## 4. Comptes de démonstration

Au premier lancement, si la base des comptes est vide, deux comptes sont créés
avec des **mots de passe aléatoires** :

| Identifiant | Rôle |
|---|---|
| `admin` | Administrateur |
| `operateur` | Opérateur |

Les mots de passe sont écrits **uniquement** dans le fichier de démonstration
`results/COMPTES_DEMO.txt` (non versionné). Ils ne figurent ni dans le code
source, ni dans la base (seulement leur hash), ni dans ce document.

```powershell
.venv\Scripts\python.exe tools\comptes_demo.py                  # crée les 2 comptes si la base est vide
.venv\Scripts\python.exe tools\comptes_demo.py --liste          # liste les comptes (sans mot de passe)
.venv\Scripts\python.exe tools\comptes_demo.py --reinitialiser  # nouveaux mots de passe pour admin et operateur
```

`--reinitialiser` sert aussi si le fichier est perdu ou si un compte de démo a
été désactivé ou verrouillé. Les autres comptes ne sont pas modifiés.

## 5. Tester les deux utilisateurs (procédure manuelle)

1. `cd C:\Projet_Comptage_de_vehicule_avec_yolo\Projet\vehicle-monitoring`
2. `.venv\Scripts\python.exe -m src.main`
3. Ouvrir `results\COMPTES_DEMO.txt` pour lire les mots de passe.
4. **Mauvais mot de passe** : `admin` / `faux` → « Identifiant ou mot de
   passe incorrect. ».
5. **Opérateur** : `operateur` + son mot de passe :
   - le menu ne montre ni Paramètres, ni Indexation RAG, ni Utilisateurs ;
   - « Choisir… » (configuration) est grisé ; l'Assistant RAG indique
     « demandez à un administrateur » si l'index manque ;
   - lancer une analyse sur la scène « Parking », consulter les infractions,
     l'explicabilité, le RAG, l'historique, exporter un CSV ;
   - **Se déconnecter**.
6. **Administrateur** : `admin` + son mot de passe :
   - le menu montre tout ;
   - page **Utilisateurs** (« User Management ») : **+ Ajouter un
     utilisateur**, remplir Nom complet, Identifiant (par ex. `agent.test`),
     Mot de passe, Confirmer, Rôle (Administrateur ou Opérateur), puis
     **Créer le compte** ; la ligne apparaît dans le tableau ;
   - **Modifier** sur cette ligne : changer le nom, le rôle ou le mot de
     passe ; puis **Désactiver** (le badge passe à « Désactivé », le bouton
     devient « Réactiver ») ;
   - le bouton **Désactiver** de sa propre ligne est grisé, et le rôle de son
     propre compte n'est pas modifiable (refus aussi dans `AuthService`) ;
   - **Se déconnecter**.
7. Se connecter avec le compte désactivé → « Ce compte est désactivé.
   Contactez un administrateur. ».

## 6. Limites

- L'authentification protège l'**application graphique**. Les outils en ligne
  de commande (`--headless`, `tools/*.py`, `python -m src.rag`) et l'import
  direct de `TrafficApp` sans session (utilisé par les tests) ne demandent pas
  de mot de passe. Toute personne qui peut exécuter Python sur ce poste peut
  aussi lire ou modifier les fichiers du projet : ce n'est pas une barrière de
  sécurité pour un poste partagé.
- `results/auth.db` n'est pas chiffrée. Les hashes Argon2id résistent à une
  attaque par dictionnaire, mais il faut protéger le fichier comme un secret.
- Les comptes sont locaux au poste : pas d'annuaire (LDAP), pas de double
  facteur, pas de récupération de mot de passe par e-mail. Un mot de passe
  oublié est réinitialisé par un administrateur (page Utilisateurs) ou par
  `tools/comptes_demo.py --reinitialiser` pour les comptes de démo.

## 7. Page de connexion et page « User Management » (refonte du 29/12/2026)

**Page de connexion** (`src/ui_login.py`) :

- arrière-plan local `assets/login/background.jpg` : une vraie image de la
  vidéo E18 Lysaker (domaine public), annotée par le système (boîtes YOLO,
  identifiants ByteTrack, ligne de comptage). Origine et limites :
  `assets/login/CREDITS.md`. Aucune ressource n'est téléchargée ;
- l'image couvre toute la fenêtre sans déformation (recadrage au centre),
  sous un voile sombre plus dense à gauche ;
- zone gauche : « AI TRAFFIC MONITORING SYSTEM », sous-titre, description et
  quatre fonctions (YOLO Detection, Vehicle Tracking, Traffic Analytics,
  Violation Monitoring) ;
- zone droite : carte translucide sur fond flouté (« Welcome Back »), champs
  avec icônes, bouton œil, bouton **Se connecter** ; pendant la vérification
  le bouton affiche « Connexion en cours… » ;
- erreur affichée dans la carte (bordures des champs en rouge), sans boîte de
  dialogue ;
- mise en page recalculée quand la fenêtre change de taille (minimum
  1000 × 640). Tests à 1000 × 640, 1280 × 720, 1366 × 768, 1600 × 900,
  1920 × 1080 et 2560 × 1440 ;
- si l'image manque, un fond uni est affiché et la connexion fonctionne.

**Page « User Management »** (`src/ui_users.py`, administrateur seulement) :

- compteurs (comptes, actifs, administrateurs actifs, opérateurs actifs) ;
- tableau Nom complet | Identifiant | Rôle | Statut | Actions, avec des
  badges de rôle et de statut (Actif, Désactivé, Verrouillé) et les boutons
  **Modifier** et **Désactiver / Réactiver** ;
- **+ Ajouter un utilisateur** ouvre un formulaire : Nom complet,
  Identifiant, Mot de passe, Confirmer le mot de passe, Rôle. Le rôle par
  défaut est Opérateur. Les erreurs (nom manquant, confirmation différente,
  mot de passe trop faible, identifiant déjà pris) s'affichent dans le
  formulaire, qui reste ouvert ;
- après chaque opération, le tableau, les compteurs et le journal sont relus
  dans la base, et un bandeau confirme le résultat ;
- aucun mot de passe ni hash n'est affiché : `AuthStore.list_users` ne
  renvoie pas la colonne `password_hash`.

Les règles restent dans `AuthService`. Chaque action est revérifiée en base :
permission `users.manage`, pas de désactivation ni de changement de rôle de
son propre compte, au moins un administrateur actif. Griser un bouton n'est
qu'une aide visuelle. Le test
`test_operateur_ne_peut_pas_gerer_les_comptes` construit la page de force
pour un opérateur : chaque action y est refusée.
