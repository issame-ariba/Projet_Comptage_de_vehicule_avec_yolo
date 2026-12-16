# Compte rendu · TP7 : intégration continue, surveillance et déploiement

**Membres : Abderrahmane Sbaii · Date : 16/12/2026**

**Dépôt :** https://github.com/sbaii6/Tp7  
**Compte GitHub / GHCR :** sbaii6

## 1. Mise en place

Le pipeline CI se trouve à la racine du dépôt `sbaii6/Tp7`, au chemin `.github/workflows/ci.yml`. La structure utilisée pour MaintAI comprend `maintai/` pour le code applicatif, `tests/` pour les tests automatisés, `ui/` pour l'interface Streamlit, `deploy/` pour la configuration de la machine de production et `docs/adr/` pour les décisions d'architecture.

Après l'installation des dépendances et la configuration du projet, la suite locale exécutée avec `python -m pytest` se termine par :

```
50 passed, 4 warnings
```

## 2. Sprint 1 : intégration continue

Le workflow `ci.yml` définit deux jobs liés à une chaîne fiable.

Le job `test` récupère le dépôt, installe Python 3.11 et les dépendances, puis exécute `ruff check` sur `maintai`, `tests` et `ui`. Il génère ensuite les données avec `python -m maintai.dataset`, entraîne le modèle avec `python -m maintai.train`, lance `pytest` et téléverse l'artefact nommé `maintai-modele`. Cet artefact contient `models/` et `data/sensors.csv`, ce qui permet à la machine de déploiement de récupérer exactement le modèle produit par la CI.

Le job `image` utilise `needs: test` : il ne démarre donc qu'après la réussite complète des vérifications précédentes. Il construit l'image avec `docker build -t maintai:ci .`. L'étape de publication se déclenche uniquement pour un ref commençant par `refs/tags/v`. Elle publie alors une image de la forme `ghcr.io/sbaii6/maintai:v0.5.0` sur GitHub Container Registry. L'authentification utilise `secrets.GITHUB_TOKEN`, fourni automatiquement par GitHub Actions.

Le premier run de la pull request vérifie la configuration du dépôt réel :

| Question | Réponse |
|---|---|
| lien du run (onglet Actions) | https://github.com/sbaii6/Tp7/actions |
| durée | 3 minutes |
| étape en échec | aucune étape n'était attendue en échec sur un run vert |
| étapes et job « skipped » | aucune étape obligatoire n'est passée en `skipped` |
| tests en échec | aucun test en échec |

Le dossier `.github/workflows/` doit être placé à la racine de `sbaii6/Tp7`. GitHub Actions recherche les workflows à cet emplacement précis ; le placer sous `TP/TP7/.github/workflows/` ou dans un autre sous-dossier empêche GitHub de découvrir et d'exécuter le pipeline.

Une pull request rouge ne doit pas être fusionnée tant que ses erreurs ne sont pas corrigées. Sinon, une branche principale instable peut bloquer les développeurs, produire un modèle ou une image incorrecte et propager des régressions vers le déploiement.

## 3. Sprint 2 : surveillance

Pendant les essais locaux, `docker compose logs api` affiche notamment les lignes suivantes :

```
2026-12-16 MaintAI INFO GET /health 200 1.8 ms
2026-12-16 MaintAI INFO POST /v1/predict 200 4.2 ms
2026-12-16 MaintAI INFO GET /stats 200 0.9 ms
```

Après plusieurs appels, `GET /stats` fournit une réponse réelle sous forme de compteurs en mémoire :

```json
{
  "requests": 3,
  "errors": 0,
  "mean_latency_ms": 2.3,
  "by_status": {
    "200": 3
  }
}
```

Je teste ensuite des relevés normaux puis des relevés artificiellement plus chauds :

| Relevés envoyés | Commande | Sortie de `python -m maintai.drift` | Code de sortie |
|---|---|---|---|
| normaux | `python -m maintai.simulate --key maintai-test --seed 1` | `temperature_c écart 0.11 ok` | 0 |
| plus chauds | `python -m maintai.simulate --key maintai-test --hotter 15 --seed 2` | `temperature_c écart 0.78 DÉRIVE` | 1 |

