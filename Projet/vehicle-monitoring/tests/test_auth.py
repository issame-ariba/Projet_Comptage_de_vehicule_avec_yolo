"""Authentification (src/auth.py) : connexion, mots de passe hachés, sessions,
permissions par rôle, gestion des comptes. Base SQLite temporaire."""
import sqlite3

import pytest
from argon2 import PasswordHasher

from src import auth

# Argon2id allégé pour la vitesse des tests (le vrai paramétrage est testé à part)
FAST = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
ADMIN_PWD = "Adm1n-test-pass"          # mots de passe de TEST uniquement (base temporaire)
OPER_PWD = "Op3rateur-test"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def svc(tmp_path):
    store = auth.AuthStore(tmp_path / "auth.db", hasher=FAST)
    store.insert("admin", "Admin Test", auth.ADMIN, ADMIN_PWD)
    store.insert("operateur", "Opérateur Test", auth.OPERATOR, OPER_PWD)
    clock, wall = Clock(), Clock()
    service = auth.AuthService(store, timeout_s=600, clock=clock, wall=wall)
    service.test_clock, service.test_wall = clock, wall
    yield service
    store.close()


# ---------------------------------------------------------------- connexion
def test_connexion_correcte(svc):
    s = svc.login("admin", ADMIN_PWD)
    assert s.username == "admin" and s.role == auth.ADMIN and s.role_label == "Administrateur"
    assert svc.validate(s) is s
    assert svc.store.by_username("admin")["last_login_at"]
    assert svc.login("  OPERATEUR ", OPER_PWD).role == auth.OPERATOR     # identifiant insensible à la casse


def test_mauvais_mot_de_passe_et_identifiant_inconnu_meme_message(svc):
    with pytest.raises(auth.AuthError) as e1:
        svc.login("admin", "mauvais-mot-2-passe")
    with pytest.raises(auth.AuthError) as e2:
        svc.login("inconnu", "mauvais-mot-2-passe")
    assert str(e1.value) == str(e2.value) == auth.GENERIC_LOGIN_ERROR     # pas d'énumération des comptes
    with pytest.raises(auth.AuthError, match="Saisissez"):
        svc.login("", "")
    actions = [r["action"] for r in svc.store.recent_log()]
    assert actions.count("login_failed") == 2


def test_verrouillage_apres_echecs_repetes(svc):
    for _ in range(auth.MAX_FAILED_ATTEMPTS - 1):
        with pytest.raises(auth.AuthError):
            svc.login("operateur", "faux-mot-de-passe-1")
    with pytest.raises(auth.AuthError, match="verrouillé"):
        svc.login("operateur", "faux-mot-de-passe-1")
    with pytest.raises(auth.AuthError, match="verrouillé"):          # même le bon mot de passe
        svc.login("operateur", OPER_PWD)
    svc.test_wall.t += auth.LOCK_SECONDS + 1
    assert svc.login("operateur", OPER_PWD).role == auth.OPERATOR


def test_utilisateur_desactive(svc):
    admin = svc.login("admin", ADMIN_PWD)
    op = svc.store.by_username("operateur")
    svc.set_active(admin, op["id"], False)
    with pytest.raises(auth.AuthError, match="désactivé"):
        svc.login("operateur", OPER_PWD)
    with pytest.raises(auth.AuthError) as exc:                       # mauvais mot de passe : message générique
        svc.login("operateur", "autre-mot-de-passe-9")
    assert "désactivé" not in str(exc.value)
    svc.set_active(admin, op["id"], True)
    assert svc.login("operateur", OPER_PWD)


def test_desactivation_ferme_la_session_ouverte(svc):
    admin = svc.login("admin", ADMIN_PWD)
    op_session = svc.login("operateur", OPER_PWD)
    svc.set_active(admin, op_session.user_id, False)
    with pytest.raises(auth.SessionExpired):
        svc.require(op_session, auth.ANALYSIS_RUN)


