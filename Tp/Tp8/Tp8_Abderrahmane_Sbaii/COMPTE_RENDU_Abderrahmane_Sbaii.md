# Compte rendu · TP8, partie 1 : un LLM dans MaintAI, et la recherche par le sens

**Groupe :** G1  ·  **Membres :** Abderrahmane Sbaii  ·  **Date :** 23 décembre 2026

> Remplissez chaque partie dans ce fichier, puis rendez-le avec la pull request du TP8.
> Collez les sorties du terminal entre les lignes ``` (trois accents graves).
> Quand une partie demande une **prédiction**, écrivez-la **avant** d'exécuter, et ne la corrigez pas ensuite.

---

## 1. Mise en place (dans `TP/TP8`)

Sortie de `ollama list` (les deux modèles) :

```
qwen2.5:1.5b (986 MB)
qwen3-embedding:0.6b (639 MB)
```

Sortie de `ollama --version` :

```
ollama version is 0.40.19
```

Dernière ligne de `python -m pytest` avant d'écrire le moindre code :

```
Non enregistrée dans les éléments fournis pour ce compte rendu.
```

Résultat final de `pytest` (avec `pip install -e .` et la correction du message `"Réponse invalide"` dans `maintai/llm.py`) :

```
73 passed, 2 warnings in 58.03s
```

## 2. Sprint 1 : du message du technicien à un incident vérifié

**Prédiction.** Sur les 5 messages de `messages.txt`, combien de réponses du LLM seront valides **sans** le schéma imposé ? Et avec ?

Sans : 0  ·  Avec : 5

Votre classe `Incident` et votre fonction `extraire_incident` :

```python
class Incident(BaseModel):
    """Le formulaire que le LLM doit remplir."""

    machine: str
    symptome: Literal["surchauffe", "vibration", "bruit", "fuite", "arret", "autre"]
    urgence: int = Field(ge=1, le=3)
    temperature_c: float | None = Field(default=None, ge=-20, le=150)


def extraire_incident(message: str, llm: LLM) -> Incident:
    """Demande au LLM de remplir le formulaire ; vérifie ; renvoie l'erreur une fois ; abandonne."""
    consigne = (
        "Extrais l'incident de ce message de technicien. Réponds uniquement en JSON "
        f"avec les champs machine, symptome, urgence (1 à 3), temperature_c.\n\n{message}"
    )
    for _ in range(2):
        brut = llm(consigne)
        try:
            return Incident.model_validate_json(brut)
        except ValidationError as e:
            consigne += f"\n\nRéponse invalide : {e}\nCorrige et réponds uniquement en JSON."
    raise ValueError("Le LLM n'a pas produit de JSON valide")
```

Sortie de `python -m maintai.llm "..."` pour deux messages, et le temps de réponse :

```
Message 1 :
la presse 3 chauffe, 85 °C, et vibre fort depuis ce matin
{"machine": "la presse 3", "symptome": "vibration", "urgence": 3, "temperature_c": 85.0}

Message 2 :
Compresseur C2 : bruit métallique au démarrage, rien d’urgent
{"machine": "Compresseur C2", "symptome": "bruit", "urgence": 1, "temperature_c": null}
Temps mesuré pour le deuxième message : 7,7853992 s.
```

Un incident **valide mais faux** que vous avez obtenu : le message, la réponse, et ce qui est faux.

Message : « la presse 3 chauffe, 85 °C, et vibre fort depuis ce matin »

Réponse :
```json
{"machine": "la presse 3", "symptome": "vibration", "urgence": 3, "temperature_c": 85.0}
```

Ce qui est faux : la réponse est valide selon le schéma, mais elle ne garde que « vibration » comme symptôme alors que le message décrit aussi une surchauffe. Une valeur unique pour `symptome` ne permet pas de représenter les deux problèmes.

## 3. Sprint 2 : chercher par le sens

**Prédiction.** Avec des morceaux de 30 mots, puis de 150 mots : lequel aura le meilleur hit@3 ? le meilleur hit@1 ? Pourquoi ?

Prédiction : je pensais que les morceaux de 150 mots auraient le meilleur hit@1 et le meilleur hit@3, car ils donnent plus de contexte au modèle d'embedding. Les deux tailles pouvaient aussi être proches au hit@3 si les informations utiles restaient accessibles dans les petits morceaux.

Vos fonctions `decouper` et `chercher` :

```python
def decouper(texte: str, taille: int = 60, chevauchement: int = 15) -> list[str]:
    """Des morceaux de `taille` mots ; deux morceaux voisins partagent `chevauchement` mots."""
    if not 0 <= chevauchement < taille:
        raise ValueError("Il faut 0 <= chevauchement < taille")
    mots = texte.split()
    if not mots:
        return []
    if len(mots) <= taille:
        return [" ".join(mots)]
    pas = taille - chevauchement
    morceaux = []
    for debut in range(0, len(mots), pas):
        morceaux.append(" ".join(mots[debut : debut + taille]))
        # On s'arrête dès que le dernier mot est déjà dans le morceau
        if debut + taille >= len(mots):
            break
    return morceaux


def chercher(question: str, index: Index, embed: Embedder, k: int = 3) -> list[dict]:
    """Les k morceaux les plus proches de la question, du plus proche au moins proche."""
    vecteur_q = normaliser(embed([question]))[0]
    scores = index.vecteurs @ vecteur_q
    # Indices des k meilleurs scores, du plus grand au plus petit
    indices = np.argsort(scores)[::-1][:k]
    return [
        {
            "source": index.morceaux[i]["source"],
            "texte": index.morceaux[i]["texte"],
            "score": round(float(scores[i]), 3),
        }
        for i in indices
    ]
