# ADR 000 : déploiement de MaintAI par image Docker et fichiers montés

Date : 16/12/2026 · Auteur : Issam Ariba

## Contexte

MaintAI est un prototype qui fournit une API de prédiction et qui doit être déployé de manière reproductible sur une seule machine. L'image doit contenir le code exécutable et ses dépendances, tandis que le modèle entraîné et les données de référence doivent pouvoir être promus ou remplacés indépendamment du code.

## Options étudiées

1. Déployer directement les fichiers Python sur le serveur : aucune construction d'image n'est nécessaire, mais les dépendances, versions et résultats peuvent varier d'une machine à l'autre.
2. Intégrer le code, le modèle entraîné et les données dans une seule image Docker : le déploiement devient reproductible, mais toute mise à jour du modèle exige de reconstruire et republier entièrement l'image.
3. Construire une image Docker contenant le code et les dépendances, puis monter séparément le modèle et les données depuis des répertoires du serveur : avantages de reproductibilité, mise à jour indépendante des artefacts et compatibilité simple avec Docker Compose.

## Décision

Retenir l'option 3.

GitHub Actions construit l'image, publie les versions taguées `v*` dans GitHub Container Registry et archive séparément le modèle ainsi que les données nécessaires. Docker Compose lance l'API à partir de cette image tout en montant les répertoires locaux `models/` et `data/`. Cette organisation correspond à un prototype destiné à une seule machine et limite les outils à maintenir.

## Conséquences

Cette décision facilite la reconstruction reproductible de l'environnement, la publication d'une image versionnée et l'échange du modèle sans modifier l'image applicative. Elle nécessite cependant de maintenir la compatibilité entre le tag de l'image, le modèle monté et les données de référence.

Le retour arrière doit donc remettre simultanément l'image précédente et les artefacts modèle/données compatibles. Il faut aussi surveiller le chargement du modèle, les dépendances entre versions, l'espace disque, les accès aux répertoires montés et la disponibilité de GitHub Container Registry.
