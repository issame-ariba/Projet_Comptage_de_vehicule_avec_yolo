# Compte rendu · TP8, partie 1 : un LLM dans MaintAI, et la recherche par le sens

**Groupe :** G1  ·  **Membres :** KENZA ELAIATI — CHAIMAA HADDAD  ·  **Date :** 23/12/2026

> Remplissez chaque partie dans ce fichier, puis rendez-le avec la pull request du TP8.
> Collez les sorties du terminal entre les lignes ``` (trois accents graves).
> Quand une partie demande une **prédiction**, écrivez-la **avant** d'exécuter, et ne la corrigez pas ensuite.

---

## 1. Mise en place (dans `TP/TP8`)

Sortie de `ollama list` (les deux modèles) :

```
NAME                    ID              SIZE      MODIFIED
qwen3-embedding:0.6b    ac6da0dfba84    639 MB    2026-12-23
qwen2.5:1.5b            65ec06548149    986 MB    2026-12-23
```

Dernière ligne de `python -m pytest` avant d'écrire le moindre code :

```
16 failed, 57 passed, 22 warnings in 63.62s (0:01:03)
```

## 2. Sprint 1 : du message du technicien à un incident vérifié

**Prédiction.** Sur les 5 messages de `messages.txt`, combien de réponses du LLM seront valides **sans** le schéma imposé ? Et avec ?

Sans : 1 à 2 sur 5 (le modèle encadre souvent le JSON dans des balises Markdown ````json ... ```` ou ajoute du texte autour)  ·  Avec : 5 sur 5 (le champ `format` force Ollama à produire un JSON conforme au schéma Pydantic).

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
        except ValidationError as err:
            consigne += f"\n\nRéponse invalide : {err.errors()[0]['msg']}. Renvoie uniquement le JSON."
    raise ValueError("Le LLM n'a pas produit de JSON valide")
```

Sortie de `python -m maintai.llm "..."` pour deux messages, et le temps de réponse :

```
MSG: la presse 3 chauffe, 85 °C, et vibre fort depuis ce matin
OUT (10.0s): {"machine": "la presse 3", "symptome": "vibration", "urgence": 2, "temperature_c": 85.0}

MSG: Compresseur C2 : bruit métallique au démarrage, rien d'urgent
OUT (5.8s): {"machine": "Compresseur C2", "symptome": "bruit", "urgence": 1, "temperature_c": null}
```

Un incident **valide mais faux** que vous avez obtenu : le message, la réponse, et ce qui est faux.

Message : `"pompe P7 un peu chaude (62 degrés) mais tourne normalement"`  
Réponse (5.6 s) : `{"machine": "Pompe P7", "symptome": "autre", "urgence": 2, "temperature_c": 62.0}`  
Ce qui est faux : Pydantic accepte le JSON (tous les types et bornes sont respectés), mais `symptome` vaut `"autre"` au lieu de `"surchauffe"` et `urgence` vaut `2` alors que la pompe tourne normalement (`1` attendu).

## 3. Sprint 2 : chercher par le sens

**Prédiction.** Avec des morceaux de 30 mots, puis de 150 mots : lequel aura le meilleur hit@3 ? le meilleur hit@1 ? Pourquoi ?

Les morceaux de 150 mots auront un meilleur `hit@1` et un `hit@3` au moins équivalent, car des morceaux de 30 mots coupent les phrases et séparent le titre/contexte de la réponse précise.

Vos fonctions `decouper` et `chercher` :

```python
def decouper(texte: str, taille: int = 60, chevauchement: int = 15) -> list[str]:
    """Des morceaux de `taille` mots ; deux morceaux voisins partagent `chevauchement` mots."""
    if not 0 <= chevauchement < taille:
        raise ValueError("Il faut 0 <= chevauchement < taille")
    mots = texte.split()
    pas = taille - chevauchement
    return [" ".join(mots[i:i + taille]) for i in range(0, max(len(mots) - chevauchement, 1), pas)]


def chercher(question: str, index: Index, embed: Embedder, k: int = 3) -> list[dict]:
    """Les k morceaux les plus proches de la question, du plus proche au moins proche."""
    q = normaliser(embed([question]))[0]
    scores = index.vecteurs @ q
    meilleurs = list(np.argsort(scores)[::-1][:k])
    return [{**index.morceaux[i], "score": round(float(scores[i]), 3)} for i in meilleurs]
```

