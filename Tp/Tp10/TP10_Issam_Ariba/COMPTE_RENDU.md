# Compte rendu · TP10 : MaintAI 1.0, mesuré, expliqué, documenté

**Groupe :** G1  ·  **Membres :** Issam Ariba  ·  **Date :** 30/12/2026

*Les prédictions et les réponses rédigées de ce compte rendu ont été écrites avec un assistant IA (Claude Code), qui avait lu le polycopié avant de prédire : la prédiction sur le seuil n'est donc pas une prédiction « à l'aveugle ».*

> Remplissez chaque partie dans ce fichier, puis rendez-le avec la pull request du TP10.
> Collez les sorties du terminal entre les lignes ``` (trois accents graves).
> Quand une partie demande une **prédiction**, écrivez-la **avant** d'exécuter, et ne la corrigez pas ensuite.

---

## 1. Mise en place (dans `TP/TP10`)

Dernière ligne de `python -m pytest` avant d'écrire le moindre code :

```
27 failed, 106 passed in 59.15s
```

## 2. Sprint 1 : mesurer, puis choisir le seuil par le coût

**Prédiction.** Avec une panne ratée à 10 000 DH et une fausse alerte à 1 500 DH, le seuil le moins cher sera-t-il plus haut ou plus bas que 0,3 ? Pourquoi ?

Plus bas que 0,3. Une panne ratée coûte 10 000 DH, presque 7 fois une fausse alerte (1 500 DH) : il vaut mieux alerter même quand la panne est peu probable. Si les probabilités sont justes, le seuil idéal est 1 500 / (1 500 + 10 000) ≈ 0,13 ; j'attends donc un minimum mesuré entre 0,10 et 0,20.

**Prédiction (sprint 2), écrite avant d'exécuter.** Ordre attendu : vibration, température, charge, heures. Dans la règle de `maintai/dataset.py`, l'effet d'un écart-type vaut environ 0,6 × 2,1 = 1,27 pour la vibration, 0,08 × 10 = 0,80 pour la température, 0,03 × 23 = 0,69 pour la charge et 0,00008 × 5 770 = 0,46 pour les heures.

Vos fonctions `matrice_confusion`, `metriques`, `cout`, `meilleur_seuil` et `seuil_theorique` :

```python
def matrice_confusion(y_vrai, proba, seuil: float) -> dict:
    """Les quatre cases : vrais positifs, faux positifs, faux négatifs, vrais négatifs."""
    m = {"vp": 0, "fp": 0, "fn": 0, "vn": 0}
    for y, p in zip(y_vrai, proba):
        alerte = p >= seuil
        if alerte:
            m["vp" if y == 1 else "fp"] += 1
        else:
            m["fn" if y == 1 else "vn"] += 1
    return m


def metriques(m: dict) -> dict:
    """Rappel, précision et F1 à partir de la matrice ; 0 quand la division est impossible."""
    rappel = m["vp"] / (m["vp"] + m["fn"]) if m["vp"] + m["fn"] else 0.0
    precision = m["vp"] / (m["vp"] + m["fp"]) if m["vp"] + m["fp"] else 0.0
    f1 = 2 * rappel * precision / (rappel + precision) if rappel + precision else 0.0
    return {"rappel": round(rappel, 3), "precision": round(precision, 3), "f1": round(f1, 3)}


def cout(m: dict, cout_panne: float, cout_alerte: float) -> float:
    """Une panne ratée coûte cout_panne ; une fausse alerte coûte cout_alerte."""
    return m["fn"] * cout_panne + m["fp"] * cout_alerte


def meilleur_seuil(lignes: list[dict]) -> dict:
    """Le seuil de plus faible coût ; à coût égal, le plus haut (moins d'alertes)."""
    return min(lignes, key=lambda ligne: (ligne["cout"], -ligne["seuil"]))


def seuil_theorique(cout_panne: float, cout_alerte: float) -> float:
    """Le seuil qui minimise le coût si les probabilités du modèle sont justes (bien calibrées)."""
    return cout_alerte / (cout_alerte + cout_panne)
