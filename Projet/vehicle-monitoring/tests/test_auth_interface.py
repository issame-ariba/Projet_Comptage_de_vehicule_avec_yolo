"""Authentification dans l'interface Tk : page de connexion, rôles, accès
interdits, gestion des comptes, déconnexion. Base des comptes temporaire."""
import json

import pytest
from argon2 import PasswordHasher

from src import auth
from src.main import AnalysisSession
from tests.synthetic import FakeDetector, make_video, scene_config
from tests.test_interface import _collect_tk_garbage, _pump

tk = pytest.importorskip("tkinter")
FAST = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
ADMIN_PWD = "Adm1n-test-pass"           # mots de passe de TEST (base temporaire)
OPER_PWD = "Op3rateur-test"


@pytest.fixture
def service(tmp_path):
    store = auth.AuthStore(tmp_path / "auth.db", hasher=FAST)
    store.insert("admin", "Admin Test", auth.ADMIN, ADMIN_PWD)
    store.insert("operateur", "Opérateur Test", auth.OPERATOR, OPER_PWD)
    svc = auth.AuthService(store)
    yield svc
    store.close()


@pytest.fixture
def boxes(monkeypatch):
    """Boîtes de dialogue remplacées : on enregistre ce qui aurait été affiché."""
    from src import interface
    shown = []
    for kind in ("showerror", "showwarning", "showinfo"):
        monkeypatch.setattr(interface.messagebox, kind,
                            lambda t, m=None, _k=kind, **k: shown.append((_k, t, m)))
    monkeypatch.setattr(interface.messagebox, "askyesno", lambda *a, **k: True)
    return shown


@pytest.fixture
def make_app(tmp_path, service):
    from src.interface import TrafficApp
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(json.dumps(scene_config(tmp_path)), encoding="utf-8")
    video = make_video(tmp_path / "scene.mp4")
    apps = []

    def build(username, password):
        session = service.login(username, password)
        try:
            app = TrafficApp(config_path=cfg_path, video_path=video, session=session,
                             auth_service=service)
        except tk.TclError as exc:
            pytest.skip(f"Pas d'affichage disponible : {exc}")
        app.withdraw()
        app.controller.session_factory = (
            lambda v, c: AnalysisSession(v, c, detector=FakeDetector()))
        apps.append(app)
        return app
    yield build
    for app in apps:
        app.controller.stop()
        app.controller.join(5)
        try:
            app.update_idletasks()
            app.destroy()
        except tk.TclError:
            pass                                    # déjà fermée (déconnexion)
    _collect_tk_garbage()


def _visible_nav(app):
    return {k for k, (row, *_r) in app._nav.items() if row.winfo_manager()}


def _closed(app):
    try:
        app.winfo_exists()
    except tk.TclError:
        return True
    return False


# ---------------------------------------------------------------- page de connexion
def _login_window(service):
    from src.ui_login import LoginWindow
    try:
        win = LoginWindow(service)
    except tk.TclError as exc:
        pytest.skip(f"Pas d'affichage disponible : {exc}")
    win.withdraw()
    return win


def test_page_de_connexion_identifiants_corrects(service):
    win = _login_window(service)
    win.username.set("admin")
    win.password.set(ADMIN_PWD)
    session = win.attempt()
    assert session is not None and session.role == auth.ADMIN and win.session is session
    assert _closed(win)                              # la fenêtre se ferme après connexion
    _collect_tk_garbage()


def test_page_de_connexion_mauvais_mot_de_passe(service):
    win = _login_window(service)
    try:
        win.username.set("admin")
        win.password.set("pas-le-bon-1")
        assert win.attempt() is None and win.session is None
        assert win.error.get() == auth.GENERIC_LOGIN_ERROR
        assert win.password.get() == ""              # champ vidé après un échec
        assert win.winfo_exists()
    finally:
        win.destroy()
        _collect_tk_garbage()