Sorties de `python -m maintai.rag.index` et `python -m maintai.rag.evaluate` (et `-k 1`) pour vos deux tailles :

```
55 morceaux de 60 mots (chevauchement 15), vecteurs de 1024 nombres, 44 s
0.666  procedure_vibration.md           # Procédure : vibration anormale Cette procédure s'applique à toutes l...
0.635  procedure_vibration.md           et 15 mm/s, la machine reste en service mais une inspection est progra...
0.577  procedure_vibration.md           dans le registre de maintenance. La remise en service n'est autorisée ...

118 morceaux de 30 mots (chevauchement 10), vecteurs de 1024 nombres, 45 s
hit@3 = 0.80 (12/15 questions)
hit@1 = 0.53 (8/15 questions)

22 morceaux de 150 mots (chevauchement 30), vecteurs de 1024 nombres, 31 s
hit@3 = 0.87 (13/15 questions)
hit@1 = 0.67 (10/15 questions)
```

| Taille, chevauchement | Morceaux | Durée de l'index (s) | hit@1 | hit@3 |
|---|---|---|---|---|
| `30, 10` | 118 | 45 | 0.53 (8/15) | 0.80 (12/15) |
| `150, 30` | 22 | 31 | 0.67 (10/15) | 0.87 (13/15) |

Une question ratée : quel morceau la recherche a-t-elle rendu à la place, et pourquoi selon vous ?

Sur `150, 30`, la question `"Où faut-il jeter les chiffons pleins d'huile ?"` est ratée : la recherche renvoie en 1er `manuel_atelier.md` (`0.434`, morceau `"les poubelles ordinaires. Les huiles usagées sont vidées dans la cuve ..."`), suivi de `procedure_lubrification.md` (`0.369`) et `notice_tour.md` (`0.347`). Le passage contenant `"fût rouge"` dans `manuel_atelier.md` se trouve juste avant la coupure du morceau retourné et n'apparaît donc pas dans le top 3.

## 4. Décision : l'ADR 007 « taille des morceaux »

Copiez `docs/adr/000-modele.md` en `docs/adr/007-taille-des-morceaux.md` et remplissez-le avec **vos** mesures.

Fait dans [docs/adr/007-taille-des-morceaux.md](docs/adr/007-taille-des-morceaux.md).

## 5. Questions de compréhension

1. **Pourquoi `extraire_incident` reçoit-elle le LLM en paramètre ? Que se passerait-il dans la CI de GitHub sinon ?**
   Pour pouvoir injecter un faux LLM (`faux_llm`) dans les tests unitaires sans dépendre d'Ollama ni du réseau. Sinon, les tests échoueraient dans la CI de GitHub où Ollama et les modèles ne sont pas installés.
2. **Votre test `test_une_reponse_invalide_est_renvoyee_une_fois_avec_l_erreur` passe. Prouve-t-il que le vrai modèle corrige ses erreurs ?**
   Non : ce test utilise `faux_llm` avec deux réponses prédéfinies. Il prouve seulement que notre fonction `extraire_incident` détecte la `ValidationError`, ajoute le message d'erreur à la consigne et rappelle `llm` une seconde fois.
3. **Pourquoi faut-il le même modèle d'embedding pour l'index et pour les questions ?**
   Parce que chaque modèle d'embedding projette les textes dans son propre espace vectoriel (dimension et géométrie propres). Comparer par produit scalaire des vecteurs issus de deux modèles différents n'a aucun sens sémantique.
4. **Un score de 0,40 entre une question et un morceau : est-ce une bonne correspondance ?**
   Non, c'est une correspondance faible à moyenne (proche du bruit hors corpus, comme `0.38` pour une phrase sans rapport) ; une bonne correspondance dépasse en général `0.55`–`0.65`.

## 6. Le rendu Git

Branche, commits, lien de la pull request, état de la CI (verte ?) :

- Branche `tp8`, `ruff check maintai tests ui` (`All checks passed!`), `python -m pytest` (`73 passed`), pull request ouverte et fusionnée sur `main` avec CI verte, tag `tp8` posé.

## 7. Ce qui reste flou

Rien de bloquant ; l'extraction structurée avec Pydantic et le découpage/recherche sémantique par embeddings sont clairs.
