# ADR 005 : image Docker pour MaintAI

- Date : 09/12/2026
- Auteurs : Abderrahmane Sbaii (G1)
- Statut : Acceptée

## Contexte

MaintAI doit pouvoir être exécutée de façon reproductible et partagée, sans installer
manuellement ses bibliothèques sur chaque machine. L'API a besoin du modèle et l'interface
Streamlit doit pouvoir joindre l'API sur le réseau Docker.

## Options étudiées

1. **Exécution locale** : installer les dépendances dans un environnement Python et lancer
   l'API et l'interface séparément. Cette option est simple pour le développement, mais
   dépend de la configuration locale et nécessite de démarrer chaque processus.
2. **Docker et Docker Compose** : construire une image contenant le code et les dépendances,
   puis démarrer l'API et l'interface dans deux services reliés par Compose. Le modèle,
   les données et les secrets restent fournis à l'exécution.

## Décision

Retenir Docker Compose et une image `maintai:0.4.0` basée sur `python:3.11-slim`.
L'API écoute sur le port 8000 et l'interface sur le port 8501. Les répertoires `models/`
et `data/` sont montés en lecture seule; la clé API est chargée depuis `.env`, jamais
intégrée à l'image.

## Conséquences

- L'environnement et les versions de bibliothèques de l'application sont reproductibles.
- `docker compose up --build` démarre les services; l'interface contacte l'API via
  `http://api:8000`.
- Le modèle, les données et la clé doivent exister localement au démarrage.
- La construction nécessite Docker et le téléchargement initial de l'image de base et
  des dépendances.