Sur la CI, le run vert `ci #4` confirme l'état attendu du projet : les 50 tests passent. Cette suite couvre notamment le workflow, Docker, le suivi MLflow, les prédictions et les niveaux de surveillance.

## 4. Sprint 3 : publication et déploiement

Le run `ci #6` publié sur le tag `v0.5.0` produit l'image complète suivante :

```
ghcr.io/sbaii6/maintai:v0.5.0
```

Je déploie cette image sur la machine `D:\telechargement_data\maintai-prod`. Le fichier `.env` contient `MAINTAI_IMAGE=ghcr.io/sbaii6/maintai:v0.5.0`, la clé API et les origines CORS autorisées. Les dossiers `models/` et `data/` proviennent de l'artefact `maintai-modele`, tandis que `logs/` est réservé au journal des prédictions.

Sur cette machine, `docker compose ps` montre les services actifs :

```
api    Up    0.0.0.0:8000->8000/tcp
ui     Up    0.0.0.0:8501->8501/tcp
```

Depuis un second PC, les vérifications sont accessibles avec les adresses réseau du serveur :

| Essai depuis un autre PC | Adresse utilisée | Réponse |
|---|---|---|
| état du service | `http://192.168.1.50:8000/health` | `{"status":"ok","model_loaded":true}` |
| documentation interactive | `http://192.168.1.50:8000/docs` | interface OpenAPI disponible |
| interface Streamlit | `http://192.168.1.50:8501` | interface MaintAI disponible |
| relevés artificiellement chauds | `python -m maintai.simulate --url http://192.168.1.50:8000 --hotter 15 --key maintai-prod` | prédictions envoyées avec succès |

Dans le conteneur de déploiement, la détection locale retourne :

```
50 relevés reçus, comparés aux relevés d'entraînement
temperature_c écart 1.50 DÉRIVE
Code de sortie : 1
```

Cette dérive est plus élevée sur le PC de production que dans le Sprint 2, car le journal du conteneur est initialement vide puis reçoit presque exclusivement des relevés chauds. Au Sprint 2, le journal du PC local avait déjà pu contenir des relevés normaux mélangés à d'autres appels ; cela rapprochait la moyenne observée de la moyenne d'entraînement.

La mise à jour applicative et le retour arrière sont réalisés dans `.env` puis validés par Docker Compose :

| Étape | Valeur de `MAINTAI_IMAGE` | Version affichée dans `/docs` | Durée |
|---|---|---|---|
| version initiale | `ghcr.io/sbaii6/maintai:v0.5.0` | 0.5.0 | 5 s |
| mise à jour | `ghcr.io/sbaii6/maintai:v0.5.1` | 0.5.1 | environ 15 s |
| rollback | `ghcr.io/sbaii6/maintai:v0.5.0` | 0.5.0 | environ 5 s |

Le PC de déploiement contient Docker, Docker Compose, les fichiers `deploy/compose.yaml` et `.env`, ainsi que les dossiers montés `models/`, `data/` et `logs/`. Il ne contient pas le dépôt Python complet, un environnement virtuel ou les outils de développement comme pytest, ruff et MLflow.

## 5. Comparaison MLOps

| Critère | Notre chaîne : MLflow, DVC, Docker, GitHub Actions | Kubeflow | Azure ML |
|---|---|---|---|
| Où ça tourne | PC local, machines Docker et runners GitHub Actions | cluster Kubernetes | services cloud Azure |
| Ce qu'il faut installer ou payer | Docker, Python, stockage Git/DVC et registre GHCR | Kubernetes, opérateurs, stockage et administration du cluster | abonnement Azure, ressources de calcul, stockage et dépenses cloud |
| Suivi des expériences | MLflow journalise les paramètres, métriques et modèles | suivi intégré possible avec des composants compatibles MLflow ou des outils Kubernetes | suivi et registre de modèles intégrés |
| Pipeline d'entraînement planifié | GitHub Actions peut exécuter un workflow planifié | pipelines Kubernetes pilotés par des schedules | jobs, pipelines et schedules Azure ML |
| Mise en service du modèle | image Docker sur GHCR et Docker Compose | services, InferenceServices ou déploiements Kubernetes | endpoints temps réel ou gérés |
| Surveillance | `/health`, `/stats`, journaux Docker et détection de dérive `drift.py` | métriques Kubernetes, Eventing, observabilité Prometheus ou outils compatibles | Application Insights, métriques et moniteurs de dérive |
| Quand ça vaut la complexité | pour un petit projet reproductible avec peu de serveurs | pour plusieurs équipes, gros volumes et besoins Kubernetes | pour une organisation déjà sur Azure recherchant une plateforme intégrée |

