# ADR 003 : MLflow + Docker + GitHub Actions plutôt que Kubeflow ou Azure ML

**Date.** 31/12/2026. **Statut.** Accepté.

**Contexte.** Le TP7 demande de comparer notre chaîne (MLflow pour les entraînements, Docker
Compose pour les services, GitHub Actions pour l'intégration continue) à une plateforme MLOps
complète. Le projet est développé et démontré sur un seul PC Windows. Un seul modèle est
réentraîné, rarement (fine-tuning YOLO). Le budget cloud est nul.

**Comparaison.**

| Besoin du projet | MLflow + Docker + GitHub Actions (choisi) | Kubeflow | Azure ML |
|---|---|---|---|
| Où ça tourne | Le PC du projet ; la CI sur les machines de GitHub | Un cluster Kubernetes à installer et maintenir | Le cloud Azure (abonnement, espace de travail) |
| Suivi des entraînements | MLflow : paramètres, métriques, modèle, empreinte des données | Kubeflow Pipelines + un suivi à ajouter (souvent MLflow) | Intégré (jobs, métriques, registre de modèles) |
| Données versionnées | DVC (reçus `.dvc` dans Git) | À ajouter | Data assets versionnés |
| Pipeline d'entraînement | Un script (`tools/entrainer_mlflow.py`), lancé à la main ou par `docker compose run train` | Pipeline en étapes, chacune dans un conteneur | Pipelines et composants |
| GPU | Celui du PC (partagé avec un autre projet) | Nœuds GPU du cluster | Machines GPU à la demande, payantes |
| Service du modèle | API FastAPI dans l'image Docker | KServe | Points de terminaison gérés |
| Lancement reproductible | `docker compose up`, image publiée sur ghcr.io pour les tags `v*` | Manifestes Kubernetes | Environnements et images Azure |
| Coût | Gratuit (dépôt public, PC existant) | Gratuit mais un cluster à faire tourner | Payant à l'usage |
| Effort pour un étudiant | Faible : 3 outils connus des TP | Élevé : Kubernetes, Istio, opérateurs | Moyen : portail et SDK Azure, compte requis |
| Hors ligne | Oui (sauf la CI) | Selon le cluster | Non |

**Décision.** Garder MLflow + Docker + GitHub Actions.

**Raisons.**
- Un seul modèle, peu d'entraînements, un seul poste : un orchestrateur de pipelines n'apporte
  rien qu'un script suivi par MLflow ne fasse déjà.
- Tout tourne hors ligne sur la machine de démonstration ; Azure ML demande un abonnement et du
  réseau, Kubeflow un cluster.
- Les trois outils sont ceux des TP : le professeur et l'équipe savent les lire.

**Conséquences.**
- Pas de planification automatique des réentraînements ni de montée en charge : à revoir si
  plusieurs caméras ou plusieurs modèles arrivent.
- Le registre de modèles se limite à MLflow et aux reçus DVC (`models/*.dvc`).
- Passer à Azure ML resterait simple : le script d'entraînement journalise déjà avec MLflow, qu'Azure
  ML lit nativement. Kubeflow demanderait de découper l'entraînement en composants.

**Ce qui n'a pas été essayé.** Ni Kubeflow ni Azure ML n'ont été installés ou utilisés. Cette
comparaison vient de leur documentation, pas d'une mesure.
