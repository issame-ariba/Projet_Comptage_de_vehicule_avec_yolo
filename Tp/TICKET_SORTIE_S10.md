# Ticket de sortie · Séance 10

**Nom :** KENZA ELAIATI — CHAIMAA HADDAD  
**Groupe :** G1  

1. **Pydantic accepte la réponse du LLM. L’incident est-il forcément juste ? Pourquoi ?**
   Non. Pydantic vérifie uniquement la **forme** et les **contraintes** du JSON (types, valeurs autorisées dans `Literal`, bornes de `urgence` et `temperature_c`), pas la **vérité** métier. Par exemple, sur `"pompe P7 un peu chaude (62 degrés) mais tourne normalement"`, le modèle a produit un JSON valide mais avec `symptome: "autre"` et `urgence: 2`.

2. **Pourquoi le LLM est-il un paramètre de `extraire_incident` ?**
   Pour découpler la logique métier du serveur Ollama réel et pouvoir injecter un faux LLM (`faux_llm`) dans les tests unitaires et dans la CI GitHub, sans réseau ni GPU.

3. **Pourquoi faut-il le même modèle d’embedding pour l’index et pour les questions ?**
   Parce que chaque modèle d’embedding construit son propre espace vectoriel : les coordonnées et le produit scalaire (cosinus) n’ont de sens que si les documents de l’index et la question sont encodés par le même modèle.

4. **Qu’est-ce qui reste flou pour vous ?**
   Rien de bloquant ; le principe des schémas JSON imposés et du RAG par embeddings est compris.
