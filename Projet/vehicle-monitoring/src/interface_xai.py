"""Onglets « Assistant RAG » et « Explicabilité » de l'interface (membre 4).

Mêmes principes que ``src/interface.py`` : les traitements longs (index,
question, carte d'occlusion) tournent dans un thread secondaire qui ouvre sa
propre connexion SQLite ; seul le thread Tk touche aux widgets, en
interrogeant le résultat avec ``after``.
"""
import gc
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from config import PROJECT_ROOT, resolve_path

from . import assistant, auth
from . import explainability as xai
from . import rag
from . import ui_theme as theme
from .database import Database
from .violations import EVENT_LABELS_FR

CATEGORY_CHOICES = {"Tous les documents": None, "Technique": ["technique"],
                    "Réglementaire": ["reglementaire"], "Pédagogique": ["pedagogique"]}
LATEST = "Dernière analyse"


class _Worker:
    """Exécute ``func`` dans un thread ; ``poll`` appelle ``done(result, error)``
    dans le thread Tk."""

    def __init__(self, app):
        self.app, self.thread, self.result, self.error, self.job = app, None, None, None, None

    def busy(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self, func, done):
        def run():
            try:
                self.result = func()
            except Exception as exc:          # remonté tel quel à l'interface
                self.error = exc
        self.result = self.error = None
        # objets Tk devenus inutiles (fenêtre fermée après une déconnexion, graphiques…) :
        # libérés ICI, dans le thread principal ; sinon le ramasse-miettes peut les détruire
        # dans le thread de travail (« main thread is not in main loop », Tcl_AsyncDelete),
        # constaté le 29/12/2026 : reconstruction de l'index après déconnexion / reconnexion.
        gc.collect()
        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        self._done = done
        self.job = self.app.after(60, self._poll)

    def _poll(self):
        if self.busy():
            self.job = self.app.after(60, self._poll)
            return
        self.job = None
        self._done(self.result, self.error)

    def cancel(self):
        if self.job is not None:
            try:
                self.app.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None


def _text_widget(parent, height=20):
    return theme.dark_text(parent, height, ("Cascadia Mono", 10))


def _set_text(widget, content):
    widget.configure(state="normal")
    widget.delete("1.0", "end")
    widget.insert("1.0", content)
    widget.configure(state="disabled")


def _analysis_label(a):
    return f"{a['id']} — {Path(a['video_path']).name} ({a['status']})"


SUGGESTIONS = ("Combien de véhicules ont été comptés ?", "Quelles alertes ont été générées ?",
               "Fais le bilan de la scène.", "Quelle est la règle du feu rouge ?")
WELCOME = ("Bonjour ! Je réponds aux questions sur le système, ses règles et les résultats réels "
           "enregistrés. Les chiffres viennent toujours de la base de l'analyse choisie, jamais "
           "d'un modèle de langage, et chaque réponse cite ses sources. Les alertes sont des "
           "alertes POTENTIELLES, à vérifier par un humain.\n\n"
           "Exemples : « Combien de véhicules ont été comptés ? », « Pourquoi le véhicule ID 7 "
           "a-t-il reçu une alerte ? », « Quelle est la règle du feu rouge ? ».")
USER_BG, BOT_BG = "#0f3341", "#131f33"


