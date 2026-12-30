"""Page « User Management » : gestion des comptes, réservée à l'administrateur
(membre 4 ; création le 29/12/2026, refonte visuelle le 29/12/2026).

La page n'est construite que pour une session administrateur ; chaque action
repasse quand même par ``AuthService`` (permission ``users.manage`` revérifiée
en base à chaque appel), qui applique aussi les règles métier : identifiant
unique et valide, politique de mot de passe, pas de désactivation ni de
changement de rôle de son propre compte, toujours au moins un administrateur
actif. L'interface ne fait qu'afficher le résultat ; elle ne lit jamais les
hashes (``AuthStore.list_users`` ne les renvoie pas).

Présentation :
- en-tête avec compteurs et bouton « + Ajouter un utilisateur » ;
- tableau Nom complet | Identifiant | Rôle | Statut | Actions, avec badges de
  rôle et de statut, boutons Modifier et Désactiver / Réactiver par ligne ;
- formulaire dans une fenêtre dédiée (``UserDialog``) pour créer ou modifier ;
- tableau et journal rafraîchis après chaque opération.
"""
import tkinter as tk
from datetime import datetime
from tkinter import ttk

from . import auth
from . import ui_theme as theme

# Ordre du menu déroulant demandé : Administrateur puis Opérateur ; par défaut
# Opérateur (le rôle le moins privilégié).
ROLE_CHOICES = [auth.ROLE_LABELS[auth.ADMIN], auth.ROLE_LABELS[auth.OPERATOR]]
DEFAULT_ROLE_LABEL = auth.ROLE_LABELS[auth.OPERATOR]
ROLE_FROM_LABEL = {v: k for k, v in auth.ROLE_LABELS.items()}
ACTION_FR = {"login": "connexion", "logout": "déconnexion", "login_failed": "échec de connexion",
             "login_refused": "connexion refusée", "access_denied": "accès refusé",
             "user_created": "compte créé", "user_updated": "compte modifié",
             "user_disabled": "compte désactivé", "user_enabled": "compte réactivé",
             "password_reset": "mot de passe réinitialisé",
             "demo_accounts_created": "comptes de démonstration créés",
             "demo_accounts_reset": "comptes de démonstration réinitialisés"}

# Badges : (texte, couleur du texte, fond)
ROLE_BADGES = {auth.ADMIN: ("Administrateur", "#67e8f9", "#0b3440"),
               auth.OPERATOR: ("Opérateur", "#c4b5fd", "#2a2350")}
STATUS_BADGES = {"active": ("● Actif", "#4ade80", "#0f2f1f"),
                 "disabled": ("● Désactivé", "#94a3b8", "#1e293b"),
                 "locked": ("● Verrouillé", "#fbbf24", "#3a2a0b")}
# Résumé lisible ; le détail fait foi dans auth.ROLE_PERMISSIONS (et docs/AUTHENTIFICATION.md).
_ADMIN_ONLY = sorted(auth.ROLE_PERMISSIONS[auth.ADMIN] - auth.ROLE_PERMISSIONS[auth.OPERATOR],
                     key=list(auth.PERMISSION_LABELS).index)
ROLE_SUMMARY = {
    auth.ADMIN: "Toutes les permissions de l'opérateur, plus : "
                + " ; ".join(auth.PERMISSION_LABELS[p] for p in _ADMIN_ONLY) + ".",
    auth.OPERATOR: "Analyses vidéo, résultats, alertes et leur qualification, explicabilité, "
                   "assistant RAG, historique, exports CSV/PDF. Pas de paramètres ni de comptes."}
COLUMNS = (("Nom complet", 3), ("Identifiant", 2), ("Rôle", 2), ("Statut", 2), ("Actions", 3))
ROW_BG, ROW_ALT, ROW_HOVER = theme.PANEL, "#0f1a2b", theme.HOVER


