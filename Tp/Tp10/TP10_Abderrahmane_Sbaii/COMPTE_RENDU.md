# Compte rendu · TP10 : MaintAI 1.0, mesuré, expliqué, documenté

**Auteur :** Abderrahmane Sbaii (5IIR G1) · **Date :** 30/12/2026

*Rédigé avec l'aide d'un assistant IA (Claude Code). Les prédictions ont été rédigées alors que les résultats attendus étaient déjà connus : elles ne sont pas « à l'aveugle ».*

## 1. Mise en place

- Modèle et données : `models/model.joblib` (régression logistique sur variables standardisées) et `data/sensors.csv` (5 000 relevés).
- Quatre variables : `temperature_c`, `vibration_mm_s`, `load_pct`, `runtime_hours` ; cible `failure`.
- Découpage : 4 000 relevés d'entraînement, 1 000 de test, stratifié, graine 42. Au seuil 0,30, on retrouve les métriques enregistrées avec le modèle (rappel 0,750, précision 0,622).
- scikit-learn 1.8.0.

```
python evaluation.py --data data/sensors.csv --model models/model.joblib
python explain.py    --data data/sensors.csv --model models/model.joblib
```

Le starter TP10 n'a pas été utilisé (archive protégée par mot de passe) : `python -m pytest` n'a donc pas été lancé.

## 2. Prédictions

1. **Seuil.** Plus bas que 0,30 : une panne ratée coûte presque 7 fois une fausse alerte. Attendu autour de 0,13.
2. **Ordre des variables.** Vibration en tête, puis température et charge, puis heures de marche.

## 3. Mesurer : matrice de confusion et coût

| Seuil | VP | FP | FN | VN | Exactitude | Rappel | Précision | F1 | Coût (DH) |
|---|---|---|---|---|---|---|---|---|---|
| 0,05 | 132 | 229 | 4 | 635 | 0,767 | 0,971 | 0,366 | 0,531 | 383 500 |
| 0,10 | 125 | 163 | 11 | 701 | 0,826 | 0,919 | 0,434 | 0,590 | 354 500 |
| **0,15** | 119 | 119 | 17 | 745 | 0,864 | 0,875 | 0,500 | 0,636 | **348 500** |
| 0,20 | 114 | 96 | 22 | 768 | 0,882 | 0,838 | 0,543 | 0,659 | 364 000 |
| 0,25 | 108 | 78 | 28 | 786 | 0,894 | 0,794 | 0,581 | 0,671 | 397 000 |
| 0,30 | 102 | 62 | 34 | 802 | 0,904 | 0,750 | 0,622 | 0,680 | 433 000 |
| 0,35 | 98 | 53 | 38 | 811 | 0,909 | 0,721 | 0,649 | 0,683 | 459 500 |
| 0,50 | 78 | 28 | 58 | 836 | 0,914 | 0,574 | 0,736 | 0,645 | 622 000 |
| 0,70 | 55 | 10 | 81 | 854 | 0,909 | 0,404 | 0,846 | 0,547 | 825 000 |
| 0,95 | 13 | 0 | 123 | 864 | 0,877 | 0,096 | 1,000 | 0,174 | 1 230 000 |

(Extrait ; `evaluation.py` affiche tous les seuils de 0,05 à 0,95.)

Le moins cher est **0,15** (seuil théorique : 0,130). L'exactitude, elle, est maximale autour de 0,40 à 0,55 : la choisir coûterait bien plus cher. La prédiction « plus bas que 0,30 » est confirmée.

## 4. Expliquer le modèle

### Importance globale

| Variable | Coefficient (par écart-type) | Permutation (baisse d'average precision) |
|---|---|---|
| vibration_mm_s | +2,164 | 0,519 |
| temperature_c | +1,370 | 0,171 |
| load_pct | +1,248 | 0,162 |
| runtime_hours | +0,718 | 0,055 |

Les deux méthodes donnent le même ordre, conforme à la prédiction. Température et charge sont très proches.

### Explication d'un relevé

Relevé : 72,5 °C, 6,1 mm/s, 85 % de charge, 15 000 h.

| Terme | Contribution au logit |
|---|---|
| base | −3,728 |
| vibration_mm_s | +3,125 |
| temperature_c | +1,733 |
| load_pct | +1,313 |
| runtime_hours | +0,619 |
| **logit** | **+3,062**, soit une probabilité de **0,9553** |

La probabilité reconstruite est égale à celle de `predict_proba`. En une phrase pour le chef d'équipe : « Machine signalée à 96 %, surtout à cause de la vibration : contrôlez-la en premier. » C'est le raisonnement du modèle, pas un diagnostic de la cause.

La route API `/v1/explain` n'a pas été réalisée dans ce rendu.

## 5. Tests de comportement

Vérifiés par un script sur le modèle (pas par la suite pytest du cours). Relevé de base : 60 °C, 2,5 mm/s, 60 %, 8 000 h, probabilité 0,0110.

| Comportement attendu | Mesure | Résultat |
|---|---|---|
| +10 °C ne baisse pas le risque | 0,0110 → 0,0421 | OK |
| +2 mm/s ne baisse pas le risque | 0,0110 → 0,0778 | OK |
| +20 points de charge ne baisse pas le risque | 0,0110 → 0,0314 | OK |
| +5 000 h ne baisse pas le risque | 0,0110 → 0,0203 | OK |
| L'ordre des champs ne change rien | 0,011032 dans les deux ordres | OK |
| Machine très usée (85 °C, 9 mm/s, 95 %, 19 000 h) | 0,9998, au-dessus de 0,15 | OK |

Qualité du code : `ruff check evaluation.py explain.py` sans erreur.

## 6. Questions de compréhension

1. **L'exactitude vaut 0,864 au seuil 0,15, comme un modèle qui ne prédit jamais de panne. Est-il inutile ?**
   Non. « Jamais de panne » rate les 136 pannes, soit 1 360 000 DH. Au seuil 0,15, le modèle en détecte 119 pour un coût de 348 500 DH. L'exactitude est trompeuse quand les pannes sont rares (13,6 %).

2. **Pourquoi pas le seuil 0,5, « le milieu » ?**
   Il rate 58 pannes et coûte 622 000 DH, soit 273 500 DH de plus que 0,15. Le milieu n'a de sens que si les deux erreurs coûtent pareil.

3. **Pourquoi « base + contributions = logit » ne marche-t-il pas tel quel pour une forêt aléatoire ?**
   La régression logistique est une somme d'un terme par variable. Une forêt moyenne des arbres dont les coupures combinent les variables : il faut un algorithme adapté comme TreeSHAP.

4. **Un test de comportement échoue après réentraînement alors que les tests unitaires passent. Que s'est-il passé ?**
   Le code fonctionne toujours, mais le modèle a appris autre chose : données, étiquettes ou réglages ont changé. Il faut examiner les données avant de livrer.

## 7. Rendu Git

- Dossier : `Tp/Tp10/TP10_Abderrahmane_Sbaii/` (4 fichiers).
- Branche : `main`, commit « Ajout TP10 Abderrahmane Sbaii ».
- Pas de pull request, pas de tag `v1.0.0` ni d'image publiée dans ce rendu.

## 8. Ce qui reste à faire

- Appliquer le seuil 0,15 dans la configuration du service.
- Choisir le seuil sur un jeu de validation, pas sur le jeu de test.
- Vérifier la calibration (moyenne des probabilités 0,138 pour un taux de pannes de 0,136, ce qui ne suffit pas à la prouver).
- Faire la route `/v1/explain`, la fiche du modèle et la suite de tests du cours.