def _configure_chat_tags(text, fonts):
    """Styles de la conversation (bulles, titres, sources) dans un tk.Text."""
    family = fonts.body[0]
    text.configure(font=(family, 10), padx=16, pady=12, spacing1=1, spacing3=1, cursor="arrow")
    text.tag_configure("who_user", foreground="#67e8f9", font=(family, 9, "bold"), justify="right",
                       spacing1=14, rmargin=14)
    text.tag_configure("who_bot", foreground="#a5b4fc", font=(family, 9, "bold"), spacing1=14,
                       lmargin1=6)
    text.tag_configure("user", background=USER_BG, foreground=theme.TEXT, font=(family, 10),
                       lmargin1=260, lmargin2=260, rmargin=14, justify="left", spacing1=6, spacing3=6)
    text.tag_configure("bot", background=BOT_BG, foreground=theme.TEXT, lmargin1=6, lmargin2=6,
                       rmargin=120)
    for tag in ("user", "bot"):                 # marges hors bulle : couleur du panneau
        try:
            text.tag_configure(tag, lmargincolor=theme.PANEL, rmargincolor=theme.PANEL)
        except tk.TclError:
            pass                                # Tk < 8.6.6 : bulles pleine largeur
    text.tag_configure("section", foreground=theme.ACCENT, font=(family, 11, "bold"), spacing1=10,
                       spacing3=4)
    text.tag_configure("title", foreground="#ffffff", font=(family, 10, "bold"), spacing1=6)
    text.tag_configure("sub", foreground="#c4b5fd", font=(family, 10, "bold"), spacing1=6)
    text.tag_configure("bullet", lmargin1=22, lmargin2=34)
    text.tag_configure("source", foreground=theme.MUTED, font=(family, 8))
    text.tag_configure("limit", foreground="#94a3b8", lmargin1=22, lmargin2=34, font=(family, 9))
    text.tag_configure("note", foreground="#fbbf24")
    text.tag_configure("muted", foreground=theme.MUTED, font=(family, 9))
    text.tag_configure("typing", foreground=theme.MUTED, font=(family, 10, "italic"), lmargin1=6)


def _insert_reply(text, reply):
    """Insère une réponse de ``assistant.Reply.render()`` avec une mise en forme lisible
    (le contenu n'est pas modifié : seule la présentation change)."""
    lines = reply.replace("**", "").replace("`", "").splitlines()   # Markdown des passages cités
    for i, line in enumerate(lines):
        prev = lines[i - 1].strip() if i else ""
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        stripped = line.strip()
        if stripped and set(stripped) == {"="}:
            continue                                   # soulignement d'un titre
        tags = ["bot"]
        source = ""
        if stripped.startswith(("1. FAITS", "2. RÈGLES", "Documentation indexée")):
            tags.append("section")
        elif nxt.strip() and set(nxt.strip()) == {"="}:
            tags.append("title")
        elif stripped.startswith(("Information non enregistrée", "Mode recherche documentaire")):
            tags.append("note")
        elif stripped.startswith("Données utilisées"):
            tags.append("muted")
        elif line.startswith("  •"):
            tags.append("bullet")
            if stripped.endswith("]") and "  [" in line:
                line, source = line.rsplit("  [", 1)
                source = "  [" + source
        elif line.startswith("  -"):
            tags.append("limit")
        elif stripped.endswith(" :") and not prev and not line.startswith(" ") and len(stripped) < 40:
            tags.append("sub")
        text.insert("end", line, tuple(tags))
        if source:
            text.insert("end", source, ("bot", "bullet", "source"))
        text.insert("end", "\n", ("bot",))