def test_page_de_connexion_compte_desactive(service):
    admin = service.login("admin", ADMIN_PWD)
    service.set_active(admin, service.store.by_username("operateur")["id"], False)
    win = _login_window(service)
    try:
        win.username.set("operateur")
        win.password.set(OPER_PWD)
        assert win.attempt() is None
        assert "désactivé" in win.error.get()
    finally:
        win.destroy()
        _collect_tk_garbage()


def test_page_de_connexion_operateur_touche_entree(service):
    """Connexion Opérateur par la touche Entrée (indicateur de chargement, puis fermeture)."""
    win = _login_window(service)
    win.username.set("operateur")
    win.password.set(OPER_PWD)
    win.submit()                                     # ce que déclenche <Return>
    assert str(win.login_btn.cget("text")) == "Connexion en cours…"
    assert str(win.login_btn.cget("state")) == "disabled"
    for _ in range(200):
        if win.session is not None:
            break
        win.update()
        win.after(5)
    assert win.session is not None and win.session.role == auth.OPERATOR
    assert _closed(win)
    _collect_tk_garbage()


def test_page_de_connexion_elements_et_afficher_mot_de_passe(service):
    from src import ui_login
    win = _login_window(service)
    try:
        texts = " ".join(str(win.canvas.itemcget(i, "text")) for i in win.canvas.find_all()
                         if win.canvas.type(i) == "text")
        for expected in (ui_login.TITLE, ui_login.SUBTITLE, ui_login.PITCH, ui_login.CARD_TITLE,
                         ui_login.CARD_SUBTITLE, ui_login.FOOTER, "YOLO Detection", "Vehicle Tracking",
                         "Traffic Analytics", "Violation Monitoring", "Identifiant", "Mot de passe"):
            assert expected in texts, expected
        assert str(win.login_btn.cget("text")) == "Se connecter"
        assert win.pass_entry.cget("show") == "•"
        win.eye_btn.invoke()
        assert win.pass_entry.cget("show") == "" and win.show_var.get()
        win.eye_btn.invoke()
        assert win.pass_entry.cget("show") == "•"
        # erreur affichée dans la carte, sans boîte bloquante
        win.username.set("inconnu")
        win.password.set("Mauvais-pass-1")
        win.attempt()
        errors = [win.canvas.itemcget(i, "text") for i in win.canvas.find_withtag("error")]
        assert auth.GENERIC_LOGIN_ERROR in errors
        win.username.set("admin")
        win.error.set("")
        assert not win.canvas.find_withtag("error")
    finally:
        win.destroy()
        _collect_tk_garbage()