# ---------------------------------------------------------------- mots de passe
def test_aucun_mot_de_passe_en_clair_dans_la_base(svc, tmp_path):
    con = sqlite3.connect(tmp_path / "auth.db")
    dump = "\n".join(con.iterdump())
    con.close()
    assert ADMIN_PWD not in dump and OPER_PWD not in dump
    hashes = [u["password_hash"] for u in (svc.store.by_username("admin"), svc.store.by_username("operateur"))]
    assert all(h.startswith("$argon2id$") for h in hashes)
    assert "password_hash" not in svc.store.list_users()[0]          # jamais exposé à l'interface


def test_parametres_argon2id_par_defaut(tmp_path):
    store = auth.AuthStore(tmp_path / "a.db")                         # hasher réel
    store.insert("verif", "", auth.OPERATOR, "Contr0le-argon2")
    h = store.by_username("verif")["password_hash"]
    assert h.startswith("$argon2id$v=19$m=65536,t=3,p=4$")
    assert store.verify(store.by_username("verif"), "Contr0le-argon2")
    store.close()


@pytest.mark.parametrize("pwd, msg", [("court1", "trop court"), ("sanschiffres-ici", "un chiffre"),
                                      ("1234567890123", "une lettre"), ("nouveau123-x", "identifiant")])
def test_politique_de_mot_de_passe(svc, pwd, msg):
    admin = svc.login("admin", ADMIN_PWD)
    with pytest.raises(auth.AccountError, match=msg):
        svc.create_user(admin, "nouveau", "N", auth.OPERATOR, pwd)


def test_mot_de_passe_genere_conforme():
    for _ in range(20):
        pwd = auth.generate_password()
        assert auth.check_password(pwd) == pwd


# ---------------------------------------------------------------- permissions
def test_permissions_administrateur(svc):
    admin = svc.login("admin", ADMIN_PWD)
    for perm in auth.ADMIN_PERMISSIONS:
        assert svc.require(admin, perm) is admin
    assert auth.USERS_MANAGE in auth.ADMIN_PERMISSIONS and auth.SETTINGS_EDIT in auth.ADMIN_PERMISSIONS


def test_permissions_operateur(svc):
    op = svc.login("operateur", OPER_PWD)
    for perm in (auth.ANALYSIS_RUN, auth.RESULTS_VIEW, auth.ALERTS_VIEW, auth.ALERTS_REVIEW,
                 auth.EXPLAIN_VIEW, auth.RAG_ASK, auth.HISTORY_VIEW, auth.REPORTS_EXPORT):
        assert svc.require(op, perm) is op
    for perm in (auth.USERS_MANAGE, auth.SETTINGS_EDIT, auth.CONFIG_CHOOSE, auth.RAG_REBUILD):
        with pytest.raises(auth.PermissionDenied, match="Opérateur"):
            svc.require(op, perm)
    assert [r["detail"] for r in svc.store.recent_log() if r["action"] == "access_denied"]


def test_acces_interdit_aux_fonctions_de_gestion(svc):
    op = svc.login("operateur", OPER_PWD)
    admin_id = svc.store.by_username("admin")["id"]
    with pytest.raises(auth.PermissionDenied):
        svc.create_user(op, "pirate", "", auth.ADMIN, "Pirate-pass-123")
    with pytest.raises(auth.PermissionDenied):
        svc.set_active(op, admin_id, False)
    with pytest.raises(auth.PermissionDenied):
        svc.update_user(op, op.user_id, role=auth.ADMIN)          # pas d'auto-promotion
    with pytest.raises(auth.PermissionDenied):
        svc.reset_password(op, admin_id, "Nouveau-pass-123")
    assert svc.store.by_username("pirate") is None and svc.store.get(admin_id)["active"] == 1


def test_session_fabriquee_refusee(svc):
    real = svc.login("operateur", OPER_PWD)
    fake = auth.Session(real.user_id, "admin", "", auth.ADMIN, "jeton-invente")
    with pytest.raises(auth.SessionExpired):
        svc.require(fake, auth.USERS_MANAGE)
    with pytest.raises(auth.SessionExpired):
        svc.create_user(fake, "pirate", "", auth.ADMIN, "Pirate-pass-123")