# ======================================================================
class AssistantTab:
    """Page de l'assistant (refonte visuelle du 30/12/2026) : conversation à bulles,
    suggestions de questions et zone de saisie, pour tous les rôles. L'indexation des
    documents est dans la page « Indexation RAG » (``IndexPage``), réservée à
    l'administrateur (demande du professeur, 30/12/2026) ; ici, seulement l'état de
    l'index en lecture. Le moteur (assistant.ask, index RAG) ne change pas."""

    def __init__(self, app):
        self.app = app
        self.index = None
        self.index_error = None
        self.index_page = None          # IndexPage, construite seulement pour l'administrateur
        self.worker = _Worker(app)
        tab = app._page("assistant", "Assistant RAG",
                        "Assistant IA du système : questions sur les règles et sur les résultats "
                        "réels enregistrés. Chaque réponse cite ses sources ; rien n'est inventé.")
        self.frame = tab
        fonts = app.fonts
        self.clear_button = app._button(tab.actions, "Nouvelle conversation", self.clear_conversation,
                                        "refresh", style="Ghost.TButton")
        self.clear_button.pack(side="left")

        main = ttk.Frame(tab)
        main.pack(fill="both", expand=True)

        # ---- état de la base de connaissances (lecture seule)
        info = ttk.Frame(main)
        info.pack(fill="x", pady=(0, 8))
        self.kb_var = tk.StringVar(value="Base de connaissances : non chargée")
        ttk.Label(info, textvariable=self.kb_var, style="PageMuted.TLabel", wraplength=1100,
                  justify="left").pack(anchor="w")
        self.mode_var = tk.StringVar()
        ttk.Label(info, textvariable=self.mode_var, style="PageMuted.TLabel", wraplength=1100,
                  justify="left").pack(anchor="w")

        # ---- conversation
        chat = app._card(main, padding=0)
        chat.outer.pack(fill="both", expand=True)
        f, self.answer_text = _text_widget(chat)
        f.pack(fill="both", expand=True)
        _configure_chat_tags(self.answer_text, fonts)

        # ---- suggestions
        chips = ttk.Frame(main)
        chips.pack(fill="x", pady=(8, 0))
        ttk.Label(chips, text="Suggestions :", style="PageMuted.TLabel").pack(side="left", padx=(0, 6))
        self.suggestion_buttons = []
        for q in SUGGESTIONS:
            b = tk.Button(chips, text=q, command=lambda q=q: self.ask_suggestion(q), bg=theme.PANEL_2,
                          fg="#cbd5e1", activebackground=theme.HOVER, activeforeground=theme.ACCENT,
                          relief="flat", bd=0, padx=10, pady=4, cursor="hand2", font=fonts.small,
                          highlightthickness=1, highlightbackground=theme.BORDER)
            b.pack(side="left", padx=3)
            self.suggestion_buttons.append(b)

        # ---- zone de saisie
        composer = app._card(main, padding=(12, 10))
        composer.outer.pack(fill="x", pady=(8, 0))
        row = ttk.Frame(composer, style="Panel.TFrame")
        row.pack(fill="x")
        self.question_var = tk.StringVar()
        entry = ttk.Entry(row, textvariable=self.question_var, font=(fonts.body[0], 11))
        entry.pack(side="left", fill="x", expand=True, ipady=6)
        entry.bind("<Return>", lambda e: self.ask())
        self.entry = entry
        self.ask_button = app._button(row, "Envoyer", self.ask, "send", style="Accent.TButton")
        self.ask_button.pack(side="left", padx=(8, 0), ipady=3)
        opts = ttk.Frame(composer, style="Panel.TFrame")
        opts.pack(fill="x", pady=(8, 0))
        ttk.Label(opts, text="Documents", style="Muted.TLabel").pack(side="left")
        self.category = ttk.Combobox(opts, state="readonly", width=18, values=list(CATEGORY_CHOICES))
        self.category.current(0)
        self.category.pack(side="left", padx=(6, 14))
        ttk.Label(opts, text="Analyse interrogée", style="Muted.TLabel").pack(side="left")
        self.analysis = ttk.Combobox(opts, state="readonly", width=34, values=[LATEST])
        self.analysis.current(0)
        self.analysis.pack(side="left", padx=(6, 0))
        ttk.Label(opts, text="Entrée pour envoyer", style="Muted.TLabel").pack(side="right")

        self.clear_conversation()
        self.load_index()

    # ---------------------------------------------------------------- conversation
    def clear_conversation(self):
        t = self.answer_text
        t.configure(state="normal")
        t.delete("1.0", "end")
        t.insert("end", "Assistant\n", ("who_bot",))
        t.insert("end", WELCOME + "\n", ("bot",))
        t.configure(state="disabled")
        if hasattr(self, "last_reply"):
            del self.last_reply

    def _append_user(self, question):
        t = self.answer_text
        t.configure(state="normal")
        t.insert("end", "\nVous\n", ("who_user",))
        t.insert("end", question + "\n", ("user",))
        t.insert("end", "\nAssistant\n", ("who_bot",))
        t.mark_set("typing_start", "end-1c")
        t.mark_gravity("typing_start", "left")
        t.insert("end", "Recherche en cours…\n", ("typing",))
        t.configure(state="disabled")
        t.see("end")

    def _append_answer(self, content, error=False):
        t = self.answer_text
        t.configure(state="normal")
        try:
            t.delete("typing_start", "end-1c")
        except tk.TclError:
            pass
        if error:
            t.insert("end", content + "\n", ("bot", "note"))
        else:
            _insert_reply(t, content)
        t.configure(state="disabled")
        t.see("end")

    def ask_suggestion(self, question):
        self.question_var.set(question)
        self.ask()

    # ---------------------------------------------------------------- index
    def _rag_cfg(self):
        cfg = self.app._load_config()
        return None if cfg is None else cfg["rag"]

    def _update_mode(self, rag_cfg):
        llm = ("aucun — recherche documentaire (passages cités, pas de réponse rédigée)"
               if rag_cfg["llm_backend"] == "none" else f"Ollama local « {rag_cfg['llm_model']} »")
        emb = ("TF-IDF lexical (local)" if rag_cfg["embedding_backend"] == "tfidf"
               else f"Ollama « {rag_cfg['embedding_model']} »")
        self.mode_var.set(f"Embeddings : {emb} • LLM : {llm}")

    def load_index(self):
        rag_cfg = self._rag_cfg()
        if rag_cfg is None:
            return
        self._update_mode(rag_cfg)
        try:
            self.index, self.index_error = rag.RagIndex.load(rag_cfg, PROJECT_ROOT), None
        except rag.RagError as exc:
            self.index, self.index_error = None, str(exc)
        self.refresh_sources()

    def refresh_sources(self):
        """Met à jour l'état affiché dans l'assistant et, pour l'administrateur, la page
        « Indexation RAG »."""
        if self.index is None:
            who = ("construisez-le dans la page « Indexation RAG »." if self.app.allowed(auth.RAG_REBUILD)
                   else "demandez à un administrateur de le construire (page « Indexation RAG »).")
            self.kb_var.set(f"Base de connaissances indisponible ({self.index_error or 'index non chargé'}) : "
                            + who)
        else:
            meta = self.index.store.meta
            cats = meta["by_category"]
            self.kb_var.set(
                f"Base de connaissances : {meta['chunk_count']} passages indexés "
                f"(index du {meta['created_at'].replace('T', ' ')[:16]}) — technique {cats['technique']}, "
                f"réglementaire {cats['reglementaire']}, pédagogique {cats['pedagogique']}. "
                "Mise à jour réservée à l'administrateur.")
        if self.index_page is not None:
            self.index_page.refresh()

    def build_index(self):
        """Reconstruit l'index documentaire : action réservée à l'administrateur
        (contrôle qui fait foi, même si la fonction est appelée directement)."""
        if not self.app.require(auth.RAG_REBUILD):
            return
        rag_cfg = self._rag_cfg()
        if rag_cfg is None or self.worker.busy() or self.index_page is None:
            return
        page = self.index_page
        page.build_button.configure(state="disabled")
        page.index_var.set("Construction de l'index en cours…")

        def done(result, error):
            page.build_button.configure(state="normal")
            if error is not None:
                page.index_var.set(f"Échec de la construction : {error}")
                return
            self.index, self.index_error = result, None
            self.refresh_sources()
            self.app.status_var.set("Index documentaire reconstruit.")
        self.worker.start(lambda: rag.RagIndex.build(rag_cfg, PROJECT_ROOT), done)

    # ---------------------------------------------------------------- question
    def refresh_analyses(self, analyses):
        self._analyses = {_analysis_label(a): a["id"] for a in analyses}
        current = self.analysis.get()
        self.analysis["values"] = [LATEST] + list(self._analyses)
        if current not in self.analysis["values"]:
            self.analysis.current(0)

    def ask(self):
        if not self.app.require(auth.RAG_ASK):
            return
        question = self.question_var.get().strip()
        if self.worker.busy():
            self.app.status_var.set("Assistant occupé (index en construction ou question en cours) : "
                                    "patientez puis reposez la question.")
            return
        cfg = self.app._load_config()
        if not question or cfg is None:
            return
        rag_cfg, db_path = cfg["rag"], resolve_path(cfg["output"]["db_path"])
        analysis_id = getattr(self, "_analyses", {}).get(self.analysis.get())
        categories = CATEGORY_CHOICES[self.category.get()]
        index = self.index
        self.ask_button.configure(state="disabled")
        self.question_var.set("")
        self._append_user(question)

        def work():
            generator = rag.make_generator(rag_cfg)
            with Database(db_path) as db:          # connexion propre à ce thread
                if categories and index is not None:
                    reply = assistant.ask(question, db, _Filtered(index, categories), generator, analysis_id)
                else:
                    reply = assistant.ask(question, db, index, generator, analysis_id)
            return reply

        def done(reply, error):
            self.ask_button.configure(state="normal")
            if error is not None:
                self._append_answer(f"Erreur : {error}", error=True)
                return
            self.last_reply = reply
            self._append_answer(reply.render())
        self.worker.start(work, done)

    def cancel(self):
        self.worker.cancel()


