# ADR 001 : intégrer les notions des TP au comptage de véhicules

**Décision.** L'API FastAPI (`api/`), l'interface Streamlit (`ui/`) et l'interface Tkinter
appellent la même analyse (`src.main.AnalysisSession`). MLflow suit les entraînements, DVC
versionne les données absentes de Git, Docker Compose lance les services.

**Raisons.** Une seule logique de comptage à tester ; la fenêtre Tkinter ne s'affiche pas dans un
conteneur.

**Conséquences.** L'image Docker tourne sur CPU. Les ports sont ouverts sur la machine locale
seulement. Sans Ollama, l'assistant documentaire cite les passages sans rédiger de réponse.