def test_changement_de_role_applique_a_la_session(svc):
    admin = svc.login("admin", ADMIN_PWD)
    op = svc.login("operateur", OPER_PWD)
    svc.update_user(admin, op.user_id, role=auth.ADMIN)
    assert svc.require(op, auth.USERS_MANAGE)                       # droits relus en base
    svc.update_user(admin, op.user_id, role=auth.OPERATOR)
    with pytest.raises(auth.PermissionDenied):
        svc.require(op, auth.USERS_MANAGE)


# ---------------------------------------------------------------- session
def test_deconnexion(svc):
    s = svc.login("operateur", OPER_PWD)
    svc.logout(s)
    assert s.closed and not s.can(auth.ANALYSIS_RUN)
    with pytest.raises(auth.SessionExpired):
        svc.require(s, auth.ANALYSIS_RUN)
    svc.logout(s)                                                   # idempotent
    assert [r["action"] for r in svc.store.recent_log()].count("logout") == 1


def test_expiration_par_inactivite(svc):
    s = svc.login("operateur", OPER_PWD)
    svc.test_clock.t += 500
    svc.touch(s)                                                    # activité : repousse l'échéance
    svc.test_clock.t += 500
    assert svc.require(s, auth.RAG_ASK)
    svc.test_clock.t += 601
    with pytest.raises(auth.SessionExpired, match="inactivité"):
        svc.require(s, auth.RAG_ASK)
    assert s.closed


# ---------------------------------------------------------------- gestion des comptes
def test_creation_modification_desactivation(svc):
    admin = svc.login("admin", ADMIN_PWD)
    uid = svc.create_user(admin, "Agent.Nord", "Agent Nord", auth.OPERATOR, "Agent-nord-2027")
    assert svc.store.get(uid)["username"] == "agent.nord"
    assert svc.login("agent.nord", "Agent-nord-2027").role == auth.OPERATOR
    svc.update_user(admin, uid, full_name="Agent Nord (jour)", role=auth.ADMIN)
    assert svc.store.get(uid)["role"] == auth.ADMIN
    svc.reset_password(admin, uid, "Nouveau-pass-77")
    with pytest.raises(auth.AuthError):
        svc.login("agent.nord", "Agent-nord-2027")
    assert svc.login("agent.nord", "Nouveau-pass-77")
    svc.set_active(admin, uid, False)
    with pytest.raises(auth.AuthError, match="désactivé"):
        svc.login("agent.nord", "Nouveau-pass-77")
    with pytest.raises(auth.AccountError, match="existe déjà"):
        svc.create_user(admin, "agent.nord", "", auth.OPERATOR, "Encore-un-pass-1")
    with pytest.raises(auth.AccountError, match="Identifiant invalide"):
        svc.create_user(admin, "1 mauvais nom", "", auth.OPERATOR, "Encore-un-pass-1")
    with pytest.raises(auth.AccountError, match="Rôle inconnu"):
        svc.create_user(admin, "superuser", "", "root", "Encore-un-pass-1")


def test_controles_sur_son_propre_compte_et_dernier_admin(svc):
    admin = svc.login("admin", ADMIN_PWD)
    with pytest.raises(auth.AccountError, match="propre compte"):
        svc.set_active(admin, admin.user_id, False)
    with pytest.raises(auth.AccountError, match="propre rôle"):
        svc.update_user(admin, admin.user_id, role=auth.OPERATOR)
    # un second admin désactive le premier : interdit s'il ne reste qu'un admin actif
    uid = svc.create_user(admin, "admin2", "", auth.ADMIN, "Second-admin-1")
    admin2 = svc.login("admin2", "Second-admin-1")
    svc.set_active(admin2, admin.user_id, False)                   # 2 admins actifs -> autorisé
    with pytest.raises(auth.SessionExpired):
        svc.require(admin, auth.USERS_MANAGE)
    op_id = svc.store.by_username("operateur")["id"]
    svc.update_user(admin2, op_id, role=auth.ADMIN)
    svc.set_active(admin2, op_id, False)
    with pytest.raises(auth.AccountError, match="propre"):
        svc.set_active(admin2, uid, False)
    assert svc.store.active_admins() == 1


