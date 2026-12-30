# ADR 008 : réponses et citations de l'assistant MaintAI

Date : 30/12/2026 · Auteurs : Abderrahmane Sbaii

## Contexte
L'assistant doit répondre à partir des documents de maintenance sans exposer les documents réservés
ni citer des sources fabriquées. Les réponses sont construites à partir de morceaux retrouvés par
similarité puis validées avant de quitter l'API.

## Options étudiées
1. Renvoyer les 3 morceaux les plus proches sans seuil : contexte complet, mais faux positifs possibles.
2. Filtrer avec `SCORE_MIN = 0.35` puis donner jusqu'à 3 morceaux : équilibre entre rappel et hors corpus.
3. Exiger un seul morceau strictement lié : consigne courte, mais rappel réduit sur les documents longs.

## Décision
Garder `k = 3`, `SCORE_MIN = 0.35`, les citations sous forme de noms de documents issus des morceaux
conservés et dédupliquer ces noms avec `dict.fromkeys(...)`. Si aucun morceau n'est assez proche ou
si aucune source vérifiable ne reste, répondre exactement
`Je ne trouve pas la réponse dans les documents.` avec `sources=[]`.

## Conséquences
- Le modèle reçoit au plus trois passages pertinents visibles pour son rôle.
- Les citations sont vérifiables contre les morceaux fournis, mais leur présence ne garantit pas seule
  la fidélité factuelle de toute la réponse.
- Les paramètres devront être mesurés à nouveau lorsque le corpus grandira.