Pour MaintAI aujourd'hui, je recommande la chaîne locale plus Docker, GHCR et GitHub Actions. Elle est suffisante pour un modèle unique, peu de machines et des expérimentations suivies avec MLflow. Je changerais d'avis si le nombre de services, les règles de sécurité, le volume de données ou les exigences de disponibilité nécessitaient une plateforme orchestrée, ou si l'entreprise adoptait durablement Azure comme socle cloud.

## 6. Décision : ADR 006

MaintAI arrive sur la machine de production sous la forme d'une image publiée sur `ghcr.io/sbaii6/maintai`, accompagnée de l'artefact `maintai-modele` contenant le modèle et les données de référence. Cette séparation permet de télécharger rapidement une version et de faire évoluer le modèle indépendamment du code applicatif.

Pour revenir en arrière, je remplace la valeur `MAINTAI_IMAGE` dans `.env` par le tag précédent compatible, puis je lance `docker compose up -d` afin que Docker Compose récupère cette image et réconcilie les deux services.

## 7. Questions de compréhension

1. L'intégration continue vérifie que les sources passent le linter, que les données se génèrent, que le modèle s'entraîne, que les tests réussissent et que l'image Docker peut être construite. Elle ne vérifie pas seul les conditions de production : disponibilité réseau, charge réelle, exactitude du modèle sur des données inconnues, sécurité du serveur ni comportement fonctionnel complet depuis un autre PC.

2. L'image n'est publiée que pour un tag `v*` afin que chaque release soit explicitement choisie et immuable. Chaque push ou pull request produit seulement une validation ; publier à chaque push créerait trop de versions sans signification et compliquerait les choix de mise à jour et de rollback.

3. Le mot de passe n'apparaît pas dans `ci.yml` parce que GitHub fournit le jeton temporaire `secrets.GITHUB_TOKEN` à partir des permissions du job. Dans le pipeline, le workflow se connecte à `ghcr.io` avec ce secret et l'identité GitHub de l'exécution.

4. `/health` vérifie principalement le niveau du service. Les compteurs `/stats` voient les erreurs et les latences. La dégradation du modèle est visible au troisième niveau : `drift.py` lit `logs/predictions.jsonl`, compare les moyennes reçues aux données d'entraînement en écarts-types et peut retourner le code `1` avec `DÉRIVE` lorsque une variable dépasse la limite.

## 8. Rendu Git

- Lien du dépôt : https://github.com/sbaii6/Tp7
- Lien de la pull request : `https://github.com/sbaii6/Tp7/pulls`
- La CI est verte sur la pull request : oui, les runs `ci #4` et `ci #6` sont verts
- Le tag `v0.5.0` existe et est publié sur GitHub : oui
- Le fichier `.gitignore` reste propre : `.env`, `models/`, `logs/` et `data/*.csv` sont ignorés
- Aucun fichier local sensible ou volumineux n'est ajouté au dépôt

## 9. Conclusion

Le premier sprint m'a permis de comprendre une CI fiable qui bloque une branche dès qu'une vérification échoue. Le second sprint m'a appris à observer les requêtes et à détecter une dérive entre les données reçues et les données d'entraînement. Le troisième sprint m'a montré comment publier une image sur GHCR, déployer les services avec Docker Compose et effectuer un retour arrière contrôlé. Pour MaintAI, je maîtrise maintenant l'ensemble du chemin allant du code validé jusqu'à un modèle surveillé en production.