class _Filtered:
    """Vue d'un RagIndex restreinte à certaines catégories."""

    def __init__(self, index, categories):
        self._index, self._categories = index, categories

    def relevant(self, query, k=None, categories=None):
        return self._index.relevant(query, k, categories or self._categories)


# ======================================================================
class IndexPage:
    """Page « Indexation RAG » (administrateur seulement, 30/12/2026) : documents
    indexés, passages par catégorie, construction / mise à jour de l'index utilisé par
    l'assistant. Construite seulement si la session a la permission ``RAG_REBUILD``."""

    def __init__(self, app, assistant_tab):
        self.app, self.assistant = app, assistant_tab
        fonts = app.fonts
        page = app._page("indexing", "Indexation RAG",
                         "Réservé à l'administrateur : documents de la base de connaissances et "
                         "construction de l'index utilisé par l'Assistant RAG.")
        self.frame = page
        self.build_button = app._button(page.actions, "Construire / mettre à jour l'index",
                                        assistant_tab.build_index, "refresh", style="Accent.TButton")
        self.build_button.pack(side="left")

        card = app._card(page, "Base de connaissances", padding=(14, 12))
        card.outer.pack(fill="both", expand=True)
        ttk.Label(card, textvariable=assistant_tab.mode_var, style="Muted.TLabel", wraplength=1000,
                  justify="left").pack(anchor="w")
        stats = ttk.Frame(card, style="Panel.TFrame")
        stats.pack(fill="x", pady=(10, 6))
        self.kb_counts = {}
        for col, (key, title) in enumerate((("technique", "Technique"), ("reglementaire", "Réglementaire"),
                                            ("pedagogique", "Pédagogique"))):
            box = tk.Frame(stats, bg=theme.PANEL_2, highlightthickness=1, highlightbackground=theme.BORDER)
            box.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 8, 0))
            stats.columnconfigure(col, weight=1, uniform="kb")
            var = tk.StringVar(value="—")
            tk.Label(box, textvariable=var, bg=theme.PANEL_2, fg=theme.TEXT,
                     font=(fonts.kpi[0], 18, "bold")).pack(anchor="w", padx=12, pady=(8, 0))
            tk.Label(box, text=f"PASSAGES {title.upper()}", bg=theme.PANEL_2, fg=theme.MUTED,
                     font=(fonts.small[0], 8)).pack(anchor="w", padx=12, pady=(0, 8))
            self.kb_counts[key] = var
        f, self.sources_tree = app._tree(card, [("doc", "Document"), ("cat", "Catégorie"),
                                                ("status", "Statut"), ("n", "Passages")],
                                         [520, 130, 110, 90], 14)
        f.pack(fill="both", expand=True, pady=(10, 6))
        self.index_var = tk.StringVar(value="Index : non chargé")
        ttk.Label(card, textvariable=self.index_var, style="Panel.TLabel", wraplength=1000,
                  justify="left").pack(anchor="w")
        row = ttk.Frame(card, style="Panel.TFrame")
        row.pack(fill="x", pady=(8, 0))
        ttk.Button(row, text="Ouvrir le document", style="Ghost.TButton",
                   command=self.open_document).pack(side="left")
        assistant_tab.index_page = self
        self.refresh()

    def refresh(self):
        index = self.assistant.index
        self.sources_tree.delete(*self.sources_tree.get_children())
        if index is None:
            self.index_var.set(f"Index : {self.assistant.index_error or 'non chargé'}")
            for var in self.kb_counts.values():
                var.set("—")
            return
        meta = index.store.meta
        for d in meta["documents"]:
            self.sources_tree.insert("", "end", iid=d["path"], values=(
                d["path"], rag.CATEGORY_SHORT[d["category"]], d["status"], d["chunks"]))
        for m in meta.get("missing", []):
            self.sources_tree.insert("", "end", values=(m["path"], rag.CATEGORY_SHORT[m["category"]],
                                                        "absent", 0))
        self.app._stripe(self.sources_tree)
        cats = meta["by_category"]
        for key, var in self.kb_counts.items():
            var.set(str(cats.get(key, 0)))
        self.index_var.set(
            f"Index du {meta['created_at'].replace('T', ' ')} : {meta['chunk_count']} passages "
            f"(technique {cats['technique']}, réglementaire {cats['reglementaire']}, "
            f"pédagogique {cats['pedagogique']})."
            + ("" if cats["reglementaire"] else " Aucun document réglementaire indexé."))

    def open_document(self):
        sel = self.sources_tree.selection()
        if not sel:
            messagebox.showinfo("Sources", "Sélectionnez d'abord un document.")
            return
        path = PROJECT_ROOT / self.sources_tree.item(sel[0], "values")[0]
        if path.exists():
            self.app._open_path(path)

