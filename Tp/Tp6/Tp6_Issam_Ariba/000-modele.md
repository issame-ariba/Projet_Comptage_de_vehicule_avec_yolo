# ADR 005 : Conteneurisation de MaintAI avec Docker

Date : 09/12/2026 · Auteurs : Issam Ariba (G1)

## Contexte

MaintAI doit pouvoir être exécuté dans un environnement reproductible, indépendamment de la configuration de la machine utilisée. Le projet nécessite également de séparer le code applicatif, les dépendances, le modèle de machine learning, les données et les secrets afin de faciliter le déploiement et la maintenance.

## Options étudiées

1. **Exécution locale sans Docker** :
   - Avantages : configuration simple au départ, accès direct aux fichiers locaux et débogage facile.
   - Inconvénients : dépendance à l'environnement Python de chaque machine, risques de conflits de versions et difficultés à reproduire le déploiement.

2. **Conteneurisation avec Docker et Docker Compose** :
   - Avantages : environnement reproductible, dépendances maîtrisées, séparation des services API et interface, gestion des volumes et des variables d'environnement.
   - Inconvénients : nécessité d'installer Docker, configuration des ports et des volumes, consommation de ressources supplémentaires.

## Décision

Nous avons choisi Docker pour construire une image `maintai:0.4.0` basée sur `python:3.11-slim`, et Docker Compose pour orchestrer les services API et interface Streamlit. Ce choix permet de garantir un environnement d'exécution reproductible tout en conservant le modèle, les données et la clé API à l'extérieur de l'image.

## Conséquences

Cette décision facilite le déploiement, la maintenance et la reproduction de l'environnement sur différentes machines. Elle permet également de mettre à jour le code sans réinstaller systématiquement toutes les dépendances grâce au cache Docker. En contrepartie, il faut surveiller la configuration des volumes, les ports réseau, les variables d'environnement et la disponibilité des ressources Docker.