# ---------------------------------------------------------------- démonstration
def test_comptes_de_demonstration(tmp_path):
    store = auth.AuthStore(tmp_path / "auth.db", hasher=FAST)
    creds = tmp_path / "COMPTES_DEMO.txt"
    created = auth.ensure_demo_accounts(store, creds)
    assert [(c[0], c[2]) for c in created] == [("admin", auth.ADMIN), ("operateur", auth.OPERATOR)]
    text = creds.read_text(encoding="utf-8")
    service = auth.AuthService(store)
    for username, _name, role, pwd in created:
        assert f"Identifiant : {username}" in text and pwd in text
        assert service.login(username, pwd).role == role
    assert auth.ensure_demo_accounts(store, creds) == []            # base non vide : rien
    again = auth.reset_demo_accounts(store, creds)
    assert again[0][3] != created[0][3] and service.login("admin", again[0][3])
    con = sqlite3.connect(tmp_path / "auth.db")
    dump = "\n".join(con.iterdump())
    con.close()
    assert all(c[3] not in dump for c in created + again)
    store.close()


def test_aucun_mot_de_passe_de_demo_dans_le_code_source():
    """Les comptes de démonstration n'ont pas de mot de passe écrit dans src/."""
    from pathlib import Path
    src = Path(auth.__file__).read_text(encoding="utf-8")
    assert "generate_password()" in src
    for name, _full, _role in auth.DEMO_ACCOUNTS:
        assert f'"{name}", "' in src                                 # identifiant seulement


# ---------------------------------------------------------------- statut « Verrouillé » (5 échecs)
def test_statut_verrouille_apres_cinq_echecs(svc):
    """4 échecs : compte encore actif ; 5e échec : verrouillé LOCK_SECONDS, même avec le bon
    mot de passe ; statut « locked » pour la page ; déverrouillé à l'expiration."""
    from src import ui_users
    uid = svc.store.by_username("operateur")["id"]
    for i in range(auth.MAX_FAILED_ATTEMPTS - 1):
        with pytest.raises(auth.AuthError) as exc:
            svc.login("operateur", "faux-mot-de-passe-1")
        assert str(exc.value) == auth.GENERIC_LOGIN_ERROR
        assert svc.store.get(uid)["failed_attempts"] == i + 1
        assert ui_users.user_status(svc.store.get(uid), svc.wall()) == "active"
    assert auth.MAX_FAILED_ATTEMPTS == 5
    with pytest.raises(auth.AuthError, match="verrouillé 5 minutes"):
        svc.login("operateur", "faux-mot-de-passe-1")
    user = svc.store.get(uid)
    assert user["locked_until"] == svc.wall() + auth.LOCK_SECONDS
    assert ui_users.user_status(user, svc.wall()) == "locked"
    assert ui_users.STATUS_BADGES["locked"][0] == "● Verrouillé"
    with pytest.raises(auth.AuthError, match="verrouillé pendant encore"):
        svc.login("operateur", OPER_PWD)                         # bon mot de passe refusé
    svc.test_wall.t += auth.LOCK_SECONDS - 1
    assert ui_users.user_status(svc.store.get(uid), svc.wall()) == "locked"
    with pytest.raises(auth.AuthError, match="verrouillé"):
        svc.login("operateur", OPER_PWD)
    svc.test_wall.t += 2                                         # verrou expiré
    assert ui_users.user_status(svc.store.get(uid), svc.wall()) == "active"
    assert svc.login("operateur", OPER_PWD).role == auth.OPERATOR
    assert svc.store.get(uid)["failed_attempts"] == 0 and svc.store.get(uid)["locked_until"] is None
    details = [r["detail"] for r in svc.store.recent_log() if r["username"] == "operateur"]
    assert "compte verrouillé" in details and any("verrouillé 5 min" in d for d in details)


