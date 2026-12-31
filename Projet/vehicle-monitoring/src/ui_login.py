"""Page de connexion (membre 4 ; refonte visuelle du 29/12/2026).

Fenêtre Tk autonome affichée avant l'application ; elle se ferme dès qu'une
session est ouverte (``LoginWindow.session``). La fermer sans se connecter
quitte l'application.

Présentation :
- arrière-plan local ``assets/login/background.jpg`` (aucun accès réseau), une
  vraie image de la vidéo E18 Lysaker annotée par le système (voir
  ``tools/generer_fond_connexion.py``), recadrée sans déformation (« cover ») ;
- voile sombre, plus dense à gauche (texte) ; carte de connexion en verre dépoli
  (fond flouté et assombri) à droite, composée avec Pillow à chaque taille de
  fenêtre ;
- zone gauche : présentation du projet ; zone droite : formulaire.

Le contrôle des identifiants reste celui de ``auth.AuthService.login`` : la
page ne fait qu'afficher le résultat.
"""
import tkinter as tk
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageTk

from . import auth
from . import ui_theme as theme

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKGROUND_PATH = PROJECT_ROOT / "assets" / "login" / "background.jpg"

TITLE = "AI TRAFFIC MONITORING SYSTEM"
SUBTITLE = "Intelligent Vehicle Detection & Traffic Analysis"
PITCH = ("Advanced computer vision for vehicle detection, tracking, counting and traffic "
         "violation monitoring.")
FEATURES = (("\uE8B3", "YOLO Detection", "véhicules détectés image par image"),
            ("\uE81D", "Vehicle Tracking", "identifiants ByteTrack, trajectoires"),
            ("\uE9D2", "Traffic Analytics", "comptage par catégorie et par sens"),
            ("\uE730", "Violation Monitoring", "feu rouge, contresens, vitesse"))
FOOTER = "AI Traffic Monitoring System | Computer Vision & Artificial Intelligence"
CARD_TITLE = "Welcome Back"
CARD_SUBTITLE = "Connectez-vous à votre espace de supervision"
DEFAULT_NOTICE = ("Deux rôles : Administrateur (accès complet) et Opérateur (analyses, "
                  "alertes, rapports).")

MIN_SIZE = (1000, 640)
FIELD_BG = "#0c1628"
FIELD_BORDER = "#24344f"
ICON_USER, ICON_LOCK, ICON_EYE, ICON_EYE_OFF = "\uE77B", "\uE72E", "\uE7B3", "\uED1A"


# ====================================================================== rendu (sans Tk)
def cover_crop(img, width, height):
    """Redimensionne ``img`` pour COUVRIR width x height sans déformation
    (même rapport largeur/hauteur), puis recadre au centre."""
    width, height = max(1, int(width)), max(1, int(height))
    scale = max(width / img.width, height / img.height)
    w, h = max(width, round(img.width * scale)), max(height, round(img.height * scale))
    resized = img.resize((w, h), Image.LANCZOS)
    left, top = (w - width) // 2, (h - height) // 2
    return resized.crop((left, top, left + width, top + height))


def scale_factor(width, height):
    return max(0.78, min(1.3, min(width / 1600, height / 900)))