```

Sorties de `python -m maintai.rag.index` et `python -m maintai.rag.evaluate` (et `-k 1`) pour vos deux tailles :

```
60 mots, chevauchement 15 :
55 morceaux de 60 mots (chevauchement 15), vecteurs de 1024 nombres, 84 s
hit@1 = 0.60 (9/15)
hit@3 = 0.87 (13/15)

150 mots, chevauchement 30 :
22 morceaux de 150 mots (chevauchement 30), vecteurs de 1024 nombres, 61 s
hit@1 = 0.67 (10/15)
hit@3 = 0.87 (13/15)
```

| Taille, chevauchement | Morceaux | Durée de l'index (s) | hit@1 | hit@3 |
|---|---|---|---|---|
| 60 mots, chevauchement 15 | 55 | 84 | 0.60 (9/15) | 0.87 (13/15) |
| 150 mots, chevauchement 30 | 22 | 61 | 0.67 (10/15) | 0.87 (13/15) |

Une question ratée : quel morceau la recherche a-t-elle rendu à la place, et pourquoi selon vous ?

Pour 150/30, la question « Quand a-t-on changé la courroie du compresseur C1 ? » est ratée en hit@3. Elle devrait retrouver `registre_maintenance_2025.md`, mais les morceaux les plus proches peuvent être centrés sur d'autres machines ou sur des termes généraux comme « compresseur », « courroie », « maintenance » ou « registre ». Comme le texte attendu est « 14 avril » et que la question demande une date précise, un morceau avec peu de contexte ou une autre entrée de maintenance peut obtenir un meilleur score sémantique. Le changement du découpage peut aussi séparer ou éloigner l'information de date du reste du contexte utile.

Questions ratées en hit@3 pour 60/15 : « Le moteur de la presse est brûlant, faut-il l'arrêter ? » et « Tous les combien faut-il vidanger l'huile de la presse hydraulique ? ».

Questions ratées en hit@3 pour 150/30 : « Où faut-il jeter les chiffons pleins d'huile ? » et « Quand a-t-on changé la courroie du compresseur C1 ? ».

## 4. Décision : l'ADR 007 « taille des morceaux »

Copiez `docs/adr/000-modele.md` en `docs/adr/007-taille-des-morceaux.md` et remplissez-le avec **vos** mesures.

Voir [docs/adr/007-taille-des-morceaux.md](docs/adr/007-taille-des-morceaux.md).

## 5. Questions de compréhension

1. Pourquoi `extraire_incident` reçoit-elle le LLM en paramètre ? Que se passerait-il dans la CI de GitHub sinon ?

Elle reçoit le LLM en paramètre pour séparer la logique d'extraction et de validation de l'accès réel à Ollama. Dans les tests, on peut donner une fausse fonction déterministe au lieu d'attendre un service externe. Sans injection, le test ferait appel à Ollama : il serait plus lent, dépendrait du serveur et des modèles installés, et pourrait échouer ou devenir instable dans la CI.

2. Votre test `test_une_reponse_invalide_est_renvoyee_une_fois_avec_l_erreur` passe. Prouve-t-il que le vrai modèle corrige ses erreurs ?

Non. Ce test vérifie seulement le comportement de `extraire_incident` avec une fausse réponse programmée : la fonction renvoie une fois une erreur au LLM simulé et accepte ensuite une réponse valide. Il ne prouve pas que le vrai modèle comprendra l'erreur, corrigera sa sortie et renverra toujours un JSON conforme.

3. Pourquoi faut-il le même modèle d'embedding pour l'index et pour les questions ?

Les vecteurs des morceaux et ceux des questions doivent être produits dans le même espace numérique. Deux modèles peuvent avoir des tailles, des règles de normalisation ou des représentations différentes ; comparer leurs vecteurs risquerait de donner des distances fausses. Il faut donc utiliser le même modèle, ici `qwen3-embedding:0.6b`, pour construire l'index et encoder les questions.

4. Un score de 0,40 entre une question et un morceau : est-ce une bonne correspondance ?

Ce n'est pas possible de conclure uniquement avec 0,40. Il faut connaître la mesure utilisée et la distribution des scores sur cet index. Avec une similarité cosinus, 0,40 peut être faible à moyen ; il peut être meilleur que d'autres morceaux tout en restant insuffisant pour une réponse fiable. Il faut utiliser les tests RAG et une analyse comparative, pas un seuil choisi arbitrairement.

## 6. Le rendu Git

Branche, commits, lien de la pull request, état de la CI (verte ?) :

```
Le dossier du projet ne contient pas de dépôt Git : git status, git branch et git log échouent avec
"fatal: not a git repository". Aucun dépôt Git n'a été trouvé dans le dossier parent vérifié.
Branche : non disponible.
Commits récents : non disponibles.
Lien de pull request : aucun lien n'a été fourni ; aucun lien n'est inventé.
État de la CI : non disponible dans cet environnement.
```

## 7. Ce qui reste flou

- La sortie de `python -m pytest` avant toute modification n'a pas été fournie, donc elle n'a pas été inventée.
- Les mesures RAG demandées sont renseignées, mais les sorties terminales détaillées de construction et d'évaluation ne sont pas toutes présentes dans les éléments fournis.
- Aucun dépôt Git n'est disponible dans le projet ou son dossier parent vérifié ; la branche, les commits, la CI et une éventuelle pull request ne peuvent pas être complétés sans dépôt ou informations externes.
