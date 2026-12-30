"""Thème sombre de l'interface (membre 4) : palette, polices, styles ttk,
icônes Segoe et style des graphiques matplotlib.

Une seule source de couleurs : rouge = critique, orange = avertissement,
vert = normal, cyan = accent (sélection, actions principales).
"""
import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

# ---------------------------------------------------------------- palette
BG = "#0b1220"            # fond de l'application (bleu nuit)
SIDEBAR = "#0f172a"       # navigation latérale
PANEL = "#111c2e"         # cartes / panneaux
PANEL_2 = "#162133"       # champs, en-têtes de tableaux
HOVER = "#1b2a40"
BORDER = "#1f2d44"
TEXT = "#e6edf5"
MUTED = "#8a9bb3"
ACCENT = "#22d3ee"        # cyan
ACCENT_DARK = "#0e7490"
GREEN = "#22c55e"
ORANGE = "#f59e0b"
RED = "#ef4444"
MAGENTA = "#d946ef"
VIDEO_BG = "#05080f"

# états du feu / niveaux de congestion (mêmes codes que la vidéo annotée)
LIGHT_HEX = {"red": RED, "yellow": ORANGE, "green": GREEN, "unknown": MUTED}
CONGESTION_HEX = {"fluide": GREEN, "modérée": ORANGE, "dense": RED}

# glyphes « Segoe Fluent Icons » / « Segoe MDL2 Assets » (Windows 10/11)
ICONS = {"dashboard": "\uE80F", "video": "\uE714", "events": "\uE7BA", "history": "\uE81C",
         "assistant": "\uE8BD", "explain": "\uE946", "settings": "\uE713", "play": "\uE768",
         "pause": "\uE769", "stop": "\uE71A", "fullscreen": "\uE740", "folder": "\uE838",
         "export": "\uEDE1", "refresh": "\uE72C", "replay": "\uE7F6", "search": "\uE721", "send": "\uE724", "library": "\uE8F1",
         "users": "\uE716", "lock": "\uE72E", "logout": "\uE7E8"}


def _first_font(root, names, fallback):
    available = set(tkfont.families(root))
    return next((n for n in names if n in available), fallback)


class Fonts:
    """Polices résolues une fois (repli propre hors Windows)."""

    def __init__(self, root):
        ui = _first_font(root, ("Segoe UI Variable Text", "Segoe UI", "Helvetica"), "TkDefaultFont")
        semi = _first_font(root, ("Segoe UI Semibold", "Segoe UI Variable Display Semib", ui), ui)
        display = _first_font(root, ("Segoe UI Variable Display", "Segoe UI Semibold", ui), ui)
        self.icon_family = _first_font(root, ("Segoe Fluent Icons", "Segoe MDL2 Assets"), None)
        mono = _first_font(root, ("Cascadia Mono", "Consolas", "Courier New"), "TkFixedFont")
        self.body = (ui, 10)
        self.small = (ui, 9)
        self.semibold = (semi, 10)
        self.section = (semi, 12)
        self.title = (display, 18, "bold")
        self.kpi = (display, 22, "bold")
        self.nav = (ui, 11)
        self.mono = (mono, 10)
        self.icon = (self.icon_family, 14) if self.icon_family else (ui, 12)
        self.icon_small = (self.icon_family, 11) if self.icon_family else (ui, 10)

    def glyph(self, name):
        """Glyphe d'icône, ou chaîne vide si la police d'icônes est absente."""
        return ICONS.get(name, "") if self.icon_family else ""