def test_reactivation_par_admin_leve_le_verrou(svc):
    from src import ui_users
    admin = svc.login("admin", ADMIN_PWD)
    uid = svc.store.by_username("operateur")["id"]
    for _ in range(auth.MAX_FAILED_ATTEMPTS):
        with pytest.raises(auth.AuthError):
            svc.login("operateur", "faux-mot-de-passe-1")
    assert ui_users.user_status(svc.store.get(uid), svc.wall()) == "locked"
    svc.set_active(admin, uid, True)
    assert ui_users.user_status(svc.store.get(uid), svc.wall()) == "active"
    assert svc.login("operateur", OPER_PWD)


def test_identifiant_inconnu_ne_verrouille_rien(svc):
    for _ in range(auth.MAX_FAILED_ATTEMPTS + 1):
        with pytest.raises(auth.AuthError) as exc:
            svc.login("fantome", "faux-mot-de-passe-1")
        assert str(exc.value) == auth.GENERIC_LOGIN_ERROR
    assert all(u["locked_until"] is None for u in svc.store.list_users())


# ---------------------------------------------------------------- nom complet (AuthService)
def test_nom_complet_compatibilite_anciens_appels(svc):
    """Sans le nouvel argument, un nom vide reste accepté (anciens appels, outils, tests)."""
    admin = svc.login("admin", ADMIN_PWD)
    uid = svc.create_user(admin, "sans.nom", "", auth.OPERATOR, "Sans-nom-2027")
    assert svc.store.get(uid)["full_name"] == ""
    uid2 = svc.create_user(admin, "nom.none", None, auth.OPERATOR, "Nom-none-2027")
    assert svc.store.get(uid2)["full_name"] == ""
    svc.update_user(admin, uid, full_name="Agent Ouest")
    svc.update_user(admin, uid, role=auth.ADMIN)                 # full_name=None : inchangé
    assert svc.store.get(uid)["full_name"] == "Agent Ouest"
    svc.update_user(admin, uid, full_name="")                    # ancien comportement conservé
    assert svc.store.get(uid)["full_name"] == ""


def test_nom_complet_obligatoire_sur_demande(svc):
    admin = svc.login("admin", ADMIN_PWD)
    before = svc.store.count()
    for empty in ("", "   ", None):
        with pytest.raises(auth.AccountError, match="nom complet est obligatoire"):
            svc.create_user(admin, "agent.x", empty, auth.OPERATOR, "Agent-x-2027",
                            require_full_name=True)
    assert svc.store.count() == before                           # rien n'a été créé
    uid = svc.create_user(admin, "agent.x", "  Agent   Ixe  ", auth.OPERATOR, "Agent-x-2027",
                          require_full_name=True)
    assert svc.store.get(uid)["full_name"] == "Agent Ixe"        # espaces normalisés
    with pytest.raises(auth.AccountError, match="obligatoire"):
        svc.update_user(admin, uid, full_name=" ", require_full_name=True)
    assert svc.store.get(uid)["full_name"] == "Agent Ixe"


def test_nom_complet_longueur_et_caracteres(svc):
    admin = svc.login("admin", ADMIN_PWD)
    ok = "N" * auth.FULL_NAME_MAX_LENGTH
    uid = svc.create_user(admin, "agent.long", ok, auth.OPERATOR, "Agent-long-2027")
    assert svc.store.get(uid)["full_name"] == ok
    with pytest.raises(auth.AccountError, match="limité à 80"):
        svc.create_user(admin, "agent.trop", ok + "N", auth.OPERATOR, "Agent-trop-2027")
    with pytest.raises(auth.AccountError, match="limité à 80"):
        svc.update_user(admin, uid, full_name=ok + "N")
    with pytest.raises(auth.AccountError, match="non autorisé"):
        svc.create_user(admin, "agent.ctrl", "Agent\x00Nul", auth.OPERATOR, "Agent-ctrl-2027")
    with pytest.raises(auth.AccountError, match="limité à 80"):     # chemin bas niveau aussi
        svc.store.insert("agent.bas", ok + "N", auth.OPERATOR, "Agent-bas-2027")
    assert auth.check_full_name("Élodie  N'Diaye-Dupont") == "Élodie N'Diaye-Dupont"   # accents
    assert svc.store.by_username("agent.trop") is None and svc.store.by_username("agent.ctrl") is None