```

Sortie de `python -m maintai.evaluation` :

```
 seuil   VP   FP   FN   VN  rappel précision     F1   coût (DH)
  0.05  132  229    4  635   0.971     0.366  0.531     383,500
  0.10  125  163   11  701   0.919     0.434  0.590     354,500
  0.15  119  119   17  745   0.875     0.500  0.636     348,500  <- le moins cher
  0.20  114   96   22  768   0.838     0.543  0.659     364,000
  0.25  108   78   28  786   0.794     0.581  0.671     397,000
  0.30  102   62   34  802   0.750     0.622  0.680     433,000
  0.35   98   53   38  811   0.721     0.649  0.683     459,500
  0.40   93   47   43  817   0.684     0.664  0.674     500,500
  0.45   87   37   49  827   0.640     0.702  0.669     545,500
  0.50   78   28   58  836   0.574     0.736  0.645     622,000
  0.55   72   22   64  842   0.529     0.766  0.626     673,000
  0.60   65   18   71  846   0.478     0.783  0.594     737,000
  0.65   62   15   74  849   0.456     0.805  0.582     762,500
  0.70   55   10   81  854   0.404     0.846  0.547     825,000
  0.75   49    5   87  859   0.360     0.907  0.516     877,500
  0.80   37    4   99  860   0.272     0.902  0.418     996,000
  0.85   33    2  103  862   0.243     0.943  0.386   1,033,000
  0.90   22    1  114  863   0.162     0.957  0.277   1,141,500
  0.95   13    0  123  864   0.096     1.000  0.174   1,230,000