def to_role(value):
    """Accepte « Administrateur » / « Opérateur » ou ``admin`` / ``operator``."""
    return ROLE_FROM_LABEL.get(value, value)


def user_status(user, now=None):
    now = datetime.now().timestamp() if now is None else now
    if not user["active"]:
        return "disabled"
    if user["locked_until"] and user["locked_until"] > now:
        return "locked"
    return "active"


class UsersPage:
    def __init__(self, app):
        self.app = app
        self.service = app.auth
        self.fonts = app.fonts
        self.frame = app._page("users", "User Management",
                               "Comptes et rôles, réservé à l'administrateur. Les mots de passe sont "
                               "stockés uniquement sous forme de hash Argon2id et ne sont jamais affichés.")
        self.add_btn = tk.Button(self.frame.actions, text="+  Ajouter un utilisateur",
                                 command=self.open_create_dialog, bg=theme.ACCENT, fg="#04202a",
                                 activebackground="#67e8f9", activeforeground="#04202a", relief="flat",
                                 bd=0, padx=16, pady=7, cursor="hand2", font=self.fonts.semibold)
        self.add_btn.pack(side="right")
        _hover(self.add_btn, theme.ACCENT, "#67e8f9")

        # ---- compteurs
        stats = ttk.Frame(self.frame)
        stats.pack(fill="x", pady=(0, 6))
        self.kpis = {}
        for col, (key, title) in enumerate((("total", "Comptes"), ("active", "Actifs"),
                                            ("admins", "Administrateurs actifs"),
                                            ("operators", "Opérateurs actifs"))):
            self.kpis[key] = app._kpi(stats, title, col)[0]
            stats.columnconfigure(col, weight=1, uniform="kpi")

        # ---- message de résultat (bandeau)
        self.message = tk.StringVar(value="")
        self.banner = tk.Frame(self.frame, bg=theme.BG)
        self.banner.pack(fill="x", pady=(4, 2))
        self.message_label = tk.Label(self.banner, textvariable=self.message, bg=theme.BG,
                                      fg=theme.GREEN, font=self.fonts.semibold, anchor="w",
                                      justify="left", padx=12, pady=6)
        self.message_ok = True

        # ---- tableau des comptes
        card = app._card(self.frame, "Comptes")
        card.outer.pack(fill="both", expand=True, pady=5)
        head = tk.Frame(card, bg=theme.PANEL_2)
        head.pack(fill="x")
        self._grid_columns(head)
        for col, (title, _w) in enumerate(COLUMNS):
            tk.Label(head, text=title.upper(), bg=theme.PANEL_2, fg=theme.MUTED, anchor="w",
                     font=(self.fonts.small[0], 9, "bold"), padx=14, pady=8).grid(row=0, column=col,
                                                                                 sticky="ew")
        holder = tk.Frame(card, bg=theme.PANEL)
        holder.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(holder, bg=theme.PANEL, highlightthickness=0, bd=0, height=230)
        sb = ttk.Scrollbar(holder, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = tk.Frame(self.canvas, bg=theme.PANEL)
        self._body_win = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.body.bind("<Configure>",
                       lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>",
                         lambda e: self.canvas.itemconfigure(self._body_win, width=e.width))
        self.rows = {}
        self.canvas.bind("<Enter>", lambda e: self.canvas.bind_all("<MouseWheel>", self._wheel))
        self.canvas.bind("<Leave>", lambda e: self.canvas.unbind_all("<MouseWheel>"))

        # ---- bas : journal + rôles
        bottom = ttk.Frame(self.frame)
        bottom.pack(fill="x")                    # le tableau des comptes prend la hauteur libre
        log_card = app._card(bottom, "Journal d'authentification (50 derniers)")
        log_card.outer.pack(side="left", fill="both", expand=True, padx=(0, 5), pady=5)
        box, self.log_tree = app._tree(log_card, (("at", "Date"), ("user", "Compte"),
                                                  ("action", "Action"), ("detail", "Détail")),
                                       (150, 110, 170, 300), height=4)
        box.pack(fill="both", expand=True)
        perms = app._card(bottom, "Rôles et permissions")
        perms.outer.pack(side="left", fill="y", padx=(5, 0), pady=5)
        for role in (auth.ADMIN, auth.OPERATOR):
            text, fg, bg = ROLE_BADGES[role]
            tk.Label(perms, text=text, fg=fg, bg=bg, font=(self.fonts.small[0], 9, "bold"),
                     padx=8, pady=2).pack(anchor="w", pady=(6, 2))
            ttk.Label(perms, style="Muted.TLabel", wraplength=400, justify="left",
                      text=ROLE_SUMMARY[role]).pack(anchor="w")
        self.dialog = None
        self.refresh()

    # ---------------------------------------------------------------- affichage
    @staticmethod
    def _grid_columns(frame):
        for col, (_title, weight) in enumerate(COLUMNS):
            frame.columnconfigure(col, weight=weight, uniform="users")

    def _wheel(self, event):
        self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def _say(self, text, ok):
        self.message.set(text)
        self.message_ok = ok
        if not text:
            self.message_label.pack_forget()
            return
        fg, bg = ("#4ade80", "#0f2f1f") if ok else ("#fca5a5", "#3b1418")
        self.banner.configure(bg=bg)
        self.message_label.configure(fg=fg, bg=bg, text=("✓  " if ok else "⚠  ") + text,
                                     textvariable="")
        self.message_label.pack(fill="x")

    def _badge(self, parent, spec, bg):
        text, fg, badge_bg = spec
        cell = tk.Frame(parent, bg=bg)
        tk.Label(cell, text=text, fg=fg, bg=badge_bg, font=(self.fonts.small[0], 9, "bold"),
                 padx=9, pady=2).pack(side="left")
        return cell

    def _row(self, index, user):
        me = self.app.session is not None and user["id"] == self.app.session.user_id
        bg = ROW_ALT if index % 2 else ROW_BG
        row = tk.Frame(self.body, bg=bg)
        row.pack(fill="x")
        self._grid_columns(row)
        status = user_status(user, self.service.wall())   # même horloge que le verrouillage
        name = tk.Label(row, text=user["full_name"] + ("   (vous)" if me else ""), bg=bg, fg=theme.TEXT,
                        anchor="w", font=self.fonts.semibold, padx=14, pady=11)
        name.grid(row=0, column=0, sticky="ew")
        login = tk.Label(row, text=user["username"], bg=bg, fg=theme.MUTED, anchor="w",
                         font=self.fonts.mono, padx=14)
        login.grid(row=0, column=1, sticky="ew")
        role_cell = self._badge(row, ROLE_BADGES.get(user["role"], (user["role"], theme.TEXT, bg)), bg)
        role_cell.grid(row=0, column=2, sticky="w", padx=14)
        status_cell = self._badge(row, STATUS_BADGES[status], bg)
        status_cell.grid(row=0, column=3, sticky="w", padx=14)
        actions = tk.Frame(row, bg=bg)
        actions.grid(row=0, column=4, sticky="w", padx=10)
        edit_btn = ttk.Button(actions, text="Modifier", style="Ghost.TButton",
                              command=lambda uid=user["id"]: self.open_edit_dialog(uid))
        edit_btn.pack(side="left", padx=(0, 6))
        toggle_btn = ttk.Button(actions, text="Désactiver" if user["active"] else "Réactiver",
                                command=lambda uid=user["id"]: self.toggle_active(uid))
        toggle_btn.pack(side="left")
        if me:                    # refusé de toute façon par AuthService.set_active
            toggle_btn.state(["disabled"])
        tk.Frame(self.body, bg=theme.BORDER, height=1).pack(fill="x")
        widgets = [row, name, login, role_cell, status_cell, actions]
        for w in widgets:
            w.bind("<Enter>", lambda e, ws=widgets: _paint(ws, ROW_HOVER), add="+")
            w.bind("<Leave>", lambda e, ws=widgets, c=bg: _paint(ws, c), add="+")
        return {"frame": row, "username": user["username"], "status": status, "role": user["role"],
                "role_text": ROLE_BADGES.get(user["role"], (user["role"],))[0],
                "status_text": STATUS_BADGES[status][0], "edit_btn": edit_btn,
                "toggle_btn": toggle_btn, "me": me}

    def refresh(self):
        """Relit la base et reconstruit le tableau, les compteurs et le journal."""
        for child in self.body.winfo_children():
            child.destroy()
        users = self.service.store.list_users()
        self.rows = {u["id"]: self._row(i, u) for i, u in enumerate(users)}
        active = [u for u in users if u["active"]]
        self.kpis["total"].set(str(len(users)))
        self.kpis["active"].set(str(len(active)))
        self.kpis["admins"].set(str(sum(u["role"] == auth.ADMIN for u in active)))
        self.kpis["operators"].set(str(sum(u["role"] == auth.OPERATOR for u in active)))
        self.log_tree.delete(*self.log_tree.get_children())
        for row in self.service.store.recent_log(50):
            self.log_tree.insert("", "end", values=(row["at"].replace("T", " "), row["username"] or "—",
                                                    ACTION_FR.get(row["action"], row["action"]),
                                                    row["detail"]))
        self.app._stripe(self.log_tree)

    # ---------------------------------------------------------------- fenêtres
    def _close_dialog(self):
        if self.dialog is not None:
            try:
                self.dialog.destroy()
            except tk.TclError:
                pass
        self.dialog = None

    def open_create_dialog(self):
        if not self.app.require(auth.USERS_MANAGE):
            return None
        self._close_dialog()
        self.dialog = UserDialog(self, None)
        return self.dialog

    def open_edit_dialog(self, user_id):
        if not self.app.require(auth.USERS_MANAGE):
            return None
        user = self.service.store.get(int(user_id))
        if user is None:
            self._say("Ce compte n'existe plus.", False)
            self.refresh()
            return None
        self._close_dialog()
        self.dialog = UserDialog(self, user)
        return self.dialog

    # ---------------------------------------------------------------- actions
    def _run(self, action, success):
        """Exécute une action de gestion. Retourne (ok, message). Les règles sont
        vérifiées par AuthService ; ici on ne fait que traduire le résultat."""
        if not self.app.require(auth.USERS_MANAGE):
            return False, "Accès refusé."
        try:
            action()
        except (auth.AccountError, auth.PermissionDenied) as exc:
            self._say(str(exc), False)
            return False, str(exc)
        except auth.SessionExpired as exc:
            self.app.session_lost(str(exc))
            return False, str(exc)
        self._say(success, True)
        self.refresh()
        return True, success

    @staticmethod
    def _check_pair(password, confirm, required):
        if not password and not confirm and not required:
            return None
        if not password:
            raise auth.AccountError("Saisissez un mot de passe.")
        if password != confirm:
            raise auth.AccountError("La confirmation ne correspond pas au mot de passe.")
        return password

    def create_user(self, full_name, username, password, confirm, role=DEFAULT_ROLE_LABEL):
        """Crée un compte (Administrateur ou Opérateur). Retourne (ok, message)."""
        name = (username or "").strip().lower()

        def action():
            auth.check_full_name(full_name, required=True)      # avant les mots de passe
            pwd = self._check_pair(password, confirm, required=True)
            self.service.create_user(self.app.session, name, full_name, to_role(role), pwd,
                                     require_full_name=True)
        label = auth.ROLE_LABELS.get(to_role(role), role)
        return self._run(action, f"Compte « {name} » créé ({label}). Il peut se connecter dès maintenant.")

    def update_user(self, user_id, full_name, role, password="", confirm=""):
        """Modifie nom et rôle, et le mot de passe s'il est saisi. Retourne (ok, message)."""
        def action():
            auth.check_full_name(full_name, required=True)
            pwd = self._check_pair(password, confirm, required=False)
            self.service.update_user(self.app.session, int(user_id), full_name, to_role(role),
                                     require_full_name=True)
            if pwd is not None:
                self.service.reset_password(self.app.session, int(user_id), pwd)
        user = self.service.store.get(int(user_id))
        return self._run(action, f"Compte « {user['username'] if user else user_id} » mis à jour.")

    def toggle_active(self, user_id):
        """Désactive un compte actif, réactive un compte désactivé. Retourne (ok, message)."""
        user = self.service.store.get(int(user_id))

        def action():
            if user is None:
                raise auth.AccountError("Ce compte n'existe plus.")
            self.service.set_active(self.app.session, user["id"], not user["active"])
        verb = "réactivé" if user is not None and not user["active"] else "désactivé"
        return self._run(action, f"Compte « {user['username'] if user else user_id} » {verb}.")


class UserDialog(tk.Toplevel):
    """Formulaire de création (``user=None``) ou de modification d'un compte."""

    def __init__(self, page, user):
        super().__init__(page.app)
        self.page = page
        self.user = user
        self.editing = user is not None
        f = page.fonts
        self.title("Modifier un utilisateur" if self.editing else "Ajouter un utilisateur")
        self.configure(bg=theme.PANEL)
        self.resizable(False, False)
        self.transient(page.app)
        self.full_name = tk.StringVar(value=user["full_name"] if user else "")
        self.username = tk.StringVar(value=user["username"] if user else "")
        self.password = tk.StringVar()
        self.confirm = tk.StringVar()
        self.role = tk.StringVar(value=auth.ROLE_LABELS[user["role"]] if user else DEFAULT_ROLE_LABEL)
        self.error = tk.StringVar(value="")

        top = tk.Frame(self, bg=theme.PANEL, padx=28, pady=22)
        top.pack(fill="both", expand=True)
        tk.Frame(top, bg=theme.ACCENT, height=3, width=60).pack(anchor="w", pady=(0, 12))
        tk.Label(top, text=self.title(), bg=theme.PANEL, fg=theme.TEXT, font=f.title,
                 anchor="w").pack(anchor="w")
        tk.Label(top, bg=theme.PANEL, fg=theme.MUTED, font=f.small, anchor="w", justify="left",
                 text=("Identifiant non modifiable. Laisser le mot de passe vide pour le conserver."
                       if self.editing else
                       "Le compte est enregistré dans la base locale ; le mot de passe est haché "
                       "(Argon2id).")).pack(anchor="w", pady=(2, 14))
        form = tk.Frame(top, bg=theme.PANEL)
        form.pack(fill="x")
        self.name_entry = self._entry(form, "Nom complet", self.full_name, 0)
        self.username_entry = self._entry(form, "Identifiant", self.username, 1)
        if self.editing:
            self.username_entry.state(["disabled"])
        pwd_title = "Nouveau mot de passe (facultatif)" if self.editing else "Mot de passe"
        self.password_entry = self._entry(form, pwd_title, self.password, 2, show="•")
        self.confirm_entry = self._entry(form, "Confirmer le mot de passe", self.confirm, 3, show="•")
        tk.Label(form, text="Rôle", bg=theme.PANEL, fg="#dbe7f5", font=f.semibold,
                 anchor="w").grid(row=8, column=0, sticky="w", pady=(10, 4))
        self.role_box = ttk.Combobox(form, textvariable=self.role, values=ROLE_CHOICES,
                                     state="readonly", width=40, font=f.body)
        self.role_box.grid(row=9, column=0, sticky="ew", ipady=4)
        if self.editing and page.app.session is not None and user["id"] == page.app.session.user_id:
            self.role_box.state(["disabled"])      # refusé aussi par AuthService.update_user
        form.columnconfigure(0, weight=1)
        tk.Label(top, bg=theme.PANEL, fg=theme.MUTED, font=f.small, anchor="w", justify="left",
                 wraplength=420,
                 text=f"Mot de passe : au moins {auth.PASSWORD_MIN_LENGTH} caractères, une lettre et un "
                      "chiffre, sans l'identifiant.").pack(anchor="w", pady=(10, 0))
        self.error_label = tk.Label(top, textvariable=self.error, bg=theme.PANEL, fg="#fca5a5",
                                    font=f.small, anchor="w", justify="left", wraplength=420)
        self.error_label.pack(anchor="w", fill="x", pady=(8, 0))
        buttons = tk.Frame(top, bg=theme.PANEL)
        buttons.pack(fill="x", pady=(14, 0))
        self.submit_btn = tk.Button(buttons, text="Enregistrer" if self.editing else "Créer le compte",
                                    command=self.submit, bg=theme.ACCENT, fg="#04202a",
                                    activebackground="#67e8f9", activeforeground="#04202a",
                                    relief="flat", bd=0, padx=18, pady=7, cursor="hand2",
                                    font=f.semibold)
        self.submit_btn.pack(side="right")
        _hover(self.submit_btn, theme.ACCENT, "#67e8f9")
        ttk.Button(buttons, text="Annuler", style="Ghost.TButton",
                   command=self.destroy).pack(side="right", padx=(0, 8))
        self.bind("<Return>", lambda e: self.submit())
        self.bind("<Escape>", lambda e: self.destroy())
        self.update_idletasks()
        px, py = page.app.winfo_rootx(), page.app.winfo_rooty()
        pw, ph = page.app.winfo_width(), page.app.winfo_height()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        self.geometry(f"+{max(0, px + (pw - w) // 2)}+{max(0, py + (ph - h) // 3)}")
        theme.enable_dark_title_bar(self)
        (self.password_entry if self.editing else self.name_entry).focus_set()
        try:
            self.grab_set()                        # modale tant qu'elle est ouverte
        except tk.TclError:
            pass                                   # fenêtre principale non affichée (tests)

    def _entry(self, parent, label, variable, index, show=None):
        tk.Label(parent, text=label, bg=theme.PANEL, fg="#dbe7f5", font=self.page.fonts.semibold,
                 anchor="w").grid(row=index * 2, column=0, sticky="w", pady=(10 if index else 0, 4))
        entry = ttk.Entry(parent, textvariable=variable, width=42, show=show or "",
                          font=self.page.fonts.body)
        entry.grid(row=index * 2 + 1, column=0, sticky="ew", ipady=4)
        return entry

    def submit(self):
        """Valide le formulaire ; succès -> ferme la fenêtre (le tableau est déjà rafraîchi)."""
        if self.editing:
            ok, msg = self.page.update_user(self.user["id"], self.full_name.get(), self.role.get(),
                                            self.password.get(), self.confirm.get())
        else:
            ok, msg = self.page.create_user(self.full_name.get(), self.username.get(),
                                            self.password.get(), self.confirm.get(), self.role.get())
        if not ok:
            self.error.set(msg)
            self.password.set("")
            self.confirm.set("")
            if self.winfo_exists():
                self.password_entry.focus_set()
            return False
        self.page.dialog = None
        self.destroy()
        return True


def _hover(button, normal, over):
    button.bind("<Enter>", lambda e: str(button["state"]) != "disabled" and button.configure(bg=over))
    button.bind("<Leave>", lambda e: button.configure(bg=normal))


def _paint(widgets, color):
    for w in widgets:
        try:
            w.configure(bg=color)
            for child in w.winfo_children():
                if isinstance(child, tk.Label) and child.cget("bg") in (ROW_BG, ROW_ALT, ROW_HOVER):
                    child.configure(bg=color)
                elif isinstance(child, tk.Frame):
                    child.configure(bg=color)
        except tk.TclError:
            pass