# ======================================================================
class ExplainTab:
    def __init__(self, app):
        self.app = app
        self.worker = _Worker(app)
        self._tracks_cache = {}
        self._photo = None
        self._image = None
        self.current = None           # (event, analysis) ou ("track", analysis, track_id)
        tab = app._page("explain", "Explicabilité",
                        "Pourquoi une alerte a été déclenchée : véhicule, mesure, seuil, zone, règle "
                        "appliquée, hypothèses et limites, à partir des données enregistrées.")
        self.frame = tab

        top = app._card(tab, padding=(14, 10))
        top.outer.pack(fill="x")
        ttk.Label(top, text="Analyse :", style="Panel.TLabel").pack(side="left")
        self.analysis = ttk.Combobox(top, state="readonly", width=40)
        self.analysis.pack(side="left", padx=4)
        self.analysis.bind("<<ComboboxSelected>>", lambda e: self.refresh_events())
        ttk.Label(top, text="Véhicule suivi :", style="Panel.TLabel").pack(side="left", padx=(12, 0))
        self.track = ttk.Combobox(top, state="readonly", width=10)
        self.track.pack(side="left", padx=4)
        ttk.Button(top, text="Expliquer le suivi", command=self.explain_track).pack(side="left", padx=4)
        self.occl_button = ttk.Button(top, text="Carte d'occlusion (expérimental)",
                                      command=self.occlusion)
        self.occl_button.pack(side="right", padx=4)

        body = ttk.Panedwindow(tab, orient="horizontal")
        body.pack(fill="both", expand=True, pady=(6, 0))
        left = ttk.Frame(body)
        f, self.event_tree = app._tree(left, [("id", "N°"), ("t", "Temps"), ("type", "Type"),
                                              ("track", "ID"), ("cls", "Catégorie")],
                                       [45, 70, 200, 45, 80], 10)
        f.pack(fill="x")
        self.event_tree.bind("<<TreeviewSelect>>", lambda e: self.explain_selected())
        f, self.text = _text_widget(left, 24)
        f.pack(fill="both", expand=True, pady=(6, 0))
        body.add(left, weight=3)
        right = ttk.Frame(body, style="Panel.TFrame", padding=10)
        ttk.Label(right, text="Visualisation explicative", style="Section.TLabel").pack(anchor="w")
        self.image_label = tk.Label(right, bg=theme.VIDEO_BG, fg=theme.MUTED,
                                    text="Sélectionnez un événement")
        self.image_label.pack(fill="both", expand=True, pady=4)
        self._resize_job = None
        self._shown_size = None
        self.image_label.bind("<Configure>", self._on_resize)
        self.image_note = tk.StringVar(value="")
        ttk.Label(right, textvariable=self.image_note, style="Muted.TLabel", wraplength=560,
                  justify="left").pack(anchor="w")
        body.add(right, weight=2)
        _set_text(self.text, "Sélectionnez un événement (ou un véhicule suivi) pour afficher son "
                  "explication : informations observées, valeurs calculées, paramètres, hypothèses, "
                  "règle déclenchée, conclusion et limites.")

    # ---------------------------------------------------------------- données
    def _db(self):
        return self.app._db()

    def _tracks(self, analysis):
        path = analysis.get("tracks_csv")
        if not path:
            return {}
        key = str(resolve_path(path))
        if key not in self._tracks_cache:
            self._tracks_cache[key] = xai.read_tracks(key)
        return self._tracks_cache[key]

    def refresh_analyses(self, analyses):
        self._analyses = {_analysis_label(a): a["id"] for a in analyses}
        labels = list(self._analyses)
        current = self.analysis.get()
        self.analysis["values"] = labels
        if labels:
            self.analysis.set(current if current in labels else labels[0])
        else:
            self.analysis.set("")
        self.refresh_events()

    def _analysis_id(self):
        return getattr(self, "_analyses", {}).get(self.analysis.get())

    def refresh_events(self):
        self.event_tree.delete(*self.event_tree.get_children())
        aid = self._analysis_id()
        if aid is None:
            self.track["values"] = []
            return
        db = self._db()
        if db is None:
            return
        with db:
            self._events = {str(e["id"]): e for e in db.list_events(analysis_id=aid)}
            self._analysis = db.get_analysis(aid)
        for e in self._events.values():
            self.event_tree.insert("", "end", iid=str(e["id"]), values=(
                e["id"], f"{e['video_time_s']:.2f} s", EVENT_LABELS_FR.get(e["event_type"], e["event_type"]),
                e["track_id"] if e["track_id"] is not None else "—", e["vehicle_class"] or "—"))
        ids = sorted(self._tracks(self._analysis))
        self.track["values"] = ids
        if ids:
            self.track.current(0)

    # ---------------------------------------------------------------- affichage
    def show_event(self, event_id):
        """Sélectionne un événement (depuis l'Historique) et l'explique."""
        db = self._db()
        if db is None:
            return
        with db:
            match = [e for e in db.list_events() if e["id"] == int(event_id)]
            analyses = db.list_analyses()
        if not match:
            return
        label = next(_analysis_label(a) for a in analyses if a["id"] == match[0]["analysis_id"])
        self.refresh_analyses(analyses)
        self.analysis.set(label)
        self.refresh_events()
        self.event_tree.selection_set(str(event_id))
        self.explain_selected()

    def explain_selected(self):
        if not self.app.require(auth.EXPLAIN_VIEW):
            return
        sel = self.event_tree.selection()
        if not sel:
            return
        event, analysis = self._events[sel[0]], self._analysis
        tracks = self._tracks(analysis)
        explanation = xai.explain_event(event, analysis, tracks)
        self.current = ("event", event, analysis)
        self.last_explanation = explanation
        _set_text(self.text, explanation.render())
        img, origin = xai.render_event_image(
            event, analysis, tracks, resolve_path(analysis["video_path"]),
            resolve_path(event["snapshot_path"]) if event.get("snapshot_path") else None)
        self._show_image(img, f"Fond : {origin}. Orange : véhicule concerné (boîte, ID, confiance "
                         "YOLO — observé). Violet : trajectoire du point au sol (calculé). Rouge : "
                         "ligne d'arrêt ; bleu : ligne de comptage (paramètres).")

    def explain_track(self):
        if not self.app.require(auth.EXPLAIN_VIEW):
            return
        aid = self._analysis_id()
        if aid is None or not self.track.get():
            return
        analysis = self._analysis
        tid = int(self.track.get())
        rows = self._tracks(analysis).get(tid, [])
        mode = xai.speed_mode_of(analysis)
        summary = xai.track_summary(rows, mode, xai.analysis_config(analysis),
                                     xai.two_wheeler_info(analysis, tid),
                                     xai.suppressed_count_info(analysis, tid))
        if summary is None:
            _set_text(self.text, f"Aucune détection enregistrée pour l'ID {tid}.")
            return
        mid = rows[len(rows) // 2]
        prev = rows[len(rows) // 2 - 1] if len(rows) > 1 else None
        detail = xai.explain_detection(mid, prev, mode)
        self.current = ("track", analysis, tid, mid)
        self.last_explanation = summary
        _set_text(self.text, summary.render() + "\n\n" + detail.render())
        pseudo = {"frame_index": mid["frame"], "track_id": tid}
        img, origin = xai.render_event_image(pseudo, analysis, self._tracks(analysis),
                                             resolve_path(analysis["video_path"]))
        self._show_image(img, f"Image {mid['frame']} (milieu du suivi). Fond : {origin}.")

    def _show_image(self, img, note):
        self._image = img
        self.image_note.set(note)
        if img is None:
            self.image_label.configure(image="", text="Aucune image disponible")
            return
        self._render()

    def _render(self):
        self._resize_job = None
        if self._image is None:
            return
        self.app._show_frame(self._image, self.image_label)
        self._photo = self.image_label.image          # référence conservée
        self._shown_size = (self.image_label.winfo_width(), self.image_label.winfo_height())

    def _on_resize(self, event):
        """Redessine l'image à la taille réelle de la zone (première mise en page,
        redimensionnement de la fenêtre)."""
        if self._image is None or (event.width, event.height) == self._shown_size:
            return
        if self._resize_job is not None:
            self.app.after_cancel(self._resize_job)
        self._resize_job = self.app.after(80, self._render)

    # ---------------------------------------------------------------- occlusion
    def occlusion(self):
        if self.current is None or self.worker.busy():
            messagebox.showinfo("Explicabilité", "Sélectionnez d'abord un événement ou un suivi.")
            return
        if self.current[0] == "event":
            _, event, analysis = self.current
            row, _ = xai.row_of(self._tracks(analysis), event.get("track_id"), event.get("frame_index"))
        else:
            _, analysis, _, row = self.current
        if row is None:
            messagebox.showinfo("Explicabilité", "Pas de détection de véhicule pour cet élément "
                                "(événement sans véhicule ou tracks.csv absent).")
            return
        frame = xai.read_video_frame(resolve_path(analysis["video_path"]), row["frame"])
        model = resolve_path(analysis["model_path"]) if analysis.get("model_path") else None
        if frame is None or model is None or not Path(model).exists():
            messagebox.showinfo("Explicabilité", "Vidéo ou modèle introuvable : carte impossible.")
            return
        self.occl_button.configure(state="disabled")
        self.image_note.set("Calcul de la carte d'occlusion (≈ 37 passages du modèle)…")

        def done(result, error):
            self.occl_button.configure(state="normal")
            if error is not None:
                self.image_note.set(f"Carte d'occlusion impossible : {error}")
                return
            self.last_occlusion = result
            self._show_image(result["overlay"], xai.occlusion_summary(result))
        self.worker.start(lambda: xai.occlusion_map(model, frame, row["bbox"], row["class"]), done)

    def cancel(self):
        self.worker.cancel()
        if self._resize_job is not None:
            try:
                self.app.after_cancel(self._resize_job)
            except tk.TclError:
                pass
            self._resize_job = None
