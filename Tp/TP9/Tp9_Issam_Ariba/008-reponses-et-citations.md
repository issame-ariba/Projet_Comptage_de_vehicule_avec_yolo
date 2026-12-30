# ADR 008 : réponses et citations de l'assistant

Date : 30/12/2026 · Auteurs : Issam Ariba

## Contexte
L'assistant répond aux techniciens à partir de 18 documents et doit toujours dire d'où vient la réponse.
Le modèle (`qwen2.5:1.5b`, sans carte graphique) peut inventer, mélanger deux passages ou obéir à un texte lu.

## Options étudiées
1. Donner au LLM les k meilleurs morceaux sans seuil : simple, mais il est appelé même pour une question sans rapport.
2. Seuil haut (0,45) : écarte plus de questions hors sujet, mais perd de bonnes questions (cosinus 0,414 et 0,435).
3. Seuil bas (0,35) et abandon explicite : le seuil écarte le hors-sujet, la consigne et la vérification font le reste.
4. Citations libres dans le texte, ou champ `sources` imposé par le schéma JSON : seul le second se vérifie par le code.

## Décision
- **k = 3** morceaux de 150 mots (ADR 007). Mesuré : hit@3 = 13/15.
- **SCORE_MIN = 0,35**, sous la plus faible bonne question (0,414).
- **Citations** : champ obligatoire `sources` (noms de fichiers) ; une source non donnée au modèle est retirée, les doublons aussi.
- **Rien de pertinent**, JSON invalide, ou aucune source restante : réponse exacte « Je ne trouve pas la réponse dans les documents. », `sources = []`. Sans morceau au-dessus du seuil, le LLM n'est pas appelé.

## Mesures (30/12/2026, `traces/11_mesure_20_questions.log`, jugées à la main)

| Questions | Justes | Fausses mais citées | « Je ne trouve pas » |
|---|---|---|---|
| 15 du corpus | 11 | 2 (moteur brûlant, chiffons) | 2 abandons (pression d'air, courroie C1) |
| 5 hors corpus | 4 (= « Je ne trouve pas ») | 1 (batterie) | 0 à tort (les 4 attendus sont comptés justes) |

Cosinus du meilleur morceau : corpus de 0,414 à 0,734 ; hors corpus 0,616 (couple de serrage), 0,491 (batterie),
0,395 (prix du roulement), 0,341 (directeur), 0,198 (capitale du Maroc). Les deux familles se chevauchent : aucun seuil ne les sépare.
Temps : 6 à 11 s par réponse, 3 s quand le LLM n'est pas appelé.

Réserves : la réponse « vibration » est comptée juste bien qu'elle omette « dans l'heure » ; « chariot élévateur »
est juste mais cite `organisation_maintenance.md` au lieu du manuel.

## Conséquences
- La vérification garantit que la source a été lue par le modèle, pas que la phrase est vraie : le technicien doit ouvrir le document cité.
- La réponse fausse sur le moteur brûlant (« ne doit pas être arrêté ») est dangereuse : l'assistant reste une aide, jamais une autorisation d'agir.
- « Chiffons » : le découpage sépare « fût rouge » de la phrase sur la cuve (hit@3 raté) ; un découpage par section serait à essayer.
- Mesure sur 20 questions : un écart d'une question est peu significatif ; refaire la mesure si le corpus ou le modèle change.
