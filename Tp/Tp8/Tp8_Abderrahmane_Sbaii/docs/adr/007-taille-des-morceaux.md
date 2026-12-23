# ADR 007 : taille des morceaux pour la recherche RAG

Date : 23/12/2026 · Auteurs : Abderrahmane Sbaii

## Contexte
La recherche RAG découpe les documents du corpus avant de calculer leurs vecteurs. La taille des morceaux doit permettre de garder assez de contexte pour retrouver la bonne source, tout en restant assez précise et sans rendre l'index trop lourd.

## Options étudiées
1. Morceaux de 60 mots avec chevauchement de 15 : 55 morceaux ; hit@1 de 0,60 (9/15), hit@3 de 0,87 (13/15) ; index construit en 84 s. Cette option produit plus de morceaux et garde des passages plus courts, mais peut couper des réponses réparties sur plusieurs passages.
2. Morceaux de 150 mots avec chevauchement de 30 : 22 morceaux ; hit@1 de 0,67 (10/15), hit@3 de 0,87 (13/15) ; index construit en 61 s. Cette option donne plus de contexte par morceau et réduit le nombre de morceaux, mais peut mélanger plusieurs sujets et perdre en précision.

## Décision
Je retiens les morceaux de 150 mots avec un chevauchement de 30. Ils améliorent le hit@1 de 0,60 à 0,67 et prennent moins de temps à indexer (61 s contre 84 s). Le hit@3 est identique : 0,87 pour les deux configurations. La décision est donc surtout motivée par le meilleur hit@1, le nombre de morceaux plus faible et la durée d'indexation plus courte.

## Conséquences
Cette configuration facilite la récupération avec peu de contexte demandé et utilise moins de morceaux. Elle peut aussi rendre certains passages plus généraux ou mélanger plusieurs sujets, ce qui doit être surveillé. Il faudra continuer à mesurer le hit@1, le hit@3, les questions ratées et la qualité des passages rendus lors de changements futurs du corpus ou du modèle d'embedding.