def layout(width, height):
    """Positions (pixels) de toutes les zones pour une taille de fenêtre."""
    s = scale_factor(width, height)
    margin = int(64 * s)
    card_w = int(min(470 * s, width * 0.40))
    card_h = int(min(468 * s, height - 2 * margin - 30 * s))
    cx1 = width - margin - card_w
    cy1 = max(int(28 * s), (height - card_h) // 2 - int(14 * s))
    card = (cx1, cy1, cx1 + card_w, cy1 + card_h)
    left = (margin, margin, cx1 - int(48 * s), height - margin)
    pad = int(36 * s)
    field_h = int(46 * s)
    inner = (card[0] + pad, card[2] - pad)
    y = card[1] + pad
    fields = {
        "title": y,
        "subtitle": y + int(46 * s),
        "user_label": y + int(100 * s),
        "user": (inner[0], y + int(124 * s), inner[1], y + int(124 * s) + field_h),
        "pass_label": y + int(190 * s),
        "pass": (inner[0], y + int(214 * s), inner[1], y + int(214 * s) + field_h),
        "error": y + int(276 * s),
        "button": (inner[0], y + int(318 * s), inner[1], y + int(318 * s) + int(50 * s)),
        "notice": y + int(392 * s),
    }
    return {"scale": s, "card": card, "left": left, "inner": inner, "footer": height - int(24 * s),
            **fields}


def compose_background(source, width, height, lay):
    """Image de fond finale : couverture, voile, dégradé gauche, carte en verre dépoli."""
    if source is None:                         # fichier absent : dégradé seul (jamais d'erreur)
        base = Image.new("RGB", (width, height), theme.BG)
    else:
        base = cover_crop(source, width, height).convert("RGB")
    x1, y1, x2, y2 = lay["card"]
    # verre dépoli : flou sous la carte
    region = base.crop((x1, y1, x2, y2)).filter(ImageFilter.GaussianBlur(14))
    base.paste(region, (x1, y1))
    img = base.convert("RGBA")
    veil = Image.new("RGBA", (width, height), (4, 9, 20, 0))
    d = ImageDraw.Draw(veil)
    d.rectangle([0, 0, width, height], fill=(4, 9, 20, 95))               # voile général
    split = int(width * 0.62)
    for x in range(0, split, 4):                                         # dégradé gauche (texte)
        a = 95 + int(150 * (1 - x / split) ** 1.4)          # remplace le voile : >= 95
        d.rectangle([x, 0, x + 4, height], fill=(3, 7, 16, a))
    fh = int(70 * lay["scale"])
    for i in range(fh):                                                  # pied de page
        d.line([(0, height - fh + i), (width, height - fh + i)], fill=(3, 7, 16, max(95, int(190 * i / fh))))
    img = Image.alpha_composite(img, veil)
    card = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    c = ImageDraw.Draw(card)
    r = int(18 * lay["scale"])
    c.rounded_rectangle([x1, y1, x2, y2], radius=r, fill=(9, 17, 33, 210),
                        outline=(34, 211, 238, 95), width=1)
    c.line([(x1 + r, y1 + 1), (x2 - r, y1 + 1)], fill=(103, 232, 249, 150), width=2)
    # puces des fonctionnalités (zone gauche)
    for box in feature_boxes(lay):
        c.rounded_rectangle(box, radius=int(12 * lay["scale"]), fill=(10, 22, 42, 215),
                            outline=(34, 211, 238, 55), width=1)
    return Image.alpha_composite(img, card).convert("RGB")


def feature_boxes(lay):
    s = lay["scale"]
    lx1, _ly1, lx2, _ly2 = lay["left"]
    w = min(int(300 * s), (lx2 - lx1 - int(16 * s)) // 2)
    h = int(74 * s)
    top = lay["card"][1] + int(300 * s)
    boxes = []
    for i in range(len(FEATURES)):
        col, row = i % 2, i // 2
        x = lx1 + col * (w + int(16 * s))
        y = top + row * (h + int(14 * s))
        boxes.append((x, y, x + w, y + h))
    return boxes


def load_background(path=BACKGROUND_PATH):
    """Image locale ; None si le fichier manque ou est illisible (la page s'affiche quand même)."""
    try:
        with Image.open(path) as im:
            return im.convert("RGB")
    except (OSError, ValueError):
        return None


# ====================================================================== fenêtre
class LoginWindow(tk.Tk):
    def __init__(self, service, notice=""):
        super().__init__()
        self.service = service
        self.session = None
        self.notice = notice or DEFAULT_NOTICE
        self.title("Connexion — AI Traffic Monitoring System")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = max(MIN_SIZE[0], min(1500, int(sw * 0.82))), max(MIN_SIZE[1], min(900, int(sh * 0.82)))
        self.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 3)}")
        self.minsize(*MIN_SIZE)
        self.fonts = theme.apply_theme(self)
        self.source = load_background()
        self.username = tk.StringVar()
        self.password = tk.StringVar()
        self.error = tk.StringVar(value="")
        self.show_var = tk.BooleanVar(value=False)
        self.busy = False
        self._photo = None
        self._size = None
        self._resize_job = None
        self._submit_job = None
        self.canvas = tk.Canvas(self, highlightthickness=0, bd=0, bg=theme.BG)
        self.canvas.pack(fill="both", expand=True)
        self._build_widgets()
        self.error.trace_add("write", lambda *_: self._draw_error())
        self.bind("<Return>", lambda e: self.submit())
        self.bind("<KP_Enter>", lambda e: self.submit())
        self.canvas.bind("<Configure>", self._on_configure)
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.update_idletasks()
        self.render()
        self.user_entry.focus_set()
        theme.enable_dark_title_bar(self)

    # ---------------------------------------------------------------- widgets
    def _field(self, icon, variable, show=None):
        frame = tk.Frame(self.canvas, bg=FIELD_BG, highlightthickness=1,
                         highlightbackground=FIELD_BORDER, highlightcolor=theme.ACCENT)
        icon_font = (self.fonts.icon_family, 13) if self.fonts.icon_family else self.fonts.body
        tk.Label(frame, text=icon if self.fonts.icon_family else "", bg=FIELD_BG, fg=theme.ACCENT,
                 font=icon_font, width=3).pack(side="left", fill="y")
        entry = tk.Entry(frame, textvariable=variable, bg=FIELD_BG, fg=theme.TEXT, relief="flat",
                         insertbackground=theme.ACCENT, font=self.fonts.body, bd=0,
                         disabledbackground=FIELD_BG, show=show or "")
        entry.pack(side="left", fill="both", expand=True, padx=(0, 10))
        entry.bind("<FocusIn>", lambda e: frame.configure(highlightbackground=theme.ACCENT))
        entry.bind("<FocusOut>", lambda e: frame.configure(highlightbackground=FIELD_BORDER))
        return frame, entry

    def _build_widgets(self):
        self.user_frame, self.user_entry = self._field(ICON_USER, self.username)
        self.pass_frame, self.pass_entry = self._field(ICON_LOCK, self.password, show="•")
        eye_font = (self.fonts.icon_family, 12) if self.fonts.icon_family else self.fonts.small
        self.eye_btn = tk.Button(self.pass_frame, text=ICON_EYE if self.fonts.icon_family else "Voir",
                                 font=eye_font, bg=FIELD_BG, fg=theme.MUTED, activebackground=FIELD_BG,
                                 activeforeground=theme.ACCENT, relief="flat", bd=0, cursor="hand2",
                                 command=self.toggle_password, takefocus=0)
        self.eye_btn.pack(side="right", padx=(0, 8))
        self.login_btn = tk.Button(self.canvas, text="Se connecter", command=self.submit,
                                   bg=theme.ACCENT, fg="#04202a", activebackground="#67e8f9",
                                   activeforeground="#04202a", disabledforeground="#0b3b47",
                                   relief="flat", bd=0, cursor="hand2", font=self.fonts.semibold)
        self.login_btn.bind("<Enter>", lambda e: self.busy or self.login_btn.configure(bg="#67e8f9"))
        self.login_btn.bind("<Leave>", lambda e: self.busy or self.login_btn.configure(bg=theme.ACCENT))

    def toggle_password(self):
        self.show_var.set(not self.show_var.get())
        shown = self.show_var.get()
        self.pass_entry.configure(show="" if shown else "•")
        if self.fonts.icon_family:
            self.eye_btn.configure(text=ICON_EYE_OFF if shown else ICON_EYE)
        else:
            self.eye_btn.configure(text="Masquer" if shown else "Voir")

    # ---------------------------------------------------------------- rendu
    def _on_configure(self, event):
        if getattr(self, "_closing", False):
            return
        if (event.width, event.height) == self._size:
            return
        if self._resize_job is not None:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(60, self.render)

    def _font(self, base, size, weight="normal"):
        return (base[0], max(8, int(round(size * self.lay["scale"]))), weight)

    def render(self):
        """(Re)compose l'arrière-plan et place tous les éléments pour la taille actuelle."""
        if self._resize_job is not None:          # appel direct : le rendu différé est inutile
            try:
                self.after_cancel(self._resize_job)
            except tk.TclError:
                pass
        self._resize_job = None
        w, h = max(self.canvas.winfo_width(), 2), max(self.canvas.winfo_height(), 2)
        if w < 50 or h < 50:                      # fenêtre pas encore dimensionnée
            w, h = self.winfo_reqwidth() or MIN_SIZE[0], self.winfo_reqheight() or MIN_SIZE[1]
            w, h = max(w, MIN_SIZE[0]), max(h, MIN_SIZE[1])
        self._size = (w, h)
        lay = self.lay = layout(w, h)
        self.background = compose_background(self.source, w, h, lay)
        self._photo = ImageTk.PhotoImage(self.background)
        cv = self.canvas
        cv.delete("all")
        cv.create_image(0, 0, image=self._photo, anchor="nw", tags="bg")
        s, f = lay["scale"], self.fonts
        lx1, ly1, lx2, _ = lay["left"]
        text_w = lx2 - lx1
        # ---- zone gauche : présentation
        top = lay["card"][1] + int(10 * s)
        cv.create_text(lx1, top, text="● COMPUTER VISION  ·  YOLO  ·  BYTETRACK", anchor="nw", fill=theme.ACCENT,
                       font=self._font(f.small, 10, "bold"))
        cv.create_text(lx1, top + int(30 * s), text=TITLE, anchor="nw", fill="#ffffff", width=text_w,
                       font=self._font(f.title, 34, "bold"), tags="title")
        tb = cv.bbox("title")
        y = tb[3] + int(10 * s)
        cv.create_text(lx1, y, text=SUBTITLE, anchor="nw", fill="#67e8f9", width=text_w,
                       font=self._font(f.section, 16), tags="subtitle")
        y = cv.bbox("subtitle")[3] + int(16 * s)
        cv.create_line(lx1, y, lx1 + int(80 * s), y, fill=theme.ACCENT, width=max(2, int(3 * s)))
        cv.create_text(lx1, y + int(18 * s), text=PITCH, anchor="nw", fill="#c7d5e8",
                       width=min(text_w, int(560 * s)), font=self._font(f.body, 12), tags="pitch")
        for (glyph, name, detail), (x1, y1, x2, y2) in zip(FEATURES, feature_boxes(lay)):
            cv.create_text(x1 + int(18 * s), (y1 + y2) // 2, text=glyph if f.icon_family else "◆",
                           anchor="w", fill=theme.ACCENT,
                           font=((f.icon_family, max(10, int(20 * s))) if f.icon_family
                                 else self._font(f.body, 14)))
            cv.create_text(x1 + int(58 * s), y1 + int(18 * s), text=name, anchor="nw", fill="#ffffff",
                           font=self._font(f.semibold, 11, "bold"), tags="feature")
            cv.create_text(x1 + int(58 * s), y1 + int(42 * s), text=detail, anchor="nw",
                           fill=theme.MUTED, width=x2 - x1 - int(66 * s), font=self._font(f.small, 9))
        # ---- carte de connexion
        ix1, ix2 = lay["inner"]
        cv.create_text(ix1, lay["title"], text=CARD_TITLE, anchor="nw", fill="#ffffff",
                       font=self._font(f.title, 25, "bold"), tags="card_title")
        cv.create_text(ix1, lay["subtitle"], text=CARD_SUBTITLE, anchor="nw", fill=theme.MUTED,
                       width=ix2 - ix1, font=self._font(f.body, 11))
        cv.create_text(ix1, lay["user_label"], text="Identifiant", anchor="nw", fill="#dbe7f5",
                       font=self._font(f.semibold, 10))
        cv.create_text(ix1, lay["pass_label"], text="Mot de passe", anchor="nw", fill="#dbe7f5",
                       font=self._font(f.semibold, 10))
        for frame, box in ((self.user_frame, lay["user"]), (self.pass_frame, lay["pass"])):
            cv.create_window(box[0], box[1], window=frame, anchor="nw",
                             width=box[2] - box[0], height=box[3] - box[1])
        for entry in (self.user_entry, self.pass_entry):
            entry.configure(font=self._font(f.body, 11))
        b = lay["button"]
        self.login_btn.configure(font=self._font(f.semibold, 11, "bold"))
        cv.create_window(b[0], b[1], window=self.login_btn, anchor="nw", width=b[2] - b[0],
                         height=b[3] - b[1])
        cv.create_text(ix1, lay["notice"], text=self.notice, anchor="nw", fill=theme.MUTED,
                       width=ix2 - ix1, font=self._font(f.small, 9), tags="notice")
        cv.create_text(w // 2, lay["footer"], text=FOOTER, anchor="s", fill="#8fa3bf",
                       font=self._font(f.small, 9))
        self._draw_error()

    def _draw_error(self):
        if not hasattr(self, "lay"):
            return
        cv = self.canvas
        cv.delete("error")
        msg = self.error.get()
        for frame in (self.user_frame, self.pass_frame):
            frame.configure(highlightbackground="#7f1d1d" if msg else FIELD_BORDER)
        if not msg:
            return
        ix1, ix2 = self.lay["inner"]
        s = self.lay["scale"]
        y = self.lay["error"]
        cv.create_text(ix1, y, text="⚠", anchor="nw", fill="#f87171", font=self._font(self.fonts.body, 11),
                       tags="error")
        cv.create_text(ix1 + int(22 * s), y + int(1 * s), text=msg, anchor="nw", fill="#fca5a5",
                       width=ix2 - ix1 - int(22 * s), font=self._font(self.fonts.small, 9), tags="error")

    def destroy(self):
        """Annule le rendu différé avant de fermer (aucun rappel Tk orphelin)."""
        self._closing = True
        for job in (self._resize_job, getattr(self, "_submit_job", None)):
            if job is not None:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
        self._resize_job = self._submit_job = None
        super().destroy()

    # ---------------------------------------------------------------- connexion
    def submit(self):
        """Bouton / touche Entrée : indicateur de chargement, puis vérification."""
        if self.busy:
            return
        self.busy = True
        self.error.set("")
        self.login_btn.configure(text="Connexion en cours…", state="disabled", bg="#1d6f7f")
        self.update_idletasks()
        self._submit_job = self.after(15, self._finish_submit)

    def _finish_submit(self):
        self._submit_job = None
        try:
            self.attempt()
        finally:
            self.busy = False
            try:
                self.login_btn.configure(text="Se connecter", state="normal", bg=theme.ACCENT)
            except tk.TclError:
                pass                              # fenêtre fermée après une connexion réussie

    def attempt(self):
        """Vérifie les identifiants ; succès : ferme la fenêtre avec ``self.session``.
        Échec : message dans la carte (aucune boîte bloquante)."""
        try:
            self.session = self.service.login(self.username.get(), self.password.get())
        except auth.AuthError as exc:
            self.error.set(str(exc))
            self.password.set("")
            self.pass_entry.focus_set()
            return None
        self.error.set("")
        self.destroy()
        return self.session


def ask_login(service, notice=""):
    """Affiche la page de connexion ; retourne la session ouverte, ou None si
    l'utilisateur ferme la fenêtre."""
    win = LoginWindow(service, notice)
    win.mainloop()
    return win.session
