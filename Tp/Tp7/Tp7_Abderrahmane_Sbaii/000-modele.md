# ADR 006 : déploiement de MaintAI par image Docker et fichiers montés

Date : 16/12/2026 · Auteur : Abderrahmane Sbaii

## Contexte

MaintAI doit pouvoir être exécuté sur une machine de production distante sans installer Python ni le code source du dépôt. L'application doit néanmoins rester reproductible : l'image doit contenir des bibliothèques maîtrisées, tandis que le modèle entraîné, les données de référence et les clés API doivent arriver séparément au démarrage.

## Options étudiées

1. Déploiement Python direct : cette solution installe Python, les dépendances et le dépôt sur chaque serveur. Elle est simple à comprendre, mais elle dépend fortement de la configuration de la machine et rend les mises à jour plus difficiles à reproduire.
2. Image monolithique avec modèle intégré : cette option construit une image complète contenant le code, les bibliothèques et le modèle entraîné. Elle assure un paquet autonome, mais elle impose de reconstruire et de republier toute l'image dès qu'une donnée ou un modèle change.
3. Image Docker légère avec fichiers montés : cette solution embarque uniquement le code et les bibliothèques, puis monte séparément les dossiers `models/` et `data/` ainsi que le fichier d'environnement. Elle permet de mettre à jour l'application, le modèle et les données de manière indépendante.

## Décision

Abderrahmane Sbaii retient l'option 3 pour MaintAI. GitHub Actions construit et vérifie l'application, produit l'artefact `maintai-modele`, puis publie une image versionnée sur `ghcr.io/sbaii6/maintai` lorsque un tag Git `v*` est créé. Docker Compose récupère cette image sur la machine de production, monte les dossiers `models/` et `data/`, charge les paramètres depuis `.env` et lance les services `api` et `ui`.

## Conséquences

Cette architecture améliore la reproductibilité en séparant clairement le code, les bibliothèques, le modèle et les données. Elle permet aussi de mettre à jour le modèle ou les données sans reconstruire l'image applicative. Pour garantir un retour arrière cohérent, le tag de l'image dans `.env` doit être synchronisé avec l'ensemble d'artefacts compatible : modèle, données de référence et éventuelle nouvelle configuration, puis `docker compose up -d` doit être relancé.
