# Ticket de sortie · Séance 9

**Nom :** KENZA ELAIATI — CHAIMAA HADDAD  
**Groupe :** Binôme  

1. **Que vérifie l’intégration continue, et que ne vérifie-t-elle pas ?**
   L’intégration continue vérifie le style (`ruff`), le fonctionnement de la génération de données et de l’entraînement, les 50 tests automatisés (`pytest`) et que l’image Docker se construit (`docker build`). Elle ne vérifie pas le comportement réel en production, la dérive des données reçues par les capteurs, ni la connectivité réseau sur la machine de déploiement.

2. **Pourquoi l’image n’est-elle publiée que pour un tag `v*` ?**
   Pour ne publier sur le registre (`ghcr.io`) que des versions officielles, stables et validées, et éviter d’encombrer le registre avec des images intermédiaires à chaque commit de travail ou pull request.

3. **`/health` répond « ok ». Les prédictions sont-elles forcément bonnes ? Pourquoi ?**
   Non. `/health` vérifie seulement que l’API répond et que le modèle est chargé (`model_loaded: true`), pas que les données envoyées correspondent à la distribution d’entraînement ni que les prédictions sont justes. En cas de dérive des données, le modèle peut se tromper silencieusement.

4. **Qu’est-ce qui reste flou pour vous ?**
   Rien de bloquant ; le pipeline CI/CD, la surveillance (`/stats`, journaux, `drift`) et le déploiement par tag sont clairs.