def apply_theme(root):
    """Configure les styles ttk ; retourne l'objet ``Fonts``."""
    fonts = Fonts(root)
    root.configure(bg=BG)
    root.option_add("*TCombobox*Listbox.background", PANEL_2)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT_DARK)
    root.option_add("*TCombobox*Listbox.selectForeground", TEXT)
    root.option_add("*TCombobox*Listbox.font", fonts.body)
    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(".", background=BG, foreground=TEXT, font=fonts.body, bordercolor=BORDER,
                lightcolor=BORDER, darkcolor=BORDER, troughcolor=PANEL_2, focuscolor=ACCENT,
                selectbackground=ACCENT_DARK, selectforeground=TEXT, insertcolor=TEXT,
                fieldbackground=PANEL_2)
    s.configure("TFrame", background=BG)
    s.configure("TLabel", background=BG, foreground=TEXT)
    s.configure("Panel.TFrame", background=PANEL)
    s.configure("Card.TFrame", background=PANEL, relief="solid", borderwidth=1)
    s.configure("Sidebar.TFrame", background=SIDEBAR)
    s.configure("Panel.TLabel", background=PANEL, foreground=TEXT)
    s.configure("Muted.TLabel", background=PANEL, foreground=MUTED, font=fonts.small)
    s.configure("PageMuted.TLabel", background=BG, foreground=MUTED, font=fonts.body)
    s.configure("PageTitle.TLabel", background=BG, foreground=TEXT, font=fonts.title)
    s.configure("Section.TLabel", background=PANEL, foreground=TEXT, font=fonts.section)
    s.configure("KpiTitle.TLabel", background=PANEL, foreground=MUTED, font=fonts.small)
    s.configure("KpiValue.TLabel", background=PANEL, foreground=TEXT, font=fonts.kpi)
    s.configure("Warn.TLabel", background=BG, foreground=ORANGE, font=fonts.small)
    s.configure("PanelWarn.TLabel", background=PANEL, foreground=ORANGE, font=fonts.small)
    # boutons
    s.configure("TButton", background=PANEL_2, foreground=TEXT, padding=(12, 6), borderwidth=1,
                bordercolor=BORDER, focusthickness=0, font=fonts.body)
    s.map("TButton", background=[("disabled", PANEL), ("pressed", BORDER), ("active", HOVER)],
          foreground=[("disabled", "#55657d")], bordercolor=[("active", ACCENT_DARK)])
    s.configure("Accent.TButton", background=ACCENT, foreground="#04202a", font=fonts.semibold,
                bordercolor=ACCENT)
    s.map("Accent.TButton", background=[("disabled", "#1d4f5a"), ("pressed", ACCENT_DARK),
                                        ("active", "#67e8f9")],
          foreground=[("disabled", "#7fa5ae")])
    s.configure("Stop.TButton", background="#3b1218", foreground="#fecaca", font=fonts.semibold,
                bordercolor="#7f1d1d")
    s.map("Stop.TButton", background=[("disabled", PANEL), ("active", "#5b1820")],
          foreground=[("disabled", "#55657d")])
    s.configure("Ghost.TButton", background=PANEL, foreground=TEXT, padding=(10, 5))
    s.map("Ghost.TButton", background=[("active", HOVER), ("disabled", PANEL)],
          foreground=[("disabled", "#55657d")])
    # champs
    for widget in ("TEntry", "TCombobox", "TSpinbox"):
        s.configure(widget, fieldbackground=PANEL_2, foreground=TEXT, background=PANEL_2,
                    bordercolor=BORDER, arrowcolor=MUTED, padding=4, insertcolor=TEXT)
        s.map(widget, fieldbackground=[("readonly", PANEL_2), ("disabled", PANEL)],
              foreground=[("disabled", "#55657d")], bordercolor=[("focus", ACCENT_DARK)],
              selectbackground=[("readonly", PANEL_2)], selectforeground=[("readonly", TEXT)])
    s.configure("TCheckbutton", background=PANEL, foreground=TEXT, indicatorbackground=PANEL_2,
                indicatorforeground=ACCENT)
    s.map("TCheckbutton", background=[("active", PANEL)],
          indicatorbackground=[("selected", ACCENT_DARK)])
    s.configure("Page.TCheckbutton", background=BG)
    s.map("Page.TCheckbutton", background=[("active", BG)])
    s.configure("TRadiobutton", background=PANEL, foreground=TEXT)
    s.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=PANEL_2,
                bordercolor=PANEL_2, lightcolor=ACCENT, darkcolor=ACCENT, thickness=6)
    s.configure("Horizontal.TScale", background=PANEL, troughcolor=PANEL_2)
    s.configure("Vertical.TScrollbar", background=PANEL_2, troughcolor=PANEL, arrowcolor=MUTED,
                bordercolor=PANEL)
    s.map("Vertical.TScrollbar", background=[("active", HOVER)])
    s.configure("Horizontal.TScrollbar", background=PANEL_2, troughcolor=PANEL, arrowcolor=MUTED)
    # tableaux
    s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT,
                rowheight=28, bordercolor=BORDER, borderwidth=0, font=fonts.body)
    s.map("Treeview", background=[("selected", ACCENT_DARK)], foreground=[("selected", "#ffffff")])
    s.configure("Treeview.Heading", background=PANEL_2, foreground=MUTED, font=fonts.semibold,
                relief="flat", padding=(6, 6), bordercolor=BORDER)
    s.map("Treeview.Heading", background=[("active", HOVER)])
    # notebooks : celui des pages n'a pas d'onglets (navigation latérale)
    s.configure("TNotebook", background=BG, borderwidth=0, tabmargins=0)
    s.configure("Pages.TNotebook", background=BG, borderwidth=0)
    s.layout("Pages.TNotebook.Tab", [])
    s.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, padding=(14, 6),
                font=fonts.body, bordercolor=BORDER)
    s.map("TNotebook.Tab", background=[("selected", PANEL_2)], foreground=[("selected", ACCENT)])
    s.configure("TPanedwindow", background=BG)
    s.configure("Sash", sashthickness=6, gripcount=0, background=BG)
    return fonts


def style_figure(fig, axes):
    """Graphiques matplotlib aux couleurs du thème (fond sombre, texte clair)."""
    fig.patch.set_facecolor(PANEL)
    for ax in axes:
        ax.set_facecolor(PANEL)
        ax.tick_params(colors=MUTED, labelsize=8)
        ax.title.set_color(TEXT)
        ax.title.set_fontsize(10)
        ax.xaxis.label.set_color(MUTED)
        ax.yaxis.label.set_color(MUTED)
        for side, spine in ax.spines.items():
            spine.set_color(BORDER)
            spine.set_visible(side in ("left", "bottom"))
        ax.grid(axis="y", color=BORDER, alpha=0.8, linewidth=0.6)
        ax.set_axisbelow(True)


CHART_COLORS = [ACCENT, "#818cf8", GREEN, ORANGE, "#f472b6", "#a3e635", "#38bdf8", MUTED]


def dark_text(parent, height=20, font=None):
    """Zone de texte en lecture seule avec barre de défilement."""
    frame = ttk.Frame(parent, style="Panel.TFrame")
    text = tk.Text(frame, wrap="word", height=height, font=font or ("Consolas", 10), bg=PANEL,
                   fg=TEXT, insertbackground=TEXT, relief="flat", padx=12, pady=10,
                   selectbackground=ACCENT_DARK, highlightthickness=0, borderwidth=0)
    sb = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
    text.configure(yscrollcommand=sb.set, state="disabled")
    text.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    return frame, text


def enable_dark_title_bar(root):
    """Barre de titre Windows sombre (Windows 10 20H1+ / 11), sans effet ailleurs."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        value = ctypes.c_int(1)
        for attribute in (20, 19):          # DWMWA_USE_IMMERSIVE_DARK_MODE (selon la version)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                break
    except (AttributeError, OSError):
        pass
