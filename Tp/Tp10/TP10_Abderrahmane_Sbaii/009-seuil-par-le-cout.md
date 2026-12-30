# ADR 009 : choisir le seuil d'alerte par le coût

**Date :** 30/12/2026 · **Auteur :** Abderrahmane Sbaii (5IIR G1) · **Statut :** proposé

## Contexte

MaintAI donne une probabilité de panne ; le seuil décide à partir de quand on alerte. Le seuil actuel est 0,30.
Les deux erreurs n'ont pas le même prix :

- panne ratée (faux négatif) : **10 000 DH** ;
- fausse alerte (faux positif) : **1 500 DH**.

## Options étudiées

Jeu de test : 1 000 relevés, 136 pannes. Commande :
`python evaluation.py --data data/sensors.csv --model models/model.joblib`

| Option | Seuil | Alertes | Pannes ratées | Fausses alertes | Rappel | Précision | F1 | Coût (DH) |
|---|---|---|---|---|---|---|---|---|
| Garder l'actuel | 0,30 | 164 | 34 | 62 | 0,750 | 0,622 | 0,680 | 433 000 |
| Meilleur F1 | 0,35 | 151 | 38 | 53 | 0,721 | 0,649 | 0,683 | 459 500 |
| **Moins cher** | **0,15** | 238 | 17 | 119 | 0,875 | 0,500 | 0,636 | **348 500** |

## Décision

Retenir le seuil **0,15**.

- C'est le moins cher des seuils testés (de 0,05 à 0,95 par pas de 0,05) : 17 × 10 000 + 119 × 1 500 = 348 500 DH.
- Il économise **84 500 DH** pour 1 000 relevés par rapport à 0,30.
- Il est proche du seuil théorique 1 500 / (1 500 + 10 000) = **0,13**, valable si les probabilités sont bien calibrées.
- Le meilleur F1 (0,35) n'est pas retenu : le F1 traite les deux erreurs comme si elles coûtaient pareil.

## Conséquences

Pour 1 000 relevés, par rapport à 0,30 :

- 74 alertes de plus (238 au lieu de 164), donc plus de visites de contrôle ;
- 17 pannes de moins qui passent inaperçues (17 ratées au lieu de 34) ;
- une alerte sur deux est fausse : risque que l'équipe finisse par les ignorer, à suivre.

Limites :

- les coûts sont des hypothèses : s'ils changent, refaire la mesure ;
- le seuil est choisi sur le jeu de test lui-même, le coût annoncé est donc optimiste ;
- à revérifier sur des relevés réels et un jeu de validation séparé.

La décision n'est pas encore appliquée au service : il reste à régler le seuil du projet à 0,15.
