# ADR 009 : le seuil d'alerte choisi par le coût

Date : 30/12/2026 · Auteurs : Issam Ariba (G1)

## Contexte
Le chef d'atelier trouve qu'il y a trop de pannes imprévues. Le seuil 0,3 avait été choisi « à l'œil » (ADR 004),
alors que les deux erreurs ne coûtent pas pareil : une panne ratée 10 000 DH, une fausse alerte 1 500 DH.

## Options étudiées
Mesures sur le jeu de test (1 000 relevés, 136 pannes), `python -m maintai.evaluation`.

| Option | Seuil | Alertes | Pannes ratées | Fausses alertes | Rappel | Précision | F1 | Coût (DH) |
|---|---|---|---|---|---|---|---|---|
| 1. Garder le seuil actuel | 0,30 | 164 | 34 | 62 | 0,750 | 0,622 | 0,680 | 433 000 |
| 2. Le meilleur F1 | 0,35 | 151 | 38 | 53 | 0,721 | 0,649 | 0,683 | 459 500 |
| 3. Le moins cher | 0,15 | 238 | 17 | 119 | 0,875 | 0,500 | 0,636 | 348 500 |

1. **0,30** : moins d'alertes, mais une panne sur quatre passe inaperçue.
2. **0,35** : meilleur compromis pour le F1, mais le F1 compte les deux erreurs comme si elles coûtaient pareil.
3. **0,15** : le coût le plus bas, au prix d'une alerte sur deux qui est fausse.

## Décision
Seuil **0,15** (`MAINTAI_THRESHOLD` dans `maintai/config.py`) : c'est le moins cher avec les coûts de l'atelier.
Il est proche du seuil théorique 1 500 / (1 500 + 10 000) = 0,13.

## Conséquences
Pour 1 000 relevés, par rapport au seuil 0,3 :
- 238 alertes au lieu de 164 (74 visites de contrôle de plus) ;
- 17 pannes encore ratées au lieu de 34 ;
- 84 500 DH économisés.

À surveiller :
- une alerte sur deux est fausse : l'équipe peut finir par les ignorer, il faut suivre ce taux ;
- les coûts sont des hypothèses : s'ils changent, relancer `python -m maintai.evaluation` ;
- le seuil est choisi sur le jeu de test, et les données sont synthétiques : le coût annoncé est optimiste
  et doit être revérifié sur des relevés réels.