Seuil théorique : 0.130 ; seuil mesuré le moins cher : 0.15
Pour l'adopter : python -m maintai.train --threshold 0.15
```

| | Seuil 0,3 (avant) | Meilleur F1 | Le moins cher |
|---|---|---|---|
| seuil | 0,30 | 0,35 | 0,15 |
| rappel / précision | 0,750 / 0,622 | 0,721 / 0,649 | 0,875 / 0,500 |
| coût pour 1 000 relevés (DH) | 433 000 | 459 500 | 348 500 |

Pourquoi le seuil du meilleur F1 n'est-il pas le moins cher ?

Le F1 compte une panne ratée et une fausse alerte comme deux erreurs de même poids. Pour l'atelier, la panne ratée coûte presque 7 fois plus. En passant de 0,35 à 0,15, on ajoute 66 fausses alertes (99 000 DH) mais on évite 21 pannes ratées (210 000 DH) : on gagne 111 000 DH. La prédiction (plus bas que 0,3) est confirmée ; le minimum mesuré (0,15) est proche du seuil théorique (0,13).

## 3. Sprint 2 : expliquer le modèle

Sortie de `python -m maintai.explain` :

```
Coefficients (effet d'un écart-type sur le logit) : {'temperature_c': 1.37, 'vibration_mm_s': 2.164, 'load_pct': 1.248, 'runtime_hours': 0.718}
Importance par permutation (baisse de l'average precision) : {'temperature_c': 0.171, 'vibration_mm_s': 0.519, 'load_pct': 0.162, 'runtime_hours': 0.055}
Relevé : {'temperature_c': 72.5, 'vibration_mm_s': 6.1, 'load_pct': 85.0, 'runtime_hours': 15000}
  base (relevé moyen) : -3.728
  vibration_mm_s   +3.125
  temperature_c    +1.733
  load_pct         +1.313
  runtime_hours    +0.619
  logit = +3.062  ->  probabilité 0.9553
  le modèle donne : 0.9553
```

L'ordre des variables (coefficients, puis permutation) est-il le même ? Est-il celui que vous attendiez en lisant `maintai/dataset.py` ?

Oui : vibration, température, charge, heures, avec les coefficients comme avec la permutation. C'est l'ordre prédit à partir de la règle. Avec la permutation, température (0,171) et charge (0,162) sont presque à égalité, et la vibration domine nettement.

Vos fonctions `importance_globale`, `contributions` et la route `/v1/explain` :

```python
def importance_globale(model) -> dict:
    """Le coefficient de chaque variable standardisée : l'effet d'un écart-type sur le logit."""
    clf = model.named_steps["clf"]
    return {f: round(float(c), 3) for f, c in zip(FEATURES, clf.coef_[0])}


def contributions(model, releve: dict) -> dict:
    """Valeurs SHAP exactes d'un relevé, sur l'échelle du logit."""
    clf = model.named_steps["clf"]
    z = model.named_steps["scale"].transform(pd.DataFrame([releve])[FEATURES])[0]
    parts = {f: float(c * v) for f, c, v in zip(FEATURES, clf.coef_[0], z)}
    base = float(clf.intercept_[0])
    logit = base + sum(parts.values())
    tri = sorted(parts, key=lambda f: abs(parts[f]), reverse=True)
    return {
        "base": round(base, 3),
        "contributions": {f: round(parts[f], 3) for f in tri},
        "logit": round(logit, 3),
        "probabilite": round(1 / (1 + math.exp(-logit)), 4),
    }


@router.post("/explain", response_model=ExplicationOut)
def explain(reading: SensorReading) -> ExplicationOut:
    """TP10 : la probabilité, et ce que chaque variable y a contribué."""
    predictor = state.get("predictor")
    if predictor is None:
        raise HTTPException(
            status_code=503,
            detail="Modèle non chargé : lancez python -m maintai.train puis redémarrez l'API",
        )
    return ExplicationOut(**contributions(predictor.model, reading.model_dump()))
```

Un relevé de votre choix envoyé à `/v1/explain` (dans `/docs`), et ce que vous diriez au chef d'équipe en une phrase :

```
POST /v1/explain
{"temperature_c": 72.5, "vibration_mm_s": 6.1, "load_pct": 85.0, "runtime_hours": 15000}

200
{
  "probabilite": 0.9553,
  "base": -3.728,
  "contributions": {
    "vibration_mm_s": 3.125,
    "temperature_c": 1.733,
    "load_pct": 1.313,
    "runtime_hours": 0.619
  }
}
```

(Envoyé à l'API lancée en local sur le port 8765, le port 8000 étant déjà occupé sur ce PC.)

« Cette machine est signalée à 96 % surtout à cause de sa vibration (6,1 mm/s), puis de sa température et de sa charge : contrôlez d'abord la vibration. C'est ce que dit le modèle, pas un diagnostic de la cause. »

## 4. Sprint 3 : tester le comportement, documenter, livrer

Vos tests de `tests/test_comportement.py` :

```python
@pytest.mark.parametrize("variable", FEATURES)
def test_plus_d_usure_ne_fait_jamais_baisser_le_risque(model, variable):
    plus_usee = {**NORMAL, variable: NORMAL[variable] + HAUSSES[variable]}
    assert proba(model, plus_usee) > proba(model, NORMAL)


def test_l_ordre_des_champs_ne_change_rien(model):
    a_l_envers = dict(reversed(list(NORMAL.items())))
    assert proba(model, a_l_envers) == pytest.approx(proba(model, NORMAL))


def test_une_machine_tres_usee_declenche_une_alerte(model):
    usee = {"temperature_c": 85.0, "vibration_mm_s": 9.0, "load_pct": 95.0, "runtime_hours": 19000}
    assert proba(model, usee) >= get_settings().threshold
```

Classez les fichiers de `tests/` par niveau (un fichier peut apparaître deux fois) :

| Niveau | Fichiers |
|---|---|
| données (colonnes attendues, fichier refusé, découpage stratifié) | test_data, test_monitoring |
| modèle (meilleur que la baseline, qualité minimale, direction, invariance, explications) | test_train, test_tracking, test_evaluation, test_explain, test_comportement |
| API (une requête HTTP, son code et sa réponse : 200, 401, 403, 422, 503) | test_api, test_security, test_assistant_api, test_explain_api |
| client et interface (le client Python, l'application Streamlit) | test_client, test_ui, test_cli |
| RAG et LLM (recherche, réponses citées, injections, avec un faux LLM) | test_rag, test_answer, test_llm, test_securite_rag |
| livraison (paquet, Docker, CI, fiche du modèle) | test_package, test_docker, test_ci, test_model_card |

La fiche `docs/model_card.md` est remplie (`tests/test_model_card.py` passe) : oui. Résultat final : `133 passed`, `ruff check` sans erreur.

Le tag `v1.0.0` et l'image publiée sur `ghcr.io` (lien) :

Pas encore publié au moment de la rédaction : le tag se pose après la fusion de la pull request. La CI publiera alors l'image `ghcr.io/issame-ariba/maintai:v1.0.0`.

## 5. Décision : l'ADR 009 « le seuil par le coût »

Copiez `docs/adr/000-modele.md` en `docs/adr/009-seuil-par-le-cout.md`. Les coûts retenus, le seuil choisi, ce qu'il coûte et ce qu'il change pour l'atelier (nombre d'alertes, pannes encore ratées).

Voir [docs/adr/009-seuil-par-le-cout.md](docs/adr/009-seuil-par-le-cout.md). Coûts : 10 000 DH la panne ratée, 1 500 DH la fausse alerte. Seuil **0,15** : 348 500 DH pour 1 000 relevés (84 500 DH de moins qu'à 0,3), 238 alertes au lieu de 164, 17 pannes ratées au lieu de 34, mais une alerte sur deux est fausse.

## 6. Questions de compréhension

1. Le modèle a une exactitude de 0,864, exactement comme la méthode qui ne prédit jamais de panne. Est-il inutile ?

   Non. L'exactitude est la même parce que les pannes sont rares (13,6 %), mais « jamais de panne » a un rappel de 0 : elle rate les 136 pannes du test, soit 1 360 000 DH. Au seuil 0,15, le modèle en voit 119 (rappel 0,875) pour 348 500 DH.

2. Un collègue propose le seuil 0,5 « parce que c'est le milieu ». Que lui répondez-vous, chiffres à l'appui ?

   À 0,5, le modèle rate 58 pannes et coûte 622 000 DH pour 1 000 relevés, contre 17 pannes et 348 500 DH à 0,15 : 273 500 DH de plus. Le milieu n'a de sens que si les deux erreurs coûtent pareil, ce qui n'est pas le cas ici.

3. Pour ce modèle, base + contributions = logit. Pourquoi ce calcul exact ne marcherait-il pas tel quel pour une forêt aléatoire ?

   La régression logistique est une somme : chaque variable a un coefficient, et sa part ne dépend pas des autres. Une forêt aléatoire n'a ni coefficients ni logit additif : elle moyenne les réponses d'arbres dont les coupures combinent les variables. Il faut alors un algorithme adapté (TreeSHAP, de la bibliothèque `shap`) ou une approximation (LIME, permutation pour le global).

4. Un test de comportement échoue après un nouvel entraînement, alors que tous les tests unitaires passent. Que s'est-il probablement passé ?

   Le code n'a pas changé de façon détectable, mais le modèle oui : les données d'entraînement (ou leurs colonnes, leur étiquetage, un réglage) ont changé et il a appris autre chose, par exemple un risque qui baisse quand la vibration monte. Il faut regarder les données avant de livrer.


## 7. Le rendu Git

Branche, commits, lien de la pull request, état de la CI (verte ?), tag :

- Branche : `tp10`
- Commits : « TP10 : starter », puis « TP10 : seuil par le cout (ADR 009), /v1/explain, ... 1.0.0 »
- Pull request : https://github.com/issame-ariba/Projet_Comptage_de_vehicule_avec_yolo/compare/main...tp10
- CI : à vérifier après l'ouverture de la pull request
- Tag : `v1.0.0`, à poser après la fusion

## 8. Ce qui reste flou

- Comment vérifier que les probabilités sont bien calibrées, puisque le seuil théorique (0,13) suppose qu'elles le sont.
- Comment choisir le seuil sans utiliser le jeu de test (un jeu de validation séparé ou une validation croisée).
- Comment expliquer une alerte si le modèle devenait une forêt aléatoire.
