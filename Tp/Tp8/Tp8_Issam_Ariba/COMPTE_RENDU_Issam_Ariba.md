# Compte rendu · TP8, partie 1 : un LLM dans MaintAI, et la recherche par le sens

**Groupe :** G1  ·  **Membres :** Issam Ariba  ·  **Date :** 23/12/2026

> Remplissez chaque partie dans ce fichier, puis rendez-le avec la pull request du TP8.
> Collez les sorties du terminal entre les lignes ``` (trois accents graves).
> Quand une partie demande une **prédiction**, écrivez-la **avant** d'exécuter, et ne la corrigez pas ensuite.

---

## 1. Mise en place (dans `TP/TP8`)

Sortie de `ollama list` (les deux modèles) :

```
NAME                    ID              SIZE      MODIFIED
qwen3-embedding:0.6b    ac6da0dfba84    639 MB    8 seconds ago
qwen2.5:1.5b            65ec06548149    986 MB    23 seconds ago
```

Dernière ligne de `python -m pytest` avant d'écrire le moindre code :

```
16 failed, 57 passed, 4 warnings in 48.65s
```

## 2. Sprint 1 : du message du technicien à un incident vérifié

**Prédiction.** Sur les 5 messages de `messages.txt`, combien de réponses du LLM seront valides **sans** le schéma imposé ? Et avec ?

Sans : 2/5  ·  Avec : 5/5

**Résultat mesuré.** Sans : **0/5** (même après le 2e essai avec l'erreur ajoutée à la consigne)  ·  Avec : **5/5**.
Sans schéma, les cinq réponses sont entourées de ```` ```json ```` (ce n'est pas du JSON brut), les champs sont souvent en anglais (`symptom`, `urgency`) et le symptôme est en texte libre (« chaude », « arrêt complet ») ; le 2e essai rend presque la même réponse. Avec le schéma, Ollama empêche le modèle d'écrire autre chose que la forme d'`Incident`.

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
            consigne += "\n\nRéponse invalide : " + err.errors()[0]["msg"]
    raise ValueError("Le LLM n'a pas produit de JSON valide")
```

Sortie de `python -m maintai.llm "..."` pour deux messages, et le temps de réponse :

```
(.venv) PS> (Measure-Command { python -m maintai.llm "la presse 3 chauffe, 85 °C, et vibre fort depuis ce matin" | Out-Default }).TotalSeconds
{"machine": "la presse 3", "symptome": "vibration", "urgence": 3, "temperature_c": 85.0}
7,3984545

(.venv) PS> (Measure-Command { python -m maintai.llm "pompe P7 un peu chaude (62 degrés) mais tourne normalement" | Out-Default }).TotalSeconds
{"machine": "Pompe P7", "symptome": "autre", "urgence": 2, "temperature_c": 62.0}
3,724162
```

Temps des 5 messages avec schéma : 7,40 s · 3,66 s · 3,69 s · 3,43 s · 3,72 s (le premier appel comprend probablement le chargement du modèle).
Temps des 5 messages sans schéma (deux essais chacun) : 6,60 s · 6,84 s · 6,27 s · 6,37 s · 6,40 s.

Exemple de réponse sans schéma (message 1, deux essais, puis `ValueError`) :

```
ValueError: Le LLM n'a pas produit de JSON valide
'```json\n{\n  "machine": "la presse 3",\n  "symptome": "chauffe, 85 ░C, et vibre fort depuis ce matin",\n  "urgence": 3,\n  "temperature_c": 85\n}\n```'
'```json\n{\n  "machine": "la presse 3",\n  "symptom": "chauffe, 85 ░C, et vibre fort depuis ce matin",\n  "urgence": 3,\n  "temperature_c": 85\n}\n```'
```

Un incident **valide mais faux** que vous avez obtenu : le message, la réponse, et ce qui est faux.

- **Message :** « pompe P7 un peu chaude (62 degrés) mais tourne normalement »
- **Réponse (avec schéma, acceptée par Pydantic) :** `{"machine": "Pompe P7", "symptome": "autre", "urgence": 2, "temperature_c": 62.0}`
- **Ce qui est faux :** le symptôme devrait être « surchauffe » et pas « autre » : la pompe est chaude. L'urgence 2 est discutable : 1 serait plus logique, car la pompe tourne normalement.
- **Leçon :** Pydantic vérifie la forme (types, valeurs permises, bornes), pas le sens. Une réponse peut respecter toutes les règles et être fausse.

## 3. Sprint 2 : chercher par le sens

**Prédiction.** Avec des morceaux de 30 mots, puis de 150 mots : lequel aura le meilleur hit@3 ? le meilleur hit@1 ? Pourquoi ?

hit@1 : 150, hit@3 : 150, parce que la plupart des documents sont courts : un morceau de 150 mots contient souvent le document entier, donc aussi la réponse. Avec 30 mots, la recherche peut trouver le bon document mais le mauvais morceau.

**Résultat.** Prédiction juste : 150 mots a le meilleur hit@1 (0.67) et un meilleur hit@3 que 30 mots (0.87 contre 0.73) ; mais 150 est à égalité avec 60 en hit@3. Imprévu : avec 150 mots, deux questions sur des documents longs et variés (`manuel_atelier.md`, `registre_maintenance_2025.md`) sont ratées même en hit@3, car la phrase utile est noyée dans un morceau qui parle de plusieurs sujets.

Vos fonctions `decouper` et `chercher` :

```python
def decouper(texte: str, taille: int = 60, chevauchement: int = 15) -> list[str]:
    """Des morceaux de `taille` mots ; deux morceaux voisins partagent `chevauchement` mots."""
    if not 0 <= chevauchement < taille:
        raise ValueError("Il faut 0 <= chevauchement < taille")
    mots = texte.split()
    pas = taille - chevauchement
    morceaux = []
    for debut in range(0, len(mots), pas):
        morceaux.append(" ".join(mots[debut:debut + taille]))
        if debut + taille >= len(mots):      # ce morceau atteint la fin du texte : on s'arrête
            break
    return morceaux


def chercher(question: str, index: Index, embed: Embedder, k: int = 3) -> list[dict]:
    """Les k morceaux les plus proches de la question, du plus proche au moins proche."""
    q = normaliser(embed([question]))[0]
    scores = index.vecteurs @ q
    meilleurs = np.argsort(scores)[::-1][:k]
    return [
        {"source": index.morceaux[i]["source"], "texte": index.morceaux[i]["texte"],
         "score": round(float(scores[i]), 3)}
        for i in meilleurs
    ]
```

Sorties de `python -m maintai.rag.index` et `python -m maintai.rag.evaluate` (et `-k 1`) pour vos deux tailles :

```
--- 60 / 15 (réglage par défaut) ---
55 morceaux de 60 mots (chevauchement 15), vecteurs de 1024 nombres, 37 s -> C:\Users\pc\Downloads\Session10-tp8\maintai-starter-tp8\index
hit@3 = 0.87 (13/15 questions)
  ratée : Le moteur de la presse est brûlant, faut-il l'arrêter ?
  ratée : Tous les combien faut-il vidanger l'huile de la presse hydraulique ?
hit@1 = 0.60 (9/15 questions)
  ratée : Que faire si la vibration dépasse 15 mm/s ?
  ratée : Le moteur de la presse est brûlant, faut-il l'arrêter ?
  ratée : Tous les combien faut-il vidanger l'huile de la presse hydraulique ?
  ratée : Le compresseur fait un bruit de métal quand il démarre, d'où ça vient ?
  ratée : La bande transporteuse ne bouge plus, que vérifier en premier ?
  ratée : Quelles sont les étapes pour mettre une machine en sécurité avant de la réparer ?

--- 30 / 10 ---
118 morceaux de 30 mots (chevauchement 10), vecteurs de 1024 nombres, 5 s -> C:\Users\pc\Downloads\Session10-tp8\maintai-starter-tp8\index
hit@3 = 0.73 (11/15 questions)
  ratée : Le moteur de la presse est brûlant, faut-il l'arrêter ?
  ratée : Tous les combien faut-il vidanger l'huile de la presse hydraulique ?
  ratée : Pourquoi la presse 3 est-elle tombée en panne en 2024 ?
  ratée : Quelle pression doit-on avoir aux prises d'air de l'atelier ?
hit@1 = 0.53 (8/15 questions)
  ratée : Que faire si la vibration dépasse 15 mm/s ?
  ratée : Le moteur de la presse est brûlant, faut-il l'arrêter ?
  ratée : Tous les combien faut-il vidanger l'huile de la presse hydraulique ?
  ratée : Quelles sont les étapes pour mettre une machine en sécurité avant de la réparer ?
  ratée : Pourquoi la presse 3 est-elle tombée en panne en 2024 ?
  ratée : Quelle pression doit-on avoir aux prises d'air de l'atelier ?
  ratée : Combien de temps faut-il pour recharger un chariot élévateur ?

--- 150 / 30 ---
22 morceaux de 150 mots (chevauchement 30), vecteurs de 1024 nombres, 3 s -> C:\Users\pc\Downloads\Session10-tp8\maintai-starter-tp8\index
hit@3 = 0.87 (13/15 questions)
  ratée : Où faut-il jeter les chiffons pleins d'huile ?
  ratée : Quand a-t-on changé la courroie du compresseur C1 ?
hit@1 = 0.67 (10/15 questions)
  ratée : Le moteur de la presse est brûlant, faut-il l'arrêter ?
  ratée : Le compresseur fait un bruit de métal quand il démarre, d'où ça vient ?
  ratée : Que se passe-t-il si la pompe tourne sans eau ?
  ratée : Où faut-il jeter les chiffons pleins d'huile ?
  ratée : Quand a-t-on changé la courroie du compresseur C1 ?
```

Recherches avec l'index 60/15 :

```
(.venv) PS> python -m maintai.rag.index --question "Que faire si la vibration dépasse 15 mm/s ?"
0.669  procedure_vibration.md           # Procédure : vibration anormale Cette procédure s'applique à toutes l...
0.635  procedure_vibration.md           et 15 mm/s, la machine reste en service mais une inspection est progra...
0.578  procedure_vibration.md           dans le registre de maintenance. La remise en service n'est autorisée ...

(.venv) PS> python -m maintai.rag.index --question "Le moteur de la presse est brûlant, faut-il l'arrêter ?"
0.598  rapport_incident_2024_03.md      # Rapport d'incident : presse 3, mars 2024 ## Faits Le 12 mars, la pre...
0.586  notice_compresseur.md            d'air supérieure à 100 °C déclenche l'arrêt automatique : vérifier le ...
0.559  notice_convoyeur.md              glissé. Si le moteur ne tourne pas, vérifier d'abord l'arrêt d'urgence...
```

| Taille, chevauchement | Morceaux | Durée de l'index (s) | hit@1 | hit@3 |
|---|---|---|---|---|
| 30 / 10 | 118 | 5 | 0.53 (8/15) | 0.73 (11/15) |
| 60 / 15 | 55 | 37 | 0.60 (9/15) | 0.87 (13/15) |
| 150 / 30 | 22 | 3 | 0.67 (10/15) | 0.87 (13/15) |

Les 37 s du 60/15 viennent probablement du chargement du modèle d'embedding : c'est le premier index construit.

Une question ratée : quel morceau la recherche a-t-elle rendu à la place, et pourquoi selon vous ?

**« Le moteur de la presse est brûlant, faut-il l'arrêter ? »** (ratée même en hit@3 avec 60/15). La réponse attendue est dans `procedure_surchauffe.md` (« Au-delà de 85 °C, arrêter la machine »). La recherche a rendu à la place `rapport_incident_2024_03.md` (0.598), qui parle de la presse 3, puis `notice_compresseur.md` (0.586) et `notice_convoyeur.md` (0.559) : aucun morceau de la procédure de surchauffe. Selon nous, la question utilise les mots « brûlant » et « presse », alors que la procédure dit « température excessive » et « carter du moteur » et ne parle jamais de presse : le rapport d'incident sur la presse 3 est donc plus proche. Les trois scores sont très proches, aucun morceau ne ressort nettement.

## 4. Décision : l'ADR 007 « taille des morceaux »

Copiez `docs/adr/000-modele.md` en `docs/adr/007-taille-des-morceaux.md` et remplissez-le avec **vos** mesures.

Fait : [docs/adr/007-taille-des-morceaux.md](docs/adr/007-taille-des-morceaux.md). Décision : 60 mots, chevauchement 15.

## 5. Questions de compréhension

1. Pourquoi `extraire_incident` reçoit-elle le LLM en paramètre ? Que se passerait-il dans la CI de GitHub sinon ?

   Comme le LLM est un paramètre, on peut le remplacer par un faux LLM dans les tests : ils sont rapides et n'utilisent pas le réseau. On peut aussi changer de modèle sans toucher au code d'`extraire_incident`. Sinon, la fonction appellerait toujours Ollama, et dans la CI de GitHub, où Ollama n'est pas installé, les tests échoueraient.

2. Votre test `test_une_reponse_invalide_est_renvoyee_une_fois_avec_l_erreur` passe. Prouve-t-il que le vrai modèle corrige ses erreurs ?

   Non. Les réponses du faux LLM sont écrites d'avance dans le test : il prouve seulement que notre code renvoie l'erreur au LLM et réessaie une fois. Il ne dit rien sur le vrai modèle. D'ailleurs, sans schéma, qwen2.5:1.5b a raté ses deux essais sur les 5 messages (0/5) : le 2e essai rendait presque la même réponse.

3. Pourquoi faut-il le même modèle d'embedding pour l'index et pour les questions ?

   Chaque modèle d'embedding place les textes dans son propre espace : la même phrase donne des vecteurs différents selon le modèle. Comparer un vecteur de question calculé par un modèle avec des vecteurs de morceaux calculés par un autre n'a donc pas de sens, même si les vecteurs ont la même taille (1024 nombres ici). Les scores seraient du hasard.

4. Un score de 0,40 entre une question et un morceau : est-ce une bonne correspondance ?

   Non, c'est faible : le cours donne 0,38 pour des phrases sans rapport et 0,634 pour des phrases proches. Mais un score ne se lit pas seul, il se compare aux autres scores de la même recherche. Par exemple, pour la question du moteur brûlant, le premier morceau avait 0,598, et c'était pourtant un mauvais morceau (le rapport d'incident de la presse 3 au lieu de la procédure de surchauffe).

## 6. Le rendu Git

Branche, commits, lien de la pull request, état de la CI (verte ?) :

Branche : issam-tp8. Pull request : lien à ajouter. CI : pas de workflow actif dans le dépôt du groupe ; les 73 tests passent en local.

## 7. Ce qui reste flou

**L'embedding :** je ne vois pas bien ce que représentent les 1024 nombres d'un vecteur. Je ne comprends pas non plus pourquoi « brûlant » n'est pas jugé proche de « température excessive ».
