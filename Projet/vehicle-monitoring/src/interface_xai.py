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


# ======================================================================
class AssistantTab:
    def __init__(self, app):
        self.app = app
        self.index = None
        self.worker = _Worker(app)
        tab = app._page("assistant", "Assistant RAG",
                        "Questions sur le système, ses règles et les résultats réels enregistrés. "
                        "Chaque réponse cite ses sources (documents indexés, données de la base) ; "
                        "rien n'est inventé.")
        self.frame = tab

        top = app._card(tab, padding=(14, 10))
        top.outer.pack(fill="x")
        ttk.Label(top, text="Question :", style="Panel.TLabel").pack(side="left")
        self.question_var = tk.StringVar()
        entry = ttk.Entry(top, textvariable=self.question_var, width=70)
        entry.pack(side="left", padx=4, fill="x", expand=True)
        entry.bind("<Return>", lambda e: self.ask())
        self.ask_button = ttk.Button(top, text="Poser la question", style="Accent.TButton",
                                     command=self.ask)
        self.ask_button.pack(side="left", padx=4)
        opts = ttk.Frame(tab, padding=(0, 8))
        opts.pack(fill="x")
        ttk.Label(opts, text="Documents :").pack(side="left")
        self.category = ttk.Combobox(opts, state="readonly", width=20, values=list(CATEGORY_CHOICES))
        self.category.current(0)
        self.category.pack(side="left", padx=4)
        ttk.Label(opts, text="Analyse interrogée :").pack(side="left", padx=(12, 0))
        self.analysis = ttk.Combobox(opts, state="readonly", width=36, values=[LATEST])
        self.analysis.current(0)
        self.analysis.pack(side="left", padx=4)
        self.mode_var = tk.StringVar()
        ttk.Label(opts, textvariable=self.mode_var, style="PageMuted.TLabel").pack(side="right")

        body = ttk.Frame(tab)
        body.pack(fill="both", expand=True)
        side_outer = ttk.Frame(body, width=500)
        side_outer.pack(side="right", fill="y", padx=(10, 0))
        side_outer.pack_propagate(False)
        answer = app._card(body, "Réponse", padding=(14, 10))
        answer.outer.pack(side="left", fill="both", expand=True)
        f, self.answer_text = _text_widget(answer)
        f.pack(fill="both", expand=True)
        side = app._card(side_outer, "Sources documentaires indexées", padding=(14, 10))
        side.outer.pack(fill="both", expand=True)
        f, self.sources_tree = app._tree(side, [("doc", "Document"), ("cat", "Catégorie"),
                                                ("status", "Statut"), ("n", "Passages")],
                                         [200, 95, 95, 60], 14)
        f.pack(fill="both", expand=True, pady=4)
        self.index_var = tk.StringVar(value="Index : non chargé")
        ttk.Label(side, textvariable=self.index_var, style="Panel.TLabel", wraplength=450,
                  justify="left").pack(anchor="w")
        row = ttk.Frame(side, style="Panel.TFrame")
        row.pack(fill="x", pady=4)
        self.build_button = ttk.Button(row, text="Construire / mettre à jour l'index",
                                       command=self.build_index)
        self.build_button.pack(side="left", padx=2)
        ttk.Button(row, text="Ouvrir le document", command=self.open_document).pack(side="left", padx=2)
        _set_text(self.answer_text,
                  "Exemples de questions :\n"
                  "  • sur les résultats de l'analyse choisie : « Combien de véhicules ont été "
                  "comptés ? », « Quelles catégories ont été détectées ? », « Quelles alertes ont "
                  "été générées ? », « Fais le bilan de la scène. » ;\n"
                  "  • sur un véhicule ou un événement : « Pourquoi le véhicule ID 7 a-t-il reçu "
                  "une alerte ? » ;\n"
                  "  • sur les règles et le fonctionnement : « Quelle est la règle du feu rouge ? ».\n\n"
                  "Les chiffres viennent toujours de la base de l'analyse (jamais d'un modèle de "
                  "langage) ; les documents indexés servent à citer les règles. "
                  "Les alertes sont des alertes POTENTIELLES, à "
                  "vérifier par un humain.")
        self.load_index()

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
            self.index = rag.RagIndex.load(rag_cfg, PROJECT_ROOT)
        except rag.RagError as exc:
            self.index = None
            self.index_var.set(f"Index : {exc}")
            self.sources_tree.delete(*self.sources_tree.get_children())
            return
        self.refresh_sources()

    def refresh_sources(self):
        self.sources_tree.delete(*self.sources_tree.get_children())
        if self.index is None:
            return
        meta = self.index.store.meta
        for d in meta["documents"]:
            self.sources_tree.insert("", "end", iid=d["path"], values=(
                d["path"], rag.CATEGORY_SHORT[d["category"]], d["status"], d["chunks"]))
        for m in meta.get("missing", []):
            self.sources_tree.insert("", "end", values=(m["path"], rag.CATEGORY_SHORT[m["category"]],
                                                        "absent", 0))
        cats = meta["by_category"]
        self.index_var.set(
            f"Index du {meta['created_at'].replace('T', ' ')} : {meta['chunk_count']} passages "
            f"(technique {cats['technique']}, réglementaire {cats['reglementaire']}, "
            f"pédagogique {cats['pedagogique']})."
            + ("" if cats["reglementaire"] else " Aucun document réglementaire indexé."))

    def build_index(self):
        if not self.app.require(auth.RAG_REBUILD):
            return
        rag_cfg = self._rag_cfg()
        if rag_cfg is None or self.worker.busy():
            return
        self.build_button.configure(state="disabled")
        self.index_var.set("Construction de l'index en cours…")

        def done(result, error):
            self.build_button.configure(state="normal")
            if error is not None:
                self.index_var.set(f"Échec de la construction : {error}")
                return
            self.index = result
            self.refresh_sources()
            self.app.status_var.set("Index documentaire reconstruit.")
        self.worker.start(lambda: rag.RagIndex.build(rag_cfg, PROJECT_ROOT), done)

    def open_document(self):
        sel = self.sources_tree.selection()
        if not sel:
            messagebox.showinfo("Sources", "Sélectionnez d'abord un document.")
            return
        path = PROJECT_ROOT / self.sources_tree.item(sel[0], "values")[0]
        if path.exists():
            self.app._open_path(path)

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
        _set_text(self.answer_text, "Recherche en cours…")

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
                _set_text(self.answer_text, f"Erreur : {error}")
                return
            self.last_reply = reply
            _set_text(self.answer_text, reply.render())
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