def test_fond_de_connexion_local_sans_internet(service, monkeypatch):
    """L'image est un fichier du projet, chargée sans aucun accès réseau."""
    import socket
    from src import ui_login

    def no_network(*a, **k):
        raise OSError("réseau interdit pendant ce test")
    monkeypatch.setattr(socket, "socket", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    path = ui_login.BACKGROUND_PATH
    assert path.is_file() and path.parent.parent.name == "assets"
    img = ui_login.load_background()
    assert img is not None and img.size == (1920, 1080)
    win = _login_window(service)
    try:
        assert win.source is not None and win.background.size == win._size
        assert win.canvas.find_withtag("bg")
    finally:
        win.destroy()
        _collect_tk_garbage()


def test_fond_absent_page_toujours_affichee(service, monkeypatch, tmp_path):
    from src import ui_login
    monkeypatch.setattr(ui_login, "BACKGROUND_PATH", tmp_path / "absent.jpg")
    assert ui_login.load_background(tmp_path / "absent.jpg") is None
    monkeypatch.setattr(ui_login, "load_background", lambda path=None: None)
    win = _login_window(service)
    try:
        assert win.source is None and win.background is not None
        win.username.set("admin")
        win.password.set(ADMIN_PWD)
        assert win.attempt() is not None
    finally:
        try:
            win.destroy()
        except tk.TclError:
            pass
        _collect_tk_garbage()


@pytest.mark.parametrize("size", [(1000, 640), (1280, 720), (1366, 768), (1600, 900), (1920, 1080),
                                  (2560, 1440)])
def test_disposition_de_la_page_de_connexion(size):
    """Carte et champs dans la fenêtre, sans chevauchement avec la zone de présentation ;
    recadrage « cover » sans déformation."""
    from PIL import Image
    from src import ui_login
    w, h = size
    lay = ui_login.layout(w, h)
    x1, y1, x2, y2 = lay["card"]
    assert 0 <= x1 < x2 <= w and 0 <= y1 < y2 <= h
    assert lay["left"][2] < x1                                         # pas de chevauchement
    for key in ("user", "pass", "button"):
        bx1, by1, bx2, by2 = lay[key]
        assert x1 < bx1 < bx2 < x2 and y1 < by1 < by2 < y2, key
    assert lay["user"][3] < lay["pass"][1] < lay["pass"][3] < lay["error"] < lay["button"][1]
    assert lay["notice"] < y2
    for box in ui_login.feature_boxes(lay):
        assert box[0] >= 0 and box[2] < x1 and box[3] < h
    src = Image.new("RGB", (1920, 1080))
    out = ui_login.cover_crop(src, w, h)
    assert out.size == (w, h)
    scale = max(w / 1920, h / 1080)                                   # un seul facteur : pas de déformation
    assert round(1920 * scale) >= w and round(1080 * scale) >= h
    composed = ui_login.compose_background(src, w, h, lay)
    assert composed.size == (w, h)


def test_carte_lisible_sur_zone_claire():
    """Fond entièrement blanc : la carte et la zone de texte restent sombres (lisibles)."""
    from PIL import Image
    from src import ui_login
    w, h = 1366, 768
    lay = ui_login.layout(w, h)
    img = ui_login.compose_background(Image.new("RGB", (1920, 1080), "white"), w, h, lay)
    x1, y1, x2, y2 = lay["card"]
    card_lum = sum(img.getpixel(((x1 + x2) // 2, (y1 + y2) // 2))) / 3
    text_lum = sum(img.getpixel((lay["left"][0] + 20, lay["card"][1] + 60))) / 3
    assert card_lum < 90 and text_lum < 90


# ---------------------------------------------------------------- rôles dans l'application
def test_administrateur_acces_complet(make_app, boxes):
    app = make_app("admin", ADMIN_PWD)
    assert _visible_nav(app) == {"dashboard", "supervision", "events", "history", "assistant",
                                 "explain", "settings", "indexing", "users"}
    for key in ("settings", "indexing", "users"):
        app.show_page(key)
        assert app._current_page() == key
    assert app.config_button.instate(["!disabled"])
    assert app.index_page.build_button.instate(["!disabled"])     # indexation : administrateur
    assert not boxes


def test_operateur_permissions(make_app, boxes, monkeypatch):
    app = make_app("operateur", OPER_PWD)
    assert _visible_nav(app) == {"dashboard", "supervision", "events", "history", "assistant", "explain"}
    assert "users" not in app.pages                         # page jamais construite
    assert "indexing" not in app.pages and app.assistant_tab.index_page is None   # 30/12/2026
    assert "administrateur" in app.assistant_tab.kb_var.get()   # état de l'index en lecture seule
    assert app.config_button.instate(["disabled"])
    # pages autorisées
    for key in ("dashboard", "supervision", "events", "history", "assistant", "explain"):
        app.show_page(key)
        assert app._current_page() == key
    assert not boxes
    # analyse vidéo autorisée
    app.start_analysis()
    assert app.controller.is_running() or app._mode == "analysis"
    assert _pump(app, lambda: not app.controller.is_running(), 60)


def test_operateur_acces_direct_interdit(make_app, boxes, monkeypatch):
    from src import app_settings, interface
    app = make_app("operateur", OPER_PWD)
    app.show_page("supervision")
    # 1. page Paramètres demandée directement
    app.show_page("settings")
    assert app._current_page() == "supervision"
    # 2. sélection directe de l'onglet (hors menu) : renvoyée vers la supervision
    app.notebook.select(app.pages["settings"])
    app.update()
    assert app._current_page() == "supervision"
    # 3. fonctions réservées appelées directement
    dialog = []
    monkeypatch.setattr(interface.filedialog, "askopenfilename", lambda **k: dialog.append(k) or "")
    app.choose_config()
    assert dialog == []                                     # le sélecteur ne s'ouvre même pas
    before = dict(app.settings)
    app.settings_page.model_combo.current(len(app.settings_page.model_choices) - 1)
    app.settings_page.save_model()
    app.settings_page.show_est.set(True)
    app.settings_page.save_display()
    assert app.settings == before and app.settings_page.show_est.get() == before["show_estimated_speeds"]
    assert not app_settings.SETTINGS_PATH.exists()          # rien n'a été enregistré
    assert app.settings_page.save_scene() is None
    app.assistant_tab.build_index()
    assert not app.assistant_tab.worker.busy()
    refusals = [b for b in boxes if b[0] == "showerror" and b[1] == "Accès refusé"]
    assert len(refusals) == 7 and all("Opérateur" in b[2] for b in refusals)
    denied = [r for r in app.auth.store.recent_log() if r["action"] == "access_denied"]
    assert len(denied) == 7


def _row_by_username(page, username):
    return next(r for r in page.rows.values() if r["username"] == username)


def test_page_user_management_tableau(make_app, boxes):
    """Tableau : colonnes demandées, badges de rôle et de statut, aucune donnée de hash."""
    from src import ui_users
    app = make_app("admin", ADMIN_PWD)
    page = app.users_page
    app.show_page("users")
    app.update()
    assert [c for c, _w in ui_users.COLUMNS] == ["Nom complet", "Identifiant", "Rôle", "Statut", "Actions"]
    assert {r["username"] for r in page.rows.values()} == {"admin", "operateur"}
    assert _row_by_username(page, "admin")["role_text"] == "Administrateur"
    assert _row_by_username(page, "operateur")["role_text"] == "Opérateur"
    assert all(r["status_text"] == "● Actif" for r in page.rows.values())
    assert _row_by_username(page, "admin")["toggle_btn"].instate(["disabled"])   # son propre compte
    assert page.kpis["total"].get() == "2" and page.kpis["admins"].get() == "1"
    texts = []

    def walk(w):
        for c in w.winfo_children():
            if isinstance(c, tk.Label):
                texts.append(str(c.cget("text")))
            walk(c)
    walk(page.body)
    assert not any("argon2" in s or "$" in s for s in texts)          # jamais de hash affiché
    assert all("password_hash" not in u for u in app.auth.store.list_users())


def test_ajout_utilisateur_par_la_fenetre(make_app, boxes):
    """« + Ajouter un utilisateur » : formulaire, erreurs, création d'un Opérateur et d'un
    Administrateur, puis connexion réelle avec les nouveaux comptes et leurs droits."""
    from src import ui_users
    app = make_app("admin", ADMIN_PWD)
    page = app.users_page
    page.add_btn.invoke()
    dlg = page.dialog
    assert isinstance(dlg, ui_users.UserDialog) and not dlg.editing
    assert list(dlg.role_box.cget("values")) == ["Administrateur", "Opérateur"]
    assert dlg.role.get() == "Opérateur"                               # rôle par défaut
    # nom manquant
    dlg.username.set("agent.sud")
    dlg.password.set("Agent-sud-2027")
    dlg.confirm.set("Agent-sud-2027")
    assert not dlg.submit() and "nom complet" in dlg.error.get().lower()
    # confirmation différente
    dlg.full_name.set("Agent Sud")
    dlg.password.set("Agent-sud-2027")
    dlg.confirm.set("Agent-sud-2028")
    assert not dlg.submit() and "confirmation" in dlg.error.get()
    assert dlg.password.get() == "" and dlg.winfo_exists()              # fenêtre restée ouverte
    # mot de passe trop faible (règle métier d'auth.py)
    dlg.password.set("court1")
    dlg.confirm.set("court1")
    assert not dlg.submit() and str(auth.PASSWORD_MIN_LENGTH) in dlg.error.get()
    # création acceptée (Opérateur)
    dlg.password.set("Agent-sud-2027")
    dlg.confirm.set("Agent-sud-2027")
    assert dlg.submit()
    assert page.dialog is None and "créé" in page.message.get() and page.message_ok
    assert _row_by_username(page, "agent.sud")["role_text"] == "Opérateur"  # tableau rafraîchi
    # identifiant déjà pris
    dlg = page.open_create_dialog()
    dlg.full_name.set("Doublon")
    dlg.username.set("agent.sud")
    dlg.password.set("Doublon-pass-11")
    dlg.confirm.set("Doublon-pass-11")
    assert not dlg.submit() and "existe déjà" in dlg.error.get()
    dlg.destroy()
    # création d'un Administrateur
    dlg = page.open_create_dialog()
    dlg.full_name.set("Cheffe de salle")
    dlg.username.set("chef.salle")
    dlg.role.set("Administrateur")
    dlg.password.set("Chef-salle-2027")
    dlg.confirm.set("Chef-salle-2027")
    assert dlg.submit(), dlg.error.get()
    assert _row_by_username(page, "chef.salle")["role_text"] == "Administrateur"
    assert page.kpis["admins"].get() == "2"
    stored = app.auth.store.by_username("chef.salle")
    assert stored["password_hash"].startswith("$argon2id$") and "Chef-salle-2027" not in stored["password_hash"]
    # connexion avec les nouveaux comptes et vérification de leurs droits
    new_op = app.auth.login("agent.sud", "Agent-sud-2027")
    new_admin = app.auth.login("chef.salle", "Chef-salle-2027")
    assert new_op.role == auth.OPERATOR and new_admin.role == auth.ADMIN
    assert new_op.can(auth.ANALYSIS_RUN) and new_op.can(auth.REPORTS_EXPORT)
    assert not new_op.can(auth.USERS_MANAGE) and not new_op.can(auth.SETTINGS_EDIT)
    assert new_admin.can(auth.USERS_MANAGE) and new_admin.can(auth.RAG_REBUILD)
    with pytest.raises(auth.PermissionDenied):
        app.auth.create_user(new_op, "pirate", "Pirate", auth.ADMIN, "Pirate-pass-123")
    # le nouvel administrateur peut lui-même créer un compte (logique métier)
    assert app.auth.create_user(new_admin, "agent.est", "Agent Est", auth.OPERATOR, "Agent-est-2027")
    assert "compte créé" in {page.log_tree.item(i, "values")[2] for i in page.log_tree.get_children()}
    assert not boxes


def test_modification_et_desactivation_depuis_le_tableau(make_app, boxes):
    app = make_app("admin", ADMIN_PWD)
    page = app.users_page
    oper_id = app.auth.store.by_username("operateur")["id"]
    # Modifier : nom, rôle, mot de passe facultatif
    page.rows[oper_id]["edit_btn"].invoke()
    dlg = page.dialog
    assert dlg.editing and dlg.username.get() == "operateur"
    assert dlg.username_entry.instate(["disabled"])                     # identifiant figé
    assert dlg.password.get() == ""                                     # jamais prérempli
    dlg.full_name.set("Opératrice Nord")
    dlg.role.set("Administrateur")
    assert dlg.submit(), dlg.error.get()
    user = app.auth.store.get(oper_id)
    assert user["full_name"] == "Opératrice Nord" and user["role"] == auth.ADMIN
    assert page.rows[oper_id]["role_text"] == "Administrateur"
    assert app.auth.login("operateur", OPER_PWD)                        # mot de passe inchangé
    dlg = page.open_edit_dialog(oper_id)
    dlg.role.set("Opérateur")
    dlg.password.set("Nouveau-nord-11")
    dlg.confirm.set("Nouveau-nord-11")
    assert dlg.submit(), dlg.error.get()
    assert app.auth.login("operateur", "Nouveau-nord-11").role == auth.OPERATOR
    # Désactiver puis Réactiver
    page.rows[oper_id]["toggle_btn"].invoke()
    assert app.auth.store.get(oper_id)["active"] == 0
    assert page.rows[oper_id]["status_text"] == "● Désactivé"
    assert str(page.rows[oper_id]["toggle_btn"].cget("text")) == "Réactiver"
    with pytest.raises(auth.AuthError, match="désactivé"):
        app.auth.login("operateur", "Nouveau-nord-11")
    ok, _msg = page.toggle_active(oper_id)
    assert ok and app.auth.store.get(oper_id)["active"] == 1
    # son propre compte : refus (bouton grisé ET règle métier)
    ok, msg = page.toggle_active(app.session.user_id)
    assert not ok and "propre compte" in msg and "propre compte" in page.message.get()
    dlg = page.open_edit_dialog(app.session.user_id)
    assert dlg.role_box.instate(["disabled"])
    dlg.destroy()
    ok, msg = page.update_user(app.session.user_id, "Admin Test", "Opérateur")
    assert not ok and "propre rôle" in msg
    assert app.auth.store.get(app.session.user_id)["role"] == auth.ADMIN
    assert not boxes


def test_statut_verrouille_affiche_dans_le_tableau(make_app, boxes):
    """5 échecs de connexion : badge « Verrouillé » dans User Management, puis « Actif »
    une fois le délai écoulé (horloge du service avancée, aucune attente réelle)."""
    app = make_app("admin", ADMIN_PWD)
    page = app.users_page
    uid = app.auth.store.by_username("operateur")["id"]
    for _ in range(auth.MAX_FAILED_ATTEMPTS - 1):
        with pytest.raises(auth.AuthError):
            app.auth.login("operateur", "faux-mot-de-passe-1")
    page.refresh()
    assert page.rows[uid]["status_text"] == "● Actif"
    with pytest.raises(auth.AuthError, match="verrouillé"):
        app.auth.login("operateur", "faux-mot-de-passe-1")
    page.refresh()
    assert page.rows[uid]["status"] == "locked" and page.rows[uid]["status_text"] == "● Verrouillé"
    assert str(page.rows[uid]["toggle_btn"].cget("text")) == "Désactiver"      # compte toujours actif
    real_wall = app.auth.wall
    app.auth.wall = lambda: real_wall() + auth.LOCK_SECONDS + 1
    page.refresh()
    assert page.rows[uid]["status_text"] == "● Actif"
    assert app.auth.login("operateur", OPER_PWD).role == auth.OPERATOR
    assert not boxes


def test_protection_du_dernier_administrateur_actif(make_app, boxes):
    """Un seul administrateur actif : il ne peut ni se désactiver ni se rétrograder ;
    avec deux, la rétrogradation de l'autre redevient impossible dès qu'il reste seul."""
    app = make_app("admin", ADMIN_PWD)
    page = app.users_page
    me = app.session.user_id
    assert app.auth.store.active_admins() == 1
    for result in (page.toggle_active(me), page.update_user(me, "Admin Test", "Opérateur")):
        assert not result[0]
    assert app.auth.store.active_admins() == 1
    # second administrateur, désactivé par le premier : de nouveau un seul admin actif
    second = app.auth.create_user(app.session, "admin2", "Admin Deux", auth.ADMIN, "Second-admin-1")
    page.refresh()
    assert page.toggle_active(second)[0] and app.auth.store.active_admins() == 1
    # le second (réactivé) se connecte et tente de désactiver le premier : autorisé (2 actifs),
    # puis le premier ne peut plus désactiver le second (dernier actif restant)
    assert page.toggle_active(second)[0]
    other = app.auth.login("admin2", "Second-admin-1")
    app.auth.set_active(other, me, False)
    assert app.auth.store.active_admins() == 1
    with pytest.raises(auth.AccountError, match="propre compte"):
        app.auth.set_active(other, second, False)
    with pytest.raises(auth.AccountError, match="propre rôle"):
        app.auth.update_user(other, second, role=auth.OPERATOR)
    assert app.auth.store.active_admins() == 1


def test_operateur_ne_peut_pas_gerer_les_comptes(make_app, boxes):
    """Opérateur : pas de page, pas de bouton, et refus par la logique métier même si
    les fonctions de la page sont appelées directement."""
    from src import ui_users
    app = make_app("operateur", OPER_PWD)
    assert "users" not in app.pages and not hasattr(app, "users_page")
    app.show_page("users")
    assert app._current_page() != "users"
    # page construite de force (contournement de l'interface) : chaque action est refusée
    page = ui_users.UsersPage(app)
    before = app.auth.store.count()
    assert page.open_create_dialog() is None
    assert not page.create_user("Pirate", "pirate", "Pirate-pass-123", "Pirate-pass-123",
                                "Administrateur")[0]
    admin_id = app.auth.store.by_username("admin")["id"]
    assert not page.toggle_active(admin_id)[0]
    assert not page.update_user(app.session.user_id, "Moi", "Administrateur")[0]
    assert app.auth.store.count() == before
    assert app.auth.store.get(app.session.user_id)["role"] == auth.OPERATOR
    assert app.auth.store.get(admin_id)["active"] == 1
    for call in (lambda: app.auth.create_user(app.session, "pirate", "P", auth.ADMIN, "Pirate-pass-123"),
                 lambda: app.auth.set_active(app.session, admin_id, False),
                 lambda: app.auth.update_user(app.session, app.session.user_id, role=auth.ADMIN)):
        with pytest.raises(auth.PermissionDenied):
            call()
    assert any(b[1] == "Accès refusé" for b in boxes)


def test_deconnexion_ferme_la_session_et_la_fenetre(make_app, boxes):
    app = make_app("operateur", OPER_PWD)
    session = app.session
    app.logout()
    assert app.logout_requested and session.closed
    assert _closed(app)
    with pytest.raises(auth.SessionExpired):
        app.auth.require(session, auth.ANALYSIS_RUN)


def test_compte_desactive_pendant_la_session(make_app, boxes):
    op_app = make_app("operateur", OPER_PWD)
    admin = op_app.auth.login("admin", ADMIN_PWD)
    op_app.auth.set_active(admin, op_app.session.user_id, False)
    op_app.show_page("history")                          # prochaine action : session refusée
    assert op_app.logout_requested
    assert any(b[0] == "showwarning" and "désactivé" in b[2] for b in boxes)
    assert _closed(op_app)


def test_lancement_connexion_puis_deconnexion(tmp_path, monkeypatch, boxes):
    """launch() : comptes de démo créés si base vide, connexion, déconnexion,
    retour à la page de connexion, fermeture."""
    from src import interface, ui_login
    db, creds = tmp_path / "auth.db", tmp_path / "COMPTES_DEMO.txt"
    calls = []

    def fake_login(service, notice=""):
        calls.append(notice)
        if len(calls) == 1:
            text = creds.read_text(encoding="utf-8")
            pwd = text.split("Identifiant : operateur\nMot de passe: ")[1].splitlines()[0]
            return service.login("operateur", pwd)
        return None                                      # 2e affichage : fenêtre fermée
    monkeypatch.setattr(ui_login, "ask_login", fake_login)
    monkeypatch.setattr(interface.TrafficApp, "mainloop",
                        lambda self, n=0: (self.withdraw(), self.logout()))
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(json.dumps(scene_config(tmp_path)), encoding="utf-8")
    try:
        interface.launch(cfg_path, None, auth_db=db, credentials_path=creds)
    except tk.TclError as exc:
        pytest.skip(f"Pas d'affichage disponible : {exc}")
    _collect_tk_garbage()
    assert len(calls) == 2 and "COMPTES_DEMO" in calls[0] and calls[1] == "Vous êtes déconnecté."
    store = auth.AuthStore(db)
    actions = [r["action"] for r in store.recent_log()]
    store.close()
    assert actions[-1] == "demo_accounts_created" and "login" in actions and "logout" in actions
